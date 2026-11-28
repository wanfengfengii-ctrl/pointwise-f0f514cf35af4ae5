"""Character-level annotations anchored to a frozen original revision.

An annotation addresses the original by first-handled receipt (首执), the
original revision, the original passage and a zero-based half-open character
range. Views against follow-up drafts, merge plans or published final drafts
re-anchor every annotation using the character origins so the author can tell
whether the comment points at an original character that survives, a retained
fragment, or text that no longer exists.
"""
from dataclasses import dataclass

from manuscripts.revisions import get_revision
from studio.merging import get_merge_plan, plan_conflicts, published_origins
from studio.provenance import range_tuple, resolve_annotation
from wire import Problem, text


@dataclass(frozen=True)
class Annotation:
    annotation_id: int
    revision_id: int
    passage_id: str
    start_index: int
    end_index: int
    original_text: str
    comment: str
    receipt: str | None
    created_sequence: int

    def to_dict(self):
        return {
            'annotation_id': self.annotation_id,
            'revision_id': self.revision_id,
            'passage_id': self.passage_id,
            'range': [self.start_index, self.end_index],
            'original_text': self.original_text,
            'comment': self.comment,
            'receipt': self.receipt,
            'created_sequence': self.created_sequence,
        }


def _passage_index(revision, passage_id):
    for position, passage in enumerate(revision.passages):
        if passage.id == passage_id:
            return position, passage
    raise Problem('passage_not_found', 422)


def create_annotation(connection, desk, receipt, revision_id, passage_id, start, end, comment):
    text(receipt, 'invalid_receipt')
    text(passage_id, 'invalid_passage_id')
    text(comment, 'empty_annotation')
    start, end = range_tuple([start, end], 'invalid_range')
    revision = get_revision(connection, revision_id)
    _, passage = _passage_index(revision, passage_id)
    if end > len(passage.text):
        raise Problem('range_out_of_bounds')
    delivery = desk.receipt(receipt)
    if delivery is None:
        raise Problem('receipt_not_found', 404)
    if delivery['revision_id'] != revision_id:
        raise Problem('annotation_revision_mismatch', 422)
    if not any(item['id'] == passage_id for item in delivery['passages']):
        raise Problem('passage_not_delivered', 422)
    sequence = connection.execute(
        'SELECT COALESCE(MAX(created_sequence), 0) + 1 FROM annotations'
    ).fetchone()[0]
    cursor = connection.execute(
        '''INSERT INTO annotations
           (revision_id, passage_id, start_index, end_index, original_text, comment, receipt, created_sequence)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
        (revision_id, passage_id, start, end, passage.text[start:end], comment, receipt, sequence),
    )
    row = connection.execute(
        'SELECT * FROM annotations WHERE annotation_id = ?', (cursor.lastrowid,)
    ).fetchone()
    return Annotation(**dict(row)).to_dict()


def _read_annotations(connection, revision_id):
    rows = connection.execute(
        '''SELECT annotation_id, revision_id, passage_id, start_index, end_index, original_text,
                  comment, receipt, created_sequence
           FROM annotations WHERE revision_id = ? ORDER BY created_sequence''',
        (revision_id,),
    )
    return [Annotation(**dict(row)) for row in rows]


def _view_against(connection, revision_id, target_passages):
    """target_passages: tuple of dicts with id, text, origins against revision_id."""
    revision = get_revision(connection, revision_id)
    base_by_id = {passage.id: passage.text for passage in revision.passages}
    target_by_id = {passage['id']: passage for passage in target_passages}
    if set(base_by_id) != set(target_by_id):
        raise Problem('target_passage_mismatch', 422)
    result = []
    for note in _read_annotations(connection, revision_id):
        target = target_by_id[note.passage_id]
        segments = resolve_annotation(
            base_by_id[note.passage_id], target['origins'], note.start_index, note.end_index,
        )
        statuses = {segment['status'] for segment in segments}
        if 'deleted' in statuses:
            # Some of the original characters no longer exist; surviving parts
            # are still shown as their own retained fragments.
            target_state = 'missing' if statuses == {'deleted'} else 'partial'
        else:
            target_state = 'retained'
        result.append({
            **note.to_dict(),
            'target_state': target_state,
            'segments': segments,
        })
    return result


def view_followup(connection, followup_id):
    from studio.followups import get_followup
    record = get_followup(connection, followup_id)
    annotations = _view_against(connection, record['base_revision_id'], record['passages'])
    return {
        'kind': 'followup',
        'followup_id': record['followup_id'],
        'followup_key': record['followup_key'],
        'base_revision_id': record['base_revision_id'],
        'passages': [{'id': item['id'], 'text': item['text']} for item in record['passages']],
        'annotations': annotations,
    }


def view_merge(connection, merge_id):
    plan = get_merge_plan(connection, merge_id)
    conflicts = plan_conflicts(plan)
    if plan['decisions'] is None:
        target_passages = plan['passages']
        publishable = not conflicts
    else:
        target_passages = published_origins(plan)
        publishable = not conflicts
    annotations = _view_against(connection, plan['base_revision_id'], target_passages)
    return {
        'kind': 'merge',
        'merge_id': plan['merge_id'],
        'merge_key': plan['merge_key'],
        'base_revision_id': plan['base_revision_id'],
        'resolved': plan['decisions'] is not None,
        'publishable': publishable,
        'conflicts': list(conflicts),
        'passages': [{'id': item['id'], 'text': item['text']} for item in target_passages],
        'annotations': annotations,
    }


def latest_publication(connection, manuscript):
    row = connection.execute(
        '''SELECT revision_id, base_revision_id, merge_id FROM publications
           WHERE manuscript = ? ORDER BY publication_id DESC LIMIT 1''',
        (manuscript,),
    ).fetchone()
    return dict(row) if row is not None else None


def view_manuscript(connection, manuscript):
    """Read back every original annotation against the current final text.

    Late annotations that arrive after the final draft is published are still
    re-anchored here. A frozen completion report (结课件) is never rewritten by
    this view; only this read model changes.
    """
    text(manuscript, 'invalid_manuscript')
    publication = latest_publication(connection, manuscript)
    if publication is None:
        raise Problem('manuscript_not_published', 404)
    if publication['merge_id'] is None:
        raise Problem('manuscript_not_published', 404)
    plan = get_merge_plan(connection, publication['merge_id'])
    final_passages = published_origins(plan) if plan['decisions'] is not None else plan['passages']
    annotations = _view_against(connection, publication['base_revision_id'], final_passages)
    return {
        'kind': 'published',
        'manuscript': manuscript,
        'revision_id': publication['revision_id'],
        'base_revision_id': publication['base_revision_id'],
        'merge_id': publication['merge_id'],
        'passages': [{'id': item['id'], 'text': item['text']} for item in final_passages],
        'annotations': annotations,
    }
