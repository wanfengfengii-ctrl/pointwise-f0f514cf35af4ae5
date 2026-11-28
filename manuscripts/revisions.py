from dataclasses import dataclass

from manuscripts.passages import Passage
from wire import Problem, positive_int


@dataclass(frozen=True)
class Revision:
    revision_id: int
    manuscript: str
    author: str
    passages: tuple[Passage, ...]

    def to_dict(self):
        return {
            'revision_id': self.revision_id,
            'manuscript': self.manuscript,
            'author': self.author,
            'passages': [passage.to_dict() for passage in self.passages],
        }


def append_revision(connection, manuscript, author, passages):
    cursor = connection.execute('INSERT INTO revisions (manuscript) VALUES (?)', (manuscript,))
    revision_id = cursor.lastrowid
    connection.executemany(
        'INSERT INTO passages (revision_id, position, passage_id, body) VALUES (?, ?, ?, ?)',
        ((revision_id, position, passage.id, passage.text) for position, passage in enumerate(passages)),
    )
    return Revision(revision_id, manuscript, author, passages)


def get_revision(connection, revision_id):
    positive_int(revision_id, 'invalid_revision')
    row = connection.execute(
        '''SELECT r.manuscript, m.author FROM revisions r
           JOIN manuscripts m ON m.manuscript = r.manuscript WHERE r.revision_id = ?''',
        (revision_id,),
    ).fetchone()
    if row is None:
        raise Problem('revision_not_found', 404)
    passages = connection.execute(
        'SELECT passage_id, body FROM passages WHERE revision_id = ? ORDER BY position',
        (revision_id,),
    )
    return Revision(revision_id, row['manuscript'], row['author'], tuple(Passage(*p) for p in passages))
