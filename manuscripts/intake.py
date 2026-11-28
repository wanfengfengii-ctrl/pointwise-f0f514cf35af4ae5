from dispatch.storage import dispatch_transaction
from manuscripts.catalog import bind_manuscript_author
from manuscripts.passages import validate_passages
from manuscripts.revisions import append_revision
from wire import text


def record_manuscript(connection, author, manuscript, passages):
    text(author, 'invalid_author')
    text(manuscript, 'invalid_manuscript')
    validated = validate_passages(passages)
    bind_manuscript_author(connection, manuscript, author)
    return append_revision(connection, manuscript, author, validated)


def put_manuscript(database, author, manuscript, passages):
    with dispatch_transaction(database) as connection:
        revision = record_manuscript(connection, author, manuscript, passages)
    return revision.to_dict()
