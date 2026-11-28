from manuscripts.revisions import get_revision
from wire import Problem


def find_manuscript_author(connection, manuscript):
    row = connection.execute(
        'SELECT author FROM manuscripts WHERE manuscript = ?', (manuscript,)
    ).fetchone()
    return row['author'] if row is not None else None


def bind_manuscript_author(connection, manuscript, author):
    current = find_manuscript_author(connection, manuscript)
    if current is None:
        connection.execute(
            'INSERT INTO manuscripts (manuscript, author) VALUES (?, ?)', (manuscript, author)
        )
    elif current != author:
        raise Problem('author_mismatch', 409)


def read_revision(connection, revision_id):
    return get_revision(connection, revision_id)
