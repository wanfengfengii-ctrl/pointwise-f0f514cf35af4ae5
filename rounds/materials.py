from dataclasses import dataclass

from manuscripts.catalog import read_revision
from manuscripts.revisions import Revision
from rounds.roster import check_round_member
from wire import Problem, fingerprint


@dataclass(frozen=True)
class FrozenMaterial:
    round_id: str
    revision: Revision

    def to_dict(self):
        return {'round_id': self.round_id, **self.revision.to_dict()}

    def digest(self):
        return fingerprint(self.to_dict())


def resolve_round_materials(connection, round_id, roster, revision_ids):
    if not isinstance(revision_ids, list) or not revision_ids:
        raise Problem('empty_materials')
    materials = []
    authors = set()
    for revision_id in revision_ids:
        revision = read_revision(connection, revision_id)
        check_round_member(roster, revision.author)
        if revision.author in authors:
            raise Problem('duplicate_frozen_author')
        authors.add(revision.author)
        materials.append(FrozenMaterial(round_id, revision))
    return tuple(materials)


def save_round_materials(connection, materials):
    connection.executemany(
        'INSERT INTO round_materials (round_id, author, revision_id, position) VALUES (?, ?, ?, ?)',
        ((m.round_id, m.revision.author, m.revision.revision_id, i) for i, m in enumerate(materials)),
    )


def read_round_material(connection, round_id, author):
    row = connection.execute(
        'SELECT revision_id FROM round_materials WHERE round_id = ? AND author = ?',
        (round_id, author),
    ).fetchone()
    if row is None:
        raise Problem('material_not_frozen', 422)
    return FrozenMaterial(round_id, read_revision(connection, row['revision_id']))
