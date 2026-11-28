import unittest

from tests.support import Workshop, relation, scenario


class FeedbackTests(unittest.TestCase):
    def _feedback(self, workshop, first, comment, *, revision_id=None, passage_id='p1', status=200):
        revision_id = first['revision_id'] if revision_id is None else revision_id
        return workshop.call('dispatch', 'submit_feedback', status=status, receipt=first['receipt'],
                             revision_id=revision_id, passage_id=passage_id, comment=comment)

    def test_same_text_other_revision_cannot_supply_citation(self):
        with Workshop() as workshop:
            revisions = workshop.open()
            newer = workshop.put('B', revisions['B']['passages'])
            workshop.load(workshop.issue('ab', relation('ab', 'A', 'B')))
            first = workshop.deliver('ab', 'ab')
            valid = self._feedback(workshop, first, '留意首段的语气。')
            mismatch = self._feedback(workshop, first, '错稿的意见', revision_id=newer['revision_id'], status=422)
            self.assertEqual(mismatch['error'], 'feedback_revision_mismatch')
            unknown = self._feedback(workshop, first, '缺段', passage_id='absent', status=422)
            self.assertEqual(unknown['error'], 'passage_not_delivered')
            self.assertEqual(valid['original_text'], revisions['B']['passages'][0]['text'])
            self.assertEqual(workshop.close()['deliveries'], [{**first, 'feedback': [valid]}])

    def test_close_contains_only_deliveries_and_freezes_report(self):
        with Workshop() as workshop:
            workshop.open()
            issued = workshop.issue('ab', relation('ab', 'A', 'B'))
            workshop.load(issued)
            workshop.load(workshop.issue('bc', relation('bc', 'B', 'C')))
            first = workshop.deliver('ab', 'ab')
            notes = [self._feedback(workshop, first, value) for value in ('首段', '复读后')]
            report = workshop.close()
            self.assertEqual(report['deliveries'], [{**first, 'feedback': notes}])
            late = workshop.deliver('bc', 'bc')
            self._feedback(workshop, late, '晚到点评')
            self._feedback(workshop, first, '结课后补写')
            self.assertEqual(workshop.deliveries(), [first, late])
            workshop.restart()
            self.assertEqual(workshop.close(), report)
            self.assertEqual(workshop.close('copy'), report)
            self.assertEqual(workshop.issue('ab', relation('ab', 'A', 'B')), issued)
            self.assertEqual(workshop.issue('new', relation('ac', 'A', 'C'), status=409)['error'], 'round_closed')
            self.assertEqual(workshop.lookup('new', status=404)['error'], 'request_not_found')
            workshop.stop_desk()
            self.assertEqual(workshop.close('copy-offline'), report)
            scenario('v8', {'issued': ['ab', 'bc'], 'at_cutoff': ['ab'], 'after_cutoff': ['bc']},
                     ['ab'], [row['order_id'] for row in report['deliveries']],
                     ['首段', '复读后'], [note['comment'] for note in workshop.close()['deliveries'][0]['feedback']],
                     ['desk/outcomes.py', 'feedback/completion.py', 'feedback/reports.py'],
                     'Use the committed receipt at close and the two notes written before close.')

    def test_report_order_comes_from_delivery_sequence(self):
        with Workshop() as workshop:
            workshop.open()
            workshop.load(workshop.issue('first-issued', relation('ab', 'A', 'B')))
            workshop.load(workshop.issue('second-issued', relation('bc', 'B', 'C')))
            first = workshop.deliver('second-issued', 'bc')
            second = workshop.deliver('first-issued', 'ab')
            note = self._feedback(workshop, second, '只给第二笔实交写点评')
            self.assertEqual(workshop.close()['deliveries'], [{**first, 'feedback': []}, {**second, 'feedback': [note]}])

    def test_close_id_mismatch_and_empty_report(self):
        with Workshop() as workshop:
            workshop.open()
            self.assertEqual(workshop.close(round_id='unknown', status=404)['error'], 'round_not_found')
            first = workshop.close()
            self.assertEqual(first, {'round_id': 'R', 'deliveries': []})
            workshop.open(round_id='S')
            self.assertEqual(workshop.close(round_id='S', status=409)['error'], 'close_id_mismatch')
            self.assertEqual(workshop.issue('s-ab', relation('ab', 'A', 'B'), round_id='S')['state'], 'approved')
            self.assertEqual(workshop.close(), first)
            self.assertEqual(workshop.close('finish-s', round_id='S'), {'round_id': 'S', 'deliveries': []})

    def test_unavailable_desk_rolls_back_close(self):
        with Workshop() as workshop:
            workshop.open()
            workshop.stop_desk()
            self.assertEqual(workshop.close(status=503)['error'], 'desk_unavailable')
            order = workshop.issue('ab', relation('ab', 'A', 'B'))
            self.assertEqual(order['state'], 'approved')
            workshop.restart()
            workshop.load(order)
            first = workshop.deliver('ab', 'ab')
            self.assertEqual(workshop.close()['deliveries'], [{**first, 'feedback': []}])
