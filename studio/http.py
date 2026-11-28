"""HTTP entry points for the in-class revision studio (follow-ups, merges,
character-level annotations). They share the dispatch database and, for
annotation intake, the offline desk's first-handled receipts."""
from functools import partial

from dispatch.http import DeskReadClient
from dispatch.storage import dispatch_transaction, initialize_dispatch_store
from http.server import ThreadingHTTPServer

from studio.annotations import (
    create_annotation,
    view_followup,
    view_manuscript,
    view_merge,
)
from studio.followups import followup_to_dict, get_followup, store_followup
from studio.merging import (
    build_merge_plan,
    get_merge_plan,
    publish_merge,
    published_origins,
    resolve_merge,
    store_merge_plan,
)
from wire import JSONHandler, positive_int


class StudioHandler(JSONHandler):
    """JSON endpoints for follow-up drafts, merges and annotation tracking."""


def save_followup(database, revision_id, edit):
    positive_int(revision_id, 'invalid_revision')
    with dispatch_transaction(database) as connection:
        followup_id, branch_no, revision, passages = store_followup(connection, revision_id, edit)
        record = get_followup(connection, followup_id)
    return followup_to_dict(record)


def open_merge(database, left_followup_id, right_followup_id, plan):
    with dispatch_transaction(database) as connection:
        revision, left, right, passages, conflicts = build_merge_plan(
            connection, left_followup_id, right_followup_id, plan
        )
        merge_id, merge_key = store_merge_plan(
            connection, left_followup_id, right_followup_id, plan,
            revision, left, right, passages, conflicts,
        )
        record = get_merge_plan(connection, merge_id)
    return {
        'merge_id': merge_id,
        'merge_key': merge_key,
        'manuscript': record['manuscript'],
        'base_revision_id': record['base_revision_id'],
        'left_followup_id': record['left_followup_id'],
        'right_followup_id': record['right_followup_id'],
        'publishable': not conflicts,
        'conflicts': list(conflicts),
        'passages': [{'id': item['id'], 'text': item['text']} for item in record['passages']],
    }


def decide_merge(database, merge_id, decisions):
    positive_int(merge_id, 'invalid_merge')
    with dispatch_transaction(database) as connection:
        plan = resolve_merge(connection, merge_id, decisions)
        final_passages = published_origins(plan)
        remaining = set()
        for passage in final_passages:
            seen = set()
            for index in passage['origins']:
                if index is not None:
                    if index in seen:
                        remaining.add((passage['id'], index))
                    seen.add(index)
        publishable = not remaining
    return {
        'merge_id': plan['merge_id'],
        'merge_key': plan['merge_key'],
        'resolved': True,
        'publishable': publishable,
        'decisions': plan['decisions'],
    }


def release_merge(database, merge_id):
    positive_int(merge_id, 'invalid_merge')
    with dispatch_transaction(database) as connection:
        revision, _origins = publish_merge(connection, merge_id)
    return {
        'merge_id': merge_id,
        'revision_id': revision.revision_id,
        'manuscript': revision.manuscript,
        'passages': [passage.to_dict() for passage in revision.passages],
    }


def annotate(database, desk, receipt, revision_id, passage_id, start, end, comment):
    positive_int(revision_id, 'invalid_revision')
    with dispatch_transaction(database) as connection:
        return create_annotation(
            connection, desk, receipt, revision_id, passage_id, start, end, comment
        )


def read_followup_view(database, followup_id):
    positive_int(followup_id, 'invalid_followup')
    with dispatch_transaction(database) as connection:
        return view_followup(connection, followup_id)


def read_merge_view(database, merge_id):
    positive_int(merge_id, 'invalid_merge')
    with dispatch_transaction(database) as connection:
        return view_merge(connection, merge_id)


def read_manuscript_view(database, manuscript):
    with dispatch_transaction(database) as connection:
        return view_manuscript(connection, manuscript)


def serve_studio(database, desk_port, port=0):
    initialize_dispatch_store(database)
    desk = DeskReadClient(desk_port)
    server = ThreadingHTTPServer(('127.0.0.1', port), StudioHandler)
    server.routes = {
        '/save_followup': partial(save_followup, database),
        '/open_merge': partial(open_merge, database),
        '/decide_merge': partial(decide_merge, database),
        '/release_merge': partial(release_merge, database),
        '/annotate': partial(annotate, database, desk),
        '/followup_view': partial(read_followup_view, database),
        '/merge_view': partial(read_merge_view, database),
        '/manuscript_view': partial(read_manuscript_view, database),
    }
    return server
