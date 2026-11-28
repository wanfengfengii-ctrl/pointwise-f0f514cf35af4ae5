import unittest

from dispatch.storage import open_dispatch_store
from tests.support import Workshop, relation, scenario


class MaterialTests(unittest.TestCase):
    def test_frozen_revision_survives_revision(self):
        with Workshop() as workshop:
            old_passages = [{'id': 'first', 'text': '  今夜下雨。'}, {'id': 'second', 'text': '末班车到了。'}]
            a = workshop.put('A')
            b = workshop.put('B', old_passages)
            workshop.call('dispatch', 'open_round', round_id='R', members=['A', 'B'],
                          revision_ids=[a['revision_id'], b['revision_id']])
            revised = workshop.put('B', [{'id': 'first', 'text': '雨已经停了。'}])
            self.assertNotEqual(b['revision_id'], revised['revision_id'])
            wrong = workshop.issue('wrong', relation('ab', 'A', 'B', revision_id=revised['revision_id']), status=422)
            self.assertEqual(wrong['error'], 'wrong_frozen_revision')
            issued = workshop.issue('read-b', relation('ab', 'A', 'B'))
            self.assertEqual(issued['order']['options'][0]['revision_id'], b['revision_id'])
            workshop.load(issued)
            delivery = workshop.deliver('read-b', 'ab')
            self.assertEqual(delivery['revision_id'], b['revision_id'])
            self.assertEqual(delivery['passages'], old_passages)
            scenario('v1', {'opened_with': b['revision_id'], 'revised_to': revised['revision_id']},
                     b['revision_id'], issued['order']['options'][0]['revision_id'], old_passages, delivery['passages'],
                     ['rounds/materials.py', 'dispatch/eligibility.py', 'desk/delivery.py'],
                     'Compare with the revision selected at opening and the literal original text.')

    def test_invalid_passages_leave_no_partial_revision(self):
        with Workshop() as workshop:
            for passages, code in (
                ([], 'empty_manuscript'),
                ([{'id': 'p1', 'text': '  '}], 'empty_passage'),
                ([{'id': 'x', 'text': 'first'}, {'id': 'x', 'text': 'second'}], 'duplicate_passage'),
            ):
                with self.subTest(code=code):
                    result = workshop.call('dispatch', 'put_manuscript', status=400,
                                           author='D', manuscript='稿-B', passages=passages)
                    self.assertEqual(result['error'], code)
            good = workshop.put('B')
            self.assertEqual(good['revision_id'], 1)
            invalid = workshop.put('B', [], status=400)
            self.assertEqual(invalid['error'], 'empty_manuscript')
            other = workshop.call('dispatch', 'put_manuscript', status=409, author='D', manuscript='稿-B',
                                  passages=[{'id': 'p2', 'text': 'A draft.'}])
            self.assertEqual(other['error'], 'author_mismatch')
            with open_dispatch_store(workshop.dispatch_db) as connection:
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM manuscripts').fetchone()[0], 1)
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM revisions').fetchone()[0], 1)
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM passages').fetchone()[0], 1)

    def _assert_no_round(self, workshop):
        error = workshop.issue('missing', relation('ab', 'A', 'B'), status=404)
        self.assertEqual(error['error'], 'round_not_found')
        with open_dispatch_store(workshop.dispatch_db) as connection:
            for table in ('rounds', 'round_members', 'round_materials'):
                self.assertEqual(connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0], 0)

    def test_outside_author_leaves_no_round(self):
        with Workshop() as workshop:
            b, d = workshop.put('B'), workshop.put('D')
            result = workshop.call('dispatch', 'open_round', status=422, round_id='R', members=['A', 'B', 'C'],
                                   revision_ids=[b['revision_id'], d['revision_id']])
            self.assertEqual(result['error'], 'not_round_member')
            self._assert_no_round(workshop)
            opened = workshop.call('dispatch', 'open_round', round_id='R', members=['A', 'B', 'C'],
                                   revision_ids=[b['revision_id']])
            self.assertEqual([material['author'] for material in opened['materials']], ['B'])

    def test_unknown_revision_leaves_no_round(self):
        with Workshop() as workshop:
            b = workshop.put('B')
            result = workshop.call('dispatch', 'open_round', status=404, round_id='R', members=['A', 'B'],
                                   revision_ids=[b['revision_id'], 1000])
            self.assertEqual(result['error'], 'revision_not_found')
            self._assert_no_round(workshop)
