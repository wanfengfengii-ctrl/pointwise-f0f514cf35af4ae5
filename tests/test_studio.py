import unittest

from tests.support import Workshop, relation, scenario


# The frozen original is a single passage "甲春乙春" with zero-based indices
# 0:甲 1:春 2:乙 3:春. The reviewer's first annotation addresses [1, 2).
MOVE_EDIT = {
    'passages': [{
        'passage_id': 'p1',
        'parts': [
            {'origin': [0, 1]},   # 甲 stays
            {'insert': '春'},      # a fresh 春 fills the vacated slot, no identity
            {'origin': [2, 3]},   # 乙 stays
            {'origin': [1, 2]},   # the real 春 (base index 1) moves to the end
        ],
    }],
}


class StudioTests(unittest.TestCase):
    def _freeze_single_manuscript(self, workshop, text='甲春乙春', author='B'):
        revision = workshop.put(author, [{'id': 'p1', 'text': text}])
        workshop.call('dispatch', 'open_round', round_id='R', members=['A', author],
                      revision_ids=[revision['revision_id']])
        return revision

    def _delivered_receipt(self, workshop, author='B'):
        issued = workshop.issue('ab', relation('ab', 'A', author))
        workshop.load(issued)
        delivery = workshop.deliver('ab', 'ab')
        return delivery

    def test_move_follows_only_the_real_character_and_copies_never_inherit(self):
        with Workshop() as workshop:
            revision = self._freeze_single_manuscript(workshop)
            delivery = self._delivered_receipt(workshop)
            # Reviewer annotates the first 春, i.e. the original [1, 2) range.
            note = workshop.annotate(delivery['receipt'], revision['revision_id'], 'p1', 1, 2, '批首个春')
            self.assertEqual(note['original_text'], '春')

            followup = workshop.followup(revision['revision_id'], MOVE_EDIT)
            self.assertEqual(followup['passages'], [{'id': 'p1', 'text': '甲春乙春'}])
            view = workshop.followup_view(followup['followup_id'])
            self.assertEqual(len(view['annotations']), 1)
            tracked = view['annotations'][0]
            # The comment must follow the moved glyph to the end, not the look-alike insert.
            self.assertEqual(tracked['target_state'], 'retained')
            self.assertEqual(tracked['segments'], [{
                'status': 'retained', 'base_range': [1, 2],
                'output_range': [3, 4], 'text': '春',
            }])
            scenario('studio-move', {'base': '甲春乙春', 'range': [1, 2], 'edit': 'move index 1 to end, insert copy'},
                     [[3, 4]], tracked['segments'][0]['output_range'],
                     ['retained'], [tracked['target_state']],
                     ['studio/provenance.py', 'studio/followups.py', 'studio/annotations.py'],
                     '移动的原字只跟到实际保留的字；新复制的同文不继承批注。')

    def test_replay_uses_original_identifiers_and_unknown_receipt_rejected(self):
        with Workshop() as workshop:
            revision = self._freeze_single_manuscript(workshop)
            # Re-submitting the same original range must be retrievable by the same anchors.
            delivery = self._delivered_receipt(workshop)
            first = workshop.annotate(delivery['receipt'], revision['revision_id'], 'p1', 0, 1, '甲')
            again = workshop.annotate(delivery['receipt'], revision['revision_id'], 'p1', 0, 1, '甲-重投')
            self.assertEqual((first['revision_id'], first['passage_id'], first['range']),
                             (again['revision_id'], again['passage_id'], again['range']))
            self.assertEqual(workshop.annotate(
                'D-999', revision['revision_id'], 'p1', 0, 1, 'x', status=404)['error'],
                'receipt_not_found')

    def test_split_annotation_marks_segments_and_deleted_text_listed_separately(self):
        with Workshop() as workshop:
            revision = self._freeze_single_manuscript(workshop)
            delivery = self._delivered_receipt(workshop)
            # Annotation spans [1, 3) = "春乙".
            workshop.annotate(delivery['receipt'], revision['revision_id'], 'p1', 1, 3, '跨段批注')
            # Keep 乙 in place, move 春 to the end, and drop nothing yet.
            split_edit = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'origin': [2, 3]}, {'origin': [1, 2]},
            ]}]}
            followup = workshop.followup(revision['revision_id'], split_edit)
            view = workshop.followup_view(followup['followup_id'])
            segments = view['annotations'][0]['segments']
            # All original characters survive, but the span is broken into two
            # segments by the move, so the author sees two retained fragments.
            self.assertEqual(view['annotations'][0]['target_state'], 'retained')
            self.assertEqual([segment['status'] for segment in segments], ['retained', 'retained'])
            self.assertEqual([segment['output_range'] for segment in segments], [[2, 3], [1, 2]])

            # Now delete base index 2 (乙): the deleted part of the span is listed on its own.
            delete_edit = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'origin': [1, 2]},
            ]}]}
            followup_del = workshop.followup(revision['revision_id'], delete_edit)
            view_del = workshop.followup_view(followup_del['followup_id'])
            note = view_del['annotations'][0]
            self.assertEqual(note['target_state'], 'partial')
            self.assertEqual(note['segments'], [
                {'status': 'retained', 'base_range': [1, 2], 'output_range': [1, 2], 'text': '春'},
                {'status': 'deleted', 'base_range': [2, 3], 'original_text': '乙'},
            ])

    def test_replacement_text_does_not_inherit(self):
        with Workshop() as workshop:
            revision = self._freeze_single_manuscript(workshop)
            delivery = self._delivered_receipt(workshop)
            workshop.annotate(delivery['receipt'], revision['revision_id'], 'p1', 1, 2, '原春')
            # Replace index 1 with an identical-looking fresh 春: identity is broken.
            replace_edit = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'insert': '春'}, {'origin': [2, 4]},
            ]}]}
            followup = workshop.followup(revision['revision_id'], replace_edit)
            view = workshop.followup_view(followup['followup_id'])
            self.assertEqual(view['annotations'][0]['target_state'], 'missing')
            self.assertEqual(view['annotations'][0]['segments'], [
                {'status': 'deleted', 'base_range': [1, 2], 'original_text': '春'},
            ])

    def test_duplicate_origin_rejected_in_a_single_followup(self):
        with Workshop() as workshop:
            revision = self._freeze_single_manuscript(workshop)
            bad = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [1, 2]}, {'origin': [1, 2]},
            ]}]}
            self.assertEqual(workshop.followup(revision['revision_id'], bad, status=400)['error'],
                             'duplicate_origin')

    def test_merge_rejects_unretained_origin_and_wrong_branch_ruling(self):
        with Workshop() as workshop:
            revision = self._freeze_single_manuscript(workshop)
            keep_edit = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'origin': [1, 2]}, {'origin': [2, 3]}, {'origin': [3, 4]},
            ]}]}
            short_edit = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'origin': [1, 2]}, {'origin': [2, 3]},
            ]}]}
            short = workshop.followup(revision['revision_id'], short_edit)
            full = workshop.followup(revision['revision_id'], keep_edit)

            # A single retained index 3 is mergeable even though only the full branch has it.
            single_plan = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'origin': [1, 2]}, {'origin': [2, 3]}, {'origin': [3, 4]},
            ]}]}
            self.assertTrue(workshop.merge(short['followup_id'], full['followup_id'], single_plan)
                            ['publishable'])

            # Referencing an index neither branch retained must be rejected.
            ghost_plan = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'origin': [1, 2]}, {'origin': [2, 3]},
                {'origin': [3, 4]}, {'origin': [3, 4]},
            ]}]}
            other_short = workshop.followup(revision['revision_id'], short_edit)
            self.assertEqual(
                workshop.merge(short['followup_id'], other_short['followup_id'], ghost_plan, status=422)
                ['error'], 'merge_origin_not_retained')

            # Build a real conflict where the LEFT branch deleted the duplicated glyph.
            # The plan keeps index 1 twice; left lacks it, right has it, so ruling left as
            # the continuing branch is impossible.
            dropped_edit = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'origin': [2, 3]}, {'origin': [3, 4]},
            ]}]}
            dropped = workshop.followup(revision['revision_id'], dropped_edit)
            conflict_plan = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'origin': [1, 2]}, {'origin': [2, 3]},
                {'origin': [3, 4]}, {'origin': [1, 2]},
            ]}]}
            # This plan cannot even open because left no longer retains index 1, which the
            # plan uses twice. A conflict that can be ruled requires both branches to keep it.
            self.assertEqual(
                workshop.merge(dropped['followup_id'], full['followup_id'], conflict_plan, status=422)
                ['error'], 'merge_origin_not_retained')

            # A rule-able conflict: both branches keep index 1. Naming either branch is fine,
            # but the copy range must point at a real duplicate occurrence.
            another_full = workshop.followup(revision['revision_id'], keep_edit)
            ruleable = workshop.merge(full['followup_id'], another_full['followup_id'], conflict_plan)
            self.assertFalse(ruleable['publishable'])
            bad_range = [{'passage_id': 'p1', 'base_index': 1,
                          'continuing_branch': 'left', 'copy_range': [2, 3]}]
            self.assertEqual(workshop.decide(ruleable['merge_id'], bad_range, status=422)['error'],
                             'copy_range_mismatch')
            good = [{'passage_id': 'p1', 'base_index': 1,
                     'continuing_branch': 'left', 'copy_range': [4, 5]}]
            self.assertTrue(workshop.decide(ruleable['merge_id'], good)['publishable'])
            self.assertEqual(workshop.release(ruleable['merge_id'])['manuscript'], '稿-B')

    def test_two_branches_merge_conflict_blocks_release_until_decided(self):
        with Workshop() as workshop:
            revision = self._freeze_single_manuscript(workshop, author='B')
            delivery = self._delivered_receipt(workshop)
            workshop.annotate(delivery['receipt'], revision['revision_id'], 'p1', 1, 2, '批首个春')

            # Both follow-up branches retain the moved 春 (base index 1).
            left = workshop.followup(revision['revision_id'], MOVE_EDIT)
            right_edit = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'origin': [1, 2]}, {'origin': [2, 3]}, {'origin': [3, 4]},
            ]}]}
            right = workshop.followup(revision['revision_id'], right_edit)
            self.assertNotEqual(left['followup_id'], right['followup_id'])

            # Merge selects both surviving copies of base index 1. Both branches
            # retain indices 0, 1, 2 (the moved 春 lands at the end of each).
            plan = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]},
                {'origin': [1, 2]},
                {'origin': [2, 3]},
                {'origin': [1, 2]},
            ]}]}
            opened = workshop.merge(left['followup_id'], right['followup_id'], plan)
            self.assertFalse(opened['publishable'])
            self.assertEqual(opened['conflicts'], [{
                'passage_id': 'p1', 'base_index': 1, 'character': '春',
                'occurrence_ranges': [[1, 2], [3, 4]],
            }])
            # Release must be blocked while the conflict is unresolved.
            self.assertEqual(workshop.release(opened['merge_id'], status=422)['error'],
                             'unresolved_merge_conflict')
            view = workshop.merge_view(opened['merge_id'])
            self.assertFalse(view['resolved'])

            # A wrong copy range cannot be smuggled through.
            bad_decision = [{'passage_id': 'p1', 'base_index': 1,
                             'continuing_branch': 'left', 'copy_range': [2, 3]}]
            self.assertEqual(workshop.decide(opened['merge_id'], bad_decision, status=422)['error'],
                             'copy_range_mismatch')

            decisions = [{'passage_id': 'p1', 'base_index': 1,
                          'continuing_branch': 'left', 'copy_range': [3, 4]}]
            decided = workshop.decide(opened['merge_id'], decisions)
            self.assertTrue(decided['publishable'])
            released = workshop.release(opened['merge_id'])
            self.assertEqual(released['passages'], [{'id': 'p1', 'text': '甲春乙春'}])
            self.assertEqual(workshop.release(opened['merge_id'], status=409)['error'],
                             'already_published')

    def test_late_annotation_reads_back_on_published_draft_but_report_is_immutable(self):
        with Workshop() as workshop:
            revision = self._freeze_single_manuscript(workshop)
            delivery = self._delivered_receipt(workshop)
            # Freeze a completion report before any studio work.
            report = workshop.close()
            self.assertEqual(report['deliveries'], [{**delivery, 'feedback': []}])

            left = workshop.followup(revision['revision_id'], MOVE_EDIT)
            right = workshop.followup(revision['revision_id'], MOVE_EDIT)
            plan = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'insert': '春'}, {'origin': [2, 3]}, {'origin': [1, 2]},
            ]}]}
            opened = workshop.merge(left['followup_id'], right['followup_id'], plan)
            self.assertTrue(opened['publishable'])
            released = workshop.release(opened['merge_id'])
            self.assertEqual(released['passages'], [{'id': 'p1', 'text': '甲春乙春'}])

            # An annotation that arrives after the final draft exists must still read back.
            late = workshop.annotate(delivery['receipt'], revision['revision_id'], 'p1', 1, 2, '迟到旧批')
            reading = workshop.manuscript_view('稿-B')
            self.assertEqual(reading['revision_id'], released['revision_id'])
            self.assertEqual(len(reading['annotations']), 1)
            self.assertEqual(reading['annotations'][0]['comment'], '迟到旧批')
            self.assertEqual(reading['annotations'][0]['segments'], [{
                'status': 'retained', 'base_range': [1, 2],
                'output_range': [3, 4], 'text': '春',
            }])
            self.assertEqual(reading['annotations'][0]['annotation_id'], late['annotation_id'])

            # The already-generated completion report must not change.
            self.assertEqual(workshop.close(), report)
            scenario('studio-late', {'report_frozen': True, 'late_annotation': True},
                     [], report['deliveries'][0]['feedback'],
                     [[3, 4]], reading['annotations'][0]['segments'][0]['output_range'],
                     ['studio/annotations.py', 'feedback/completion.py'],
                     '迟到原件批注在新稿回读；已经生成的结课件不得改字。')

    def test_full_named_scenario_reopens_after_decision(self):
        with Workshop() as workshop:
            revision = self._freeze_single_manuscript(workshop)
            delivery = self._delivered_receipt(workshop)
            workshop.annotate(delivery['receipt'], revision['revision_id'], 'p1', 1, 2, '批首个春')

            left = workshop.followup(revision['revision_id'], MOVE_EDIT)
            right = workshop.followup(revision['revision_id'], MOVE_EDIT)
            # Both branches keep the same moved glyph, so the merge must stop issuance.
            plan = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'insert': '春'}, {'origin': [2, 3]},
                {'origin': [1, 2]}, {'origin': [1, 2]},
            ]}]}
            opened = workshop.merge(left['followup_id'], right['followup_id'], plan)
            self.assertEqual(workshop.release(opened['merge_id'], status=422)['error'],
                             'unresolved_merge_conflict')

            decisions = [{'passage_id': 'p1', 'base_index': 1,
                          'continuing_branch': 'left', 'copy_range': [4, 5]}]
            workshop.decide(opened['merge_id'], decisions)
            released = workshop.release(opened['merge_id'])
            # The continuing copy keeps identity; the second copy is now identity-less.
            reading = workshop.manuscript_view('稿-B')
            self.assertEqual(reading['passages'], [{'id': 'p1', 'text': '甲春乙春春'}])
            note = reading['annotations'][0]
            self.assertEqual(note['target_state'], 'retained')
            self.assertEqual(note['segments'][0]['output_range'], [3, 4])
            self.assertEqual(released['revision_id'], reading['revision_id'])

            # Restart both sides and confirm persistence.
            workshop.restart()
            after = workshop.manuscript_view('稿-B')
            self.assertEqual(after['annotations'], reading['annotations'])
            self.assertEqual(after['passages'], reading['passages'])
