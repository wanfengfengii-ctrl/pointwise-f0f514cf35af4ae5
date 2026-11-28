from dataclasses import dataclass
from itertools import product
import json

from dispatch.eligibility import ReviewOption
from dispatch.graph import has_directed_cycle
from wire import Problem, encode, fingerprint, positive_int, text


@dataclass(frozen=True)
class OrderCommitment:
    round_id: str
    order_id: str
    kind: str
    options: tuple[ReviewOption, ...]
    outcome: dict | None

    def confirmed_edge(self):
        winner = self.outcome['delivery']['option_id']
        return next(option.edge for option in self.options if option.option_id == winner)

    def possible_edges(self):
        return ((), *((option.edge,) for option in self.options))


def _from_row(row):
    return OrderCommitment(
        row['round_id'], row['order_id'], row['kind'],
        tuple(ReviewOption(**value) for value in json.loads(row['options_json'])),
        json.loads(row['outcome_json']) if row['outcome_json'] is not None else None,
    )


def read_commitments(connection, round_id):
    rows = connection.execute(
        'SELECT * FROM commitments WHERE round_id = ? ORDER BY order_id', (round_id,)
    )
    return tuple(_from_row(row) for row in rows)


def read_order_commitment(connection, round_id, order_id):
    row = connection.execute(
        'SELECT * FROM commitments WHERE round_id = ? AND order_id = ?', (round_id, order_id)
    ).fetchone()
    return _from_row(row) if row is not None else None


def store_order_commitment(connection, round_id, order_id, kind, options):
    connection.execute(
        'INSERT INTO commitments (round_id, order_id, kind, options_json) VALUES (?, ?, ?, ?)',
        (round_id, order_id, kind, encode([option.to_dict() for option in options])),
    )


def _matches_outcome(order, outcome):
    if not isinstance(outcome, dict) or outcome.get('state') != 'delivered':
        return False
    delivery = outcome.get('delivery')
    if not isinstance(delivery, dict):
        return False
    for record in (outcome, delivery):
        if (record.get('round_id'), record.get('order_id')) != (order.round_id, order.order_id):
            return False
    winner = next((o for o in order.options if o.option_id == delivery.get('option_id')), None)
    if winner is None:
        return False
    excluded = sorted(o.option_id for o in order.options if o.option_id != winner.option_id)
    if outcome.get('excluded_option_ids') != excluded:
        return False
    if any(delivery.get(key) != value for key, value in winner.to_dict().items()):
        return False
    try:
        positive_int(delivery.get('sequence'))
        text(delivery.get('receipt'))
        material = {key: delivery[key] for key in ('round_id', 'revision_id', 'author', 'manuscript', 'passages')}
        return fingerprint(material) == winner.material_digest
    except (KeyError, Problem, ValueError):
        return False


def apply_confirmed_delivery(connection, round_id, order_id, outcome):
    order = read_order_commitment(connection, round_id, order_id)
    if order is None or order.outcome is not None:
        return None if order is None else order.outcome
    if not _matches_outcome(order, outcome):
        return None
    connection.execute(
        'UPDATE commitments SET outcome_json = ? WHERE round_id = ? AND order_id = ?',
        (encode(outcome), round_id, order_id),
    )
    return outcome


def assess_commitments(commitments, proposed):
    fixed = set()
    alternatives = []
    for order in commitments:
        if order.outcome is not None:
            fixed.add(order.confirmed_edge())
        elif order.kind == 'online':
            fixed.add(order.options[0].edge)
        else:
            alternatives.append(order.possible_edges())

    candidate_edges = {option.edge for option in proposed}
    decisions = set()
    for combination in product(*alternatives):
        edges = fixed.union(*combination)
        decisions.add(all(not has_directed_cycle(edges | {candidate}) for candidate in candidate_edges))
        if len(decisions) == 2:
            return 'pending'
    return 'approved' if True in decisions else 'conflict'
