"""Two-branch follow-up merge plans and the final manuscript.

A plan is the same part-list representation as a follow-up edit, but base
indices may occur twice: once per branch. A duplicated index means both
follow-up branches retained the same original character and both were selected
for the final draft. Such an index is reported as an unresolved conflict and
the plan cannot be published until the author explicitly decides which branch
is the continuation and which occurrence is treated as a new, identity-less
copy.
"""
import json
from dataclasses import dataclass

from manuscripts.revisions import append_revision, get_revision
from studio.followups import get_followup
from studio.provenance import compile_edit, range_tuple
from wire import Problem, encode, positive_int, text

@dataclass(frozen=True)
class MergePassage:
    passage_id: str
    text: str
    origins: tuple[int | None, ...]
    duplicates: tuple[int, ...]


def _branch_origin_set(record):
    return {
        passage['id']: frozenset(index for index in passage['origins'] if index is not None)
        for passage in record['passages']
    }


def _validate_plan_shape(plan):
    if not isinstance(plan, dict) or set(plan) != {'passages'}:
        raise Problem('invalid_merge_plan')
    passages = plan['passages']
    if not isinstance(passages, list) or not passages:
        raise Problem('empty_merge_plan')
    seen = set()
    normalized = []
    for item in passages:
        if not isinstance(item, dict) or set(item) != {'passage_id', 'parts'}:
            raise Problem('invalid_merge_plan')
        passage_id = text(item['passage_id'], 'invalid_passage_id')
        if passage_id in seen:
            raise Problem('duplicate_passage')
        seen.add(passage_id)
        parts = item['parts']
        if not isinstance(parts, list) or not parts:
            raise Problem('empty_merge_plan')
        normalized.append({'passage_id': passage_id, 'parts': parts})
    return normalized


def build_merge_plan(connection, left_id, right_id, plan):
    positive_int(left_id, 'invalid_followup')
    positive_int(right_id, 'invalid_followup')
    if left_id == right_id:
        raise Problem('same_followup_merge')
    left = get_followup(connection, left_id)
    right = get_followup(connection, right_id)
    if left['manuscript'] != right['manuscript'] or left['base_revision_id'] != right['base_revision_id']:
        raise Problem('followup_binding_mismatch', 422)
    revision = get_revision(connection, left['base_revision_id'])
    base_by_id = {passage.id: passage for passage in revision.passages}
    normalized = _validate_plan_shape(plan)
    if set(base_by_id) != {item['passage_id'] for item in normalized}:
        raise Problem('merge_passage_mismatch')

    left_sets = _branch_origin_set(left)
    right_sets = _branch_origin_set(right)
    merged_passages = []
    conflicts = []
    for item in normalized:
        passage_id = item['passage_id']
        base_text = base_by_id[passage_id].text
        compiled = compile_edit(base_text, item['parts'], reject_duplicates=False)
        if not compiled.text.strip():
            raise Problem('empty_passage')
        # Every retained character must be available in at least one selected branch.
        for index in set(i for i in compiled.origins if i is not None):
            if index not in left_sets[passage_id] and index not in right_sets[passage_id]:
                raise Problem('merge_origin_not_retained', 422)
        for index in compiled.duplicate_origins:
            occurrences = [position for position, origin in enumerate(compiled.origins) if origin == index]
            # A duplicated identity is a conflict only when both branches kept the
            # glyph. If one branch already dropped it, the second occurrence has no
            # branch source and cannot be accepted.
            if index not in left_sets[passage_id] or index not in right_sets[passage_id]:
                raise Problem('merge_origin_not_retained', 422)
            conflicts.append({
                'passage_id': passage_id,
                'base_index': index,
                'character': base_text[index],
                'occurrence_ranges': [[position, position + 1] for position in occurrences],
            })
        merged_passages.append(MergePassage(
            passage_id=passage_id,
            text=compiled.text,
            origins=compiled.origins,
            duplicates=compiled.duplicate_origins,
        ))
    return revision, left, right, tuple(merged_passages), tuple(conflicts)


def store_merge_plan(connection, left_id, right_id, plan, revision, left, right, passages, conflicts):
    existing = connection.execute(
        'SELECT merge_id FROM merge_plans WHERE left_followup_id = ? AND right_followup_id = ?',
        (left_id, right_id),
    ).fetchone()
    if existing is not None:
        raise Problem('merge_plan_exists', 409)
    cursor = connection.execute(
        '''INSERT INTO merge_plans (manuscript, base_revision_id, left_followup_id, right_followup_id, plan_json)
           VALUES (?, ?, ?, ?, ?)''',
        (revision.manuscript, revision.revision_id, left_id, right_id, encode(plan)),
    )
    merge_id = cursor.lastrowid
    connection.executemany(
        '''INSERT INTO merge_passages (merge_id, position, passage_id, body, origins_json)
           VALUES (?, ?, ?, ?, ?)''',
        ((merge_id, position, passage.passage_id, passage.text, encode(list(passage.origins)))
         for position, passage in enumerate(passages)),
    )
    return merge_id, f'M-{merge_id}'


