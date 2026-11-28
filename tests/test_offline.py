from concurrent.futures import ThreadPoolExecutor
import unittest

from tests.support import Workshop, relation, scenario


AB = relation('ab', 'A', 'B')
BC = relation('bc', 'B', 'C')
CA = relation('ca', 'C', 'A')


class OfflineTests(unittest.TestCase):
    def _load_choice(self, workshop):
        old = workshop.issue('old', AB, BC)
        self.assertEqual(old['state'], 'approved')
        workshop.load(old)
        return old

    def test_mutually_exclusive_options_allow_safe_issue(self):
        with Workshop() as workshop:
            workshop.open()
            self._load_choice(workshop)
            self.assertIsNone(workshop.lookup('old')['outcome'])
            issued = workshop.issue('ca', CA)
            self.assertEqual(issued['state'], 'approved')
            workshop.load(issued)
            first = workshop.deliver('old', 'ab')
            self.assertEqual(workshop.deliver('old', 'bc', status=409)['error'], 'choice_already_delivered')
            second = workshop.deliver('ca', 'ca')
            self.assertEqual(workshop.deliveries(), [first, second])
            edges = [[row['reviewer'], row['author']] for row in workshop.close()['deliveries']]
            self.assertEqual(edges, [['A', 'B'], ['C', 'A']])
            scenario('v5', {'choice': ['A→B', 'B→C'], 'candidate': 'C→A'}, 'approved', issued['state'],
                     [['A', 'B'], ['C', 'A']], edges,
                     ['dispatch/commitments.py', 'dispatch/graph.py', 'desk/delivery.py', 'feedback/reports.py'],
                     'Each option separately and the empty choice permit C→A. The report has only the delivered option.')

    def test_all_candidate_options_and_multiple_existing_choices(self):
        with Workshop() as workshop:
            workshop.open(members=['A', 'B', 'C', 'D', 'E'])
            self._load_choice(workshop)
            second = workshop.issue('other', relation('cd', 'C', 'D'), relation('de', 'D', 'E'))
            self.assertEqual(second['state'], 'approved')
            workshop.load(second)
            self.assertEqual(workshop.issue('fixed', BC)['state'], 'approved')
            # A→B, the fixed B→C, and C→D can coexist. Together they would make D→A unsafe.
            proposed = workshop.issue('candidate', relation('da', 'D', 'A'), relation('ec', 'E', 'C'))
            self.assertEqual(proposed['state'], 'pending')
            self.assertNotIn('order', proposed)
            workshop.deliver('old', 'bc')
            workshop.lookup('old')
            self.assertEqual(workshop.issue('candidate', relation('ec', 'E', 'C'), relation('da', 'D', 'A'))['state'],
                             'approved')

    def test_missing_reply_pending_and_conflict_after_restart(self):
        with Workshop() as workshop:
            revisions = workshop.open()
            old = self._load_choice(workshop)
            ca = workshop.issue('ca', CA)
            self.assertEqual(ca['state'], 'approved')
            self.assertEqual(workshop.deliveries(), [])
            first = workshop.discard_delivery_reply('old', 'ab')
            self.assertEqual(first['revision_id'], revisions['B']['revision_id'])
            workshop.stop_desk()
            self.assertIsNone(workshop.lookup('old')['outcome'])
            pending = workshop.issue('retry-bc', BC)
            self.assertEqual(pending['state'], 'pending')
            self.assertNotIn('order', pending)
            self.assertEqual(workshop.issue('retry-bc', CA, status=409)['error'], 'request_mismatch')
            self.assertEqual(workshop.lookup('retry-bc'), pending)

            workshop.restart()
            self.assertEqual(workshop.issue('retry-bc', BC), pending)
            confirmed = workshop.lookup('old')['outcome']
            self.assertEqual(confirmed['delivery'], first)
            self.assertEqual(confirmed['excluded_option_ids'], ['bc'])
            blocked = workshop.issue('retry-bc', BC)
            self.assertEqual(blocked['state'], 'conflict')
            self.assertNotIn('order', blocked)
            self.assertEqual(workshop.lookup('retry-bc'), blocked)
            self.assertEqual(workshop.issue('retry-bc', BC), blocked)
            workshop.load(old)
            self.assertEqual(workshop.deliver('old', 'ab'), first)
            self.assertEqual(workshop.deliver('old', 'bc', status=409)['error'], 'choice_already_delivered')
            self.assertEqual(workshop.deliveries(), [first])
            note = workshop.call('dispatch', 'submit_feedback', receipt=first['receipt'],
                                 revision_id=first['revision_id'], passage_id='p1', comment='领稿后读到了原段。')
            report = workshop.close()
            self.assertEqual(report['deliveries'], [{**first, 'feedback': [note]}])
            expected = ['approved', 'pending', 'conflict']
            actual = [ca['state'], pending['state'], blocked['state']]
            self.assertEqual(actual, expected)
            receipts = [row['receipt'] for row in report['deliveries']]
            self.assertEqual(receipts, [first['receipt']])
            scenario('v6', {'choice': ['A→B', 'B→C'], 'selected': 'A→B', 'ca_delivered': False,
                            'reply_withheld': True, 'desk_read_unavailable_then_restored': True},
                     expected, actual, [first['receipt']], receipts,
                     ['dispatch/status.py', 'dispatch/commitments.py', 'desk/delivery.py', 'feedback/completion.py'],
                     'C→A counts when signed. Only A→B closes the triangle with proposed B→C. Only old was delivered.')

    def test_reverse_choice_unblocks_request_and_excludes_late_option(self):
        with Workshop() as workshop:
            revisions = workshop.open()
            self._load_choice(workshop)
            self.assertEqual(workshop.issue('ca', CA)['state'], 'approved')
            first = workshop.discard_delivery_reply('old', 'bc')
            self.assertEqual(workshop.issue('retry-bc', BC)['state'], 'pending')
            workshop.restart()
            outcome = workshop.lookup('old')['outcome']
            self.assertEqual(outcome['delivery'], first)
            self.assertEqual(outcome['excluded_option_ids'], ['ab'])
            replay = workshop.deliver('old', 'bc')
            self.assertEqual(replay, first)
            self.assertEqual(replay['revision_id'], revisions['C']['revision_id'])
            self.assertEqual(replay['passages'], revisions['C']['passages'])
            approved = workshop.issue('retry-bc', BC)
            self.assertEqual(approved['state'], 'approved')
            workshop.load(approved)
            same_edge = workshop.deliver('retry-bc', 'bc')
            self.assertNotEqual(same_edge['receipt'], first['receipt'])
            self.assertEqual(workshop.deliver('old', 'ab', status=409)['error'], 'choice_already_delivered')
            self.assertEqual(workshop.deliveries(), [first, same_edge])
            self.assertEqual(workshop.lookup('old')['outcome'], outcome)

    def test_confirmed_reverse_choice_allows_later_ca(self):
        with Workshop() as workshop:
            workshop.open()
            self._load_choice(workshop)
            first = workshop.discard_delivery_reply('old', 'bc')
            workshop.restart()
            self.assertEqual(workshop.lookup('old')['outcome']['delivery'], first)
            ca = workshop.issue('ca', CA)
            self.assertEqual(ca['state'], 'approved')
            workshop.load(ca)
            second = workshop.deliver('ca', 'ca')
            self.assertEqual(workshop.deliver('old', 'ab', status=409)['error'], 'choice_already_delivered')
            self.assertEqual(workshop.deliveries(), [first, second])

    def test_concurrent_choices_leave_one_first_receipt(self):
        with Workshop() as workshop, ThreadPoolExecutor(max_workers=2) as pool:
            workshop.open()
            self._load_choice(workshop)
            from wire import send_json

            futures = [pool.submit(send_json, workshop.desk.server_port, '/deliver',
                                   {'round_id': 'R', 'order_id': 'old', 'option_id': option})
                       for option in ('ab', 'bc')]
            results = [future.result() for future in futures]
            self.assertCountEqual([status for status, _ in results], [200, 409])
            winner = next(result for status, result in results if status == 200)
            loser = next(result for status, result in results if status == 409)
            self.assertEqual(loser['error'], 'choice_already_delivered')
            self.assertEqual(workshop.deliveries(), [winner])
            self.assertEqual(workshop.deliver('old', winner['option_id']), winner)
