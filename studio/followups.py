"""Frozen-revision follow-up drafts: character-identity-preserving edits."""
import json
from dataclasses import dataclass

from manuscripts.revisions import get_revision
from studio.provenance import CompiledEdit, compile_edit, part_list_from_dict, part_list_to_dict
from wire import Problem, encode, positive_int, text


@dataclass(frozen=True)
class FollowupPassage:
    passage_id: str
    text: str
    origins: tuple[int | None, ...]
    edit: list


def _validate_edit_shape(edit):
    if not isinstance(edit, dict) or set(edit) != {'passages'}:
        raise Problem('invalid_edit')
    passages = edit['passages']
    if not isinstance(passages, list) or not passages:
        raise Problem('empty_edit')
    seen = set()
    normalized = []
    for item in passages:
        if not isinstance(item, dict) or set(item) != {'passage_id', 'parts'}:
            raise Problem('invalid_edit')
        passage_id = text(item['passage_id'], 'invalid_passage_id')
        if passage_id in seen:
            raise Problem('duplicate_passage')
        seen.add(passage_id)
        parts = part_list_from_dict(item['parts'])
        normalized.append({'passage_id': passage_id, 'parts': parts})
    return normalized


def build_followup(revision, edit):
    """Compile an edit against every frozen passage, enforcing identity rules."""
    normalized = _validate_edit_shape(edit)
    base_by_id = {passage.id: passage for passage in revision.passages}
    if set(base_by_id) != {item['passage_id'] for item in normalized}:
        raise Problem('edit_passage_mismatch')
    result = []
    for item in normalized:
        passage = base_by_id[item['passage_id']]
        compiled: CompiledEdit = compile_edit(passage.text, item['parts'])
        if not compiled.text.strip():
            raise Problem('empty_passage')
        result.append(FollowupPassage(
            passage_id=passage.id,
            text=compiled.text,
            origins=compiled.origins,
            edit=part_list_to_dict(item['parts']),
        ))
    return tuple(result)


def store_followup(connection, revision_id, edit):
    revision = get_revision(connection, revision_id)
    passages = build_followup(revision, edit)
    branch_no = connection.execute(
        'SELECT COALESCE(MAX(branch_no), 0) + 1 FROM followups WHERE base_revision_id = ?',
        (revision_id,),
    ).fetchone()[0]
    cursor = connection.execute(
        'INSERT INTO followups (manuscript, base_revision_id, branch_no, edit_json) VALUES (?, ?, ?, ?)',
        (revision.manuscript, revision_id, branch_no, encode(edit)),
    )
    followup_id = cursor.lastrowid
    connection.executemany(
        '''INSERT INTO followup_passages (followup_id, position, passage_id, body, origins_json)
           VALUES (?, ?, ?, ?, ?)''',
        ((followup_id, position, passage.passage_id, passage.text, encode(list(passage.origins)))
         for position, passage in enumerate(passages)),
    )
    return followup_id, branch_no, revision, passages


def get_followup(connection, followup_id):
    positive_int(followup_id, 'invalid_followup')
    row = connection.execute(
        'SELECT followup_id, manuscript, base_revision_id, branch_no, edit_json FROM followups WHERE followup_id = ?',
        (followup_id,),
    ).fetchone()
    if row is None:
        raise Problem('followup_not_found', 404)
    passages = connection.execute(
        'SELECT passage_id, body, origins_json FROM followup_passages WHERE followup_id = ? ORDER BY position',
        (followup_id,),
    )
    return {
        'followup_id': row['followup_id'],
        'followup_key': f'F-{row["followup_id"]}',
        'manuscript': row['manuscript'],
        'base_revision_id': row['base_revision_id'],
        'branch_no': row['branch_no'],
        'edit': json.loads(row['edit_json']),
        'passages': tuple({
            'id': item['passage_id'],
            'text': item['body'],
            'origins': tuple(json.loads(item['origins_json'])),
        } for item in passages),
    }


def followup_to_dict(record):
    return {
        'followup_id': record['followup_id'],
        'followup_key': record['followup_key'],
        'manuscript': record['manuscript'],
        'base_revision_id': record['base_revision_id'],
        'branch_no': record['branch_no'],
        'passages': [{'id': item['id'], 'text': item['text']} for item in record['passages']],
    }
