from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import unittest

from tests.support import Workshop, relation


class DispatchTests(unittest.TestCase):
    def test_online_delivery_and_replay(self):
        with Workshop() as workshop:
            revisions = workshop.open()
            edge = relation('ab', 'A', 'B')
            issued = workshop.issue('normal', edge)
            self.assertEqual(issued['state'], 'approved')
            self.assertEqual(workshop.issue('normal', edge), issued)
            self.assertIsNone(workshop.lookup('normal')['outcome'])
            missing = workshop.deliver('normal', 'ab', status=404)
            self.assertEqual(missing['error'], 'order_not_loaded')
            workshop.load(issued)
            self.assertIsNone(workshop.lookup('normal')['outcome'])
            wrong = workshop.deliver('normal', 'bc', status=422)
            self.assertEqual(wrong['error'], 'option_not_permitted')
            first = workshop.deliver('normal', 'ab')
            self.assertEqual(first['revision_id'], revisions['B']['revision_id'])
            self.assertEqual(first['passages'], revisions['B']['passages'])
            outcome = workshop.lookup('normal')['outcome']
            self.assertEqual(outcome['delivery'], first)
            self.assertEqual(outcome['excluded_option_ids'], [])
            workshop.stop_dispatch()
            self.assertEqual(workshop.deliver('normal', 'ab'), first)
            self.assertEqual(workshop.deliveries(), [first])
            workshop.restart()
            self.assertEqual(workshop.issue('normal', edge), issued)
            self.assertEqual(workshop.lookup('normal')['outcome'], outcome)

    def test_request_mismatch_and_unknown_lookup(self):
        with Workshop() as workshop:
            workshop.open()
            first = workshop.issue('normal', relation('ab', 'A', 'B'))
            rejected = workshop.issue('normal', relation('ac', 'A', 'C'), status=409)
            self.assertEqual(rejected['error'], 'request_mismatch')
            self.assertEqual(workshop.lookup('normal')['order'], first['order'])
            self.assertEqual(workshop.lookup('missing', status=404)['error'], 'request_not_found')

    def test_load_rejects_wrong_binding(self):
        with Workshop() as workshop:
            revisions = workshop.open()
            issued = workshop.issue('normal', relation('ab', 'A', 'B'))
            bad = deepcopy(issued)
            bad['materials']['ab']['round_id'] = 'different'
            self.assertEqual(workshop.load(bad, status=422)['error'], 'round_binding_mismatch')
            bad = deepcopy(issued)
            bad['materials']['ab']['revision_id'] = revisions['C']['revision_id']
            self.assertEqual(workshop.load(bad, status=422)['error'], 'material_binding_mismatch')
            bad = deepcopy(issued)
            bad['materials']['ab']['passages'][0]['text'] = 'changed passage'
            self.assertEqual(workshop.load(bad, status=422)['error'], 'material_binding_mismatch')
            self.assertEqual(workshop.deliver('normal', 'ab', status=404)['error'], 'order_not_loaded')
            workshop.load(issued)
            first = workshop.deliver('normal', 'ab')
            bad = deepcopy(issued)
            bad['order']['options'][0]['reviewer'] = 'C'
            self.assertEqual(workshop.load(bad, status=409)['error'], 'loaded_order_mismatch')
            workshop.load(issued)
            self.assertEqual(workshop.deliver('normal', 'ab'), first)

    def test_delivered_chain_blocks_cycle(self):
        with Workshop() as workshop:
            workshop.open()
            for option_id, reviewer, author in (('ab', 'A', 'B'), ('bc', 'B', 'C')):
                issued = workshop.issue(option_id, relation(option_id, reviewer, author))
                workshop.load(issued)
                first = workshop.deliver(option_id, option_id)
                self.assertEqual(workshop.lookup(option_id)['outcome']['delivery'], first)
            blocked = workshop.issue('ca', relation('ca', 'C', 'A'))
            self.assertEqual(blocked['state'], 'conflict')
            self.assertNotIn('order', blocked)
            self.assertEqual(workshop.lookup('ca'), blocked)
            self.assertEqual(workshop.deliver('ca', 'ca', status=404)['error'], 'order_not_loaded')

    def test_self_review_is_a_cycle_and_members_are_checked(self):
        with Workshop() as workshop:
            workshop.open()
            denied = workshop.issue('self', relation('self', 'A', 'A'))
            self.assertEqual(denied['state'], 'conflict')
            self.assertNotIn('order', denied)
            outside = workshop.issue('outside', relation('x', 'D', 'A'), status=422)
            self.assertEqual(outside['error'], 'not_round_member')

    def test_competing_issuance_preserves_acyclic_commitments(self):
        with Workshop() as workshop, ThreadPoolExecutor(max_workers=2) as pool:
            workshop.open()
            requests = [('ab', relation('ab', 'A', 'B')), ('ba', relation('ba', 'B', 'A'))]
            futures = [pool.submit(workshop.issue, order_id, option) for order_id, option in requests]
            results = [future.result() for future in futures]
            self.assertCountEqual([result['state'] for result in results], ['approved', 'conflict'])
            self.assertEqual(sum('order' in result for result in results), 1)
