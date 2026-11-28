"""End-to-end demonstration of the in-class revision studio.

It freezes the single-passage original 「甲春乙春」, has a reviewer annotate the
first 春 (zero-based [1, 2)) against an offline first-handled receipt, then:

1. moves that real 春 to the end while inserting a fresh, identity-less 春 in
   its old slot, and shows the annotation follows only the moved glyph;
2. saves the same edit as two follow-up branches and merges both retained
   copies, proving issuance is blocked until the duplicate is explicitly ruled;
3. reopens after the ruling, publishes the final draft and reads back a late
   original annotation, while the already-frozen completion report stays put.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from desk.http import serve_desk
from dispatch.http import serve_dispatch
from studio.http import serve_studio
from dispatch.storage import dispatch_transaction, initialize_dispatch_store
from manuscripts.intake import record_manuscript
from wire import running_server, send_json


def call(port, route, **payload):
    status, result = send_json(port, '/' + route, payload)
    if status != 200:
        raise RuntimeError(f'{route} returned HTTP {status}: {result}')
    return result


MOVE_EDIT = {
    'passages': [{
        'passage_id': 'p1',
        'parts': [
            {'origin': [0, 1]},
            {'insert': '春'},
            {'origin': [2, 3]},
            {'origin': [1, 2]},
        ],
    }],
}


def main():
    with TemporaryDirectory(prefix='studio-demo-') as directory:
        directory = Path(directory)
        dispatch_db = directory / 'dispatch.sqlite3'
        initialize_dispatch_store(dispatch_db)
        with dispatch_transaction(dispatch_db) as connection:
            revision = record_manuscript(
                connection, author='B', manuscript='甲春稿',
                passages=[{'id': 'p1', 'text': '甲春乙春'}],
            )
            revision_id = revision.revision_id

        with running_server(serve_desk(directory / 'desk.sqlite3')) as desk, \
                running_server(serve_dispatch(dispatch_db, desk.server_port)) as dispatch, \
                running_server(serve_studio(dispatch_db, desk.server_port)) as studio:
            desk_port, dispatch_port, studio_port = (
                desk.server_port, dispatch.server_port, studio.server_port,
            )

            # Freeze the round and obtain a real first-handled receipt offline.
            call(dispatch_port, 'open_round', round_id='R', members=['A', 'B'],
                 revision_ids=[revision_id])
            issued = call(dispatch_port, 'issue', round_id='R', request_id='ab',
                          kind='online', options=[{'option_id': 'ab', 'reviewer': 'A', 'author': 'B'}])
            call(desk_port, 'load', round_id='R', order=issued['order'], materials=issued['materials'])
            delivery = call(desk_port, 'deliver', round_id='R', order_id='ab', option_id='ab')
            receipt = delivery['receipt']

            # Reviewer annotates the first 春: original [1, 2).
            call(studio_port, 'annotate', receipt=receipt, revision_id=revision_id,
                 passage_id='p1', start=1, end=2, comment='批首个「春」')

            # First follow-up: move the real glyph, insert a look-alike copy.
            left = call(studio_port, 'save_followup', revision_id=revision_id, edit=MOVE_EDIT)
            view = call(studio_port, 'followup_view', followup_id=left['followup_id'])
            moved_segment = view['annotations'][0]['segments'][0]

            # Two branches both retain the moved glyph; the merge must conflict.
            right = call(studio_port, 'save_followup', revision_id=revision_id, edit=MOVE_EDIT)
            plan = {'passages': [{'passage_id': 'p1', 'parts': [
                {'origin': [0, 1]}, {'insert': '春'}, {'origin': [2, 3]},
                {'origin': [1, 2]}, {'origin': [1, 2]},
            ]}]}
            opened = call(studio_port, 'open_merge',
                          left_followup_id=left['followup_id'],
                          right_followup_id=right['followup_id'], plan=plan)
            blocked = send_json(studio_port, '/release_merge',
                                {'merge_id': opened['merge_id']})

            # Explicit ruling: left branch continues; the second copy is identity-less.
            decisions = [{'passage_id': 'p1', 'base_index': 1,
                          'continuing_branch': 'left', 'copy_range': [4, 5]}]
            call(studio_port, 'decide_merge', merge_id=opened['merge_id'], decisions=decisions)
            released = call(studio_port, 'release_merge', merge_id=opened['merge_id'])

            # A late annotation on the original still reads back on the new draft.
            call(studio_port, 'annotate', receipt=receipt, revision_id=revision_id,
                 passage_id='p1', start=0, end=1, comment='迟到的「甲」批')
            reading = call(studio_port, 'manuscript_view', manuscript='甲春稿')

            # The frozen completion report keeps its original, pre-studio content.
            report = call(dispatch_port, 'close_round', round_id='R', close_id='studio-close')

    expected = {'moved_output_range': [3, 4], 'blocked_release': 'unresolved_merge_conflict',
                'final_text': '甲春乙春春', 'late_annotation_states': ['retained', 'retained'],
                'report_feedback_count': 0}
    actual = {
        'moved_output_range': moved_segment['output_range'],
        'blocked_release': blocked[1]['error'],
        'final_text': reading['passages'][0]['text'],
        'late_annotation_states': [note['target_state'] for note in reading['annotations']],
        'report_feedback_count': len(report['deliveries'][0]['feedback']),
    }
    if actual != expected:
        raise AssertionError((expected, actual))
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': 'studio-move-merge',
        'input': {'original': '甲春乙春', 'annotated_range': [1, 2],
                  'edit': 'move base index 1 to end, insert fresh 春 at old slot',
                  'branches': 2, 'merge': 'both retain moved glyph'},
        'expected': expected, 'actual': actual,
        'code_paths': ['studio/provenance.py', 'studio/followups.py', 'studio/merging.py',
                       'studio/annotations.py', 'studio/http.py'],
        'oracle': '批注只跟真正移动的原字；双稿同字未裁定停发，裁定后续存、副本失身份；迟到旧批新稿回读，结课件不改字。',
    }, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
