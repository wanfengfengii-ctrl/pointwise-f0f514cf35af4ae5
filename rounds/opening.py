from dataclasses import dataclass

from dispatch.storage import dispatch_transaction
from rounds.materials import resolve_round_materials, save_round_materials
from rounds.roster import RoundRoster, build_roster
from wire import Problem, text


@dataclass(frozen=True)
class WorkshopRound:
    round_id: str
    state: str
    roster: RoundRoster


def create_round(connection, round_id, members, revision_ids):
    text(round_id, 'invalid_round_id')
    roster = build_roster(members)
    if connection.execute('SELECT 1 FROM rounds WHERE round_id = ?', (round_id,)).fetchone():
        raise Problem('round_exists', 409)
    materials = resolve_round_materials(connection, round_id, roster, revision_ids)
    connection.execute("INSERT INTO rounds (round_id, state) VALUES (?, 'open')", (round_id,))
    connection.executemany(
        'INSERT INTO round_members (round_id, member, position) VALUES (?, ?, ?)',
        ((round_id, member, i) for i, member in enumerate(roster.members)),
    )
    save_round_materials(connection, materials)
    return {
        'round_id': round_id,
        'state': 'open',
        'members': list(roster.members),
        'materials': [material.to_dict() for material in materials],
    }


def open_round(database, round_id, members, revision_ids):
    with dispatch_transaction(database) as connection:
        return create_round(connection, round_id, members, revision_ids)


def read_round(connection, round_id):
    row = connection.execute('SELECT state FROM rounds WHERE round_id = ?', (round_id,)).fetchone()
    if row is None:
        raise Problem('round_not_found', 404)
    members = connection.execute(
        'SELECT member FROM round_members WHERE round_id = ? ORDER BY position', (round_id,)
    )
    return WorkshopRound(round_id, row['state'], RoundRoster(tuple(member['member'] for member in members)))