def get_merge_plan(connection, merge_id):
    positive_int(merge_id, 'invalid_merge')
    row = connection.execute(
        '''SELECT merge_id, manuscript, base_revision_id, left_followup_id, right_followup_id,
                  plan_json, decision_json FROM merge_plans WHERE merge_id = ?''',
        (merge_id,),
    ).fetchone()
    if row is None:
        raise Problem('merge_not_found', 404)
    passages = connection.execute(
        'SELECT passage_id, body, origins_json FROM merge_passages WHERE merge_id = ? ORDER BY position',
        (merge_id,),
    )
    return {
        'merge_id': row['merge_id'],
        'merge_key': f'M-{row["merge_id"]}',
        'manuscript': row['manuscript'],
        'base_revision_id': row['base_revision_id'],
        'left_followup_id': row['left_followup_id'],
        'right_followup_id': row['right_followup_id'],
        'plan': json.loads(row['plan_json']),
        'decisions': json.loads(row['decision_json']) if row['decision_json'] is not None else None,
        'passages': tuple({
            'id': item['passage_id'],
            'text': item['body'],
            'origins': tuple(json.loads(item['origins_json'])),
        } for item in passages),
    }


def plan_conflicts(plan):
    conflicts = []
    base_revision = None  # passed in by caller via passages
    for passage in plan['passages']:
        counts = {}
        for index in passage['origins']:
            if index is not None:
                counts[index] = counts.get(index, 0) + 1
        for index, count in sorted(counts.items()):
            if count > 1:
                positions = [position for position, origin in enumerate(passage['origins']) if origin == index]
                conflicts.append({
                    'passage_id': passage['id'],
                    'base_index': index,
                    'character': passage['text'][positions[0]],
                    'occurrence_ranges': [[position, position + 1] for position in positions],
                })
    return tuple(conflicts)


def _validate_decisions(plan, decisions, branch_origins):
    if not isinstance(decisions, list) or not decisions:
        raise Problem('invalid_decisions')
    conflicts = plan_conflicts(plan)
    keys = {(item['passage_id'], item['base_index']) for item in conflicts}
    decided = set()
    for item in decisions:
        if not isinstance(item, dict) or set(item) != {'passage_id', 'base_index', 'continuing_branch', 'copy_range'}:
            raise Problem('invalid_decisions')
        passage_id = text(item['passage_id'], 'invalid_passage_id')
        if type(item['base_index']) is not int or item['base_index'] < 0:
            raise Problem('invalid_decisions')
        key = (passage_id, item['base_index'])
        if key not in keys or key in decided:
            raise Problem('decision_conflict_mismatch', 422)
        decided.add(key)
        branch = item['continuing_branch']
        if branch not in ('left', 'right'):
            raise Problem('invalid_branch')
        # The declared continuing branch must actually retain this origin.
        if item['base_index'] not in branch_origins[branch][passage_id]:
            raise Problem('branch_origin_mismatch', 422)
        copy_range = range_tuple(item['copy_range'], 'invalid_range')
        match = next(conflict for conflict in conflicts
                     if conflict['passage_id'] == passage_id and conflict['base_index'] == item['base_index'])
        if list(copy_range) not in match['occurrence_ranges']:
            raise Problem('copy_range_mismatch', 422)
    if decided != keys:
        raise Problem('decision_conflict_mismatch', 422)


def resolve_merge(connection, merge_id, decisions):
    plan = get_merge_plan(connection, merge_id)
    if plan['decisions'] is not None:
        raise Problem('merge_already_resolved', 409)
    branch_origins = {
        'left': _branch_origin_set(get_followup(connection, plan['left_followup_id'])),
        'right': _branch_origin_set(get_followup(connection, plan['right_followup_id'])),
    }
    _validate_decisions(plan, decisions, branch_origins)
    connection.execute('UPDATE merge_plans SET decision_json = ? WHERE merge_id = ?',
                       (encode(decisions), merge_id))
    plan['decisions'] = decisions
    return plan


def published_origins(plan):
    """Apply explicit decisions: the chosen copy occurrence loses identity."""
    decisions = {(item['passage_id'], item['base_index']): item for item in plan['decisions']}
    passages = []
    for passage in plan['passages']:
        origins = list(passage['origins'])
        # Keep the first occurrence whose range is not the declared copy.
        copy_ranges = {}
        for (passage_id, base_index), item in decisions.items():
            if passage_id == passage['id']:
                copy_ranges[base_index] = tuple(item['copy_range'])
        for base_index, (copy_start, copy_end) in copy_ranges.items():
            for position in range(copy_start, copy_end):
                if origins[position] == base_index:
                    origins[position] = None
        passages.append({**passage, 'origins': tuple(origins)})
    return tuple(passages)


def publish_merge(connection, merge_id):
    plan = get_merge_plan(connection, merge_id)
    raw_conflicts = plan_conflicts(plan)
    # A plan without duplicate survivors needs no explicit decision. If it has
    # conflicts, every one of them must have been explicitly resolved first.
    if raw_conflicts and plan['decisions'] is None:
        raise Problem('unresolved_merge_conflict', 422)
    final_passages = published_origins(plan) if plan['decisions'] is not None else plan['passages']
    # After applying the decisions no base index may appear twice.
    for passage in final_passages:
        seen = set()
        for index in passage['origins']:
            if index is not None:
                if index in seen:
                    raise Problem('unresolved_merge_conflict', 422)
                seen.add(index)
    existing = connection.execute(
        'SELECT revision_id FROM publications WHERE merge_id = ?', (merge_id,),
    ).fetchone()
    if existing is not None:
        raise Problem('already_published', 409)
    from manuscripts.passages import Passage
    base = get_revision(connection, plan['base_revision_id'])
    revision = append_revision(
        connection, plan['manuscript'], base.author,
        tuple(Passage(passage['id'], passage['text']) for passage in final_passages),
    )
    connection.execute(
        '''INSERT INTO publications (manuscript, merge_id, revision_id, base_revision_id)
           VALUES (?, ?, ?, ?)''',
        (plan['manuscript'], merge_id, revision.revision_id, plan['base_revision_id']),
    )
    return revision, tuple(passage['origins'] for passage in final_passages)
