from dataclasses import dataclass
import json

from dispatch.commitments import apply_confirmed_delivery, read_order_commitment
from dispatch.storage import dispatch_transaction, open_dispatch_store
from wire import PeerUnavailable, Problem, encode, text


@dataclass(frozen=True)
class RequestStatus:
    state: str
    input_json: str
    result: dict


def read_request(connection, round_id, request_id):
    row = connection.execute(
        'SELECT state, input_json, result_json FROM requests WHERE round_id = ? AND request_id = ?',
        (round_id, request_id),
    ).fetchone()
    if row is None:
        return None
    return RequestStatus(row['state'], row['input_json'], json.loads(row['result_json']))


def check_request_input(previous, proposed):
    if previous is not None and previous.input_json != encode(proposed):
        raise Problem('request_mismatch', 409)


def save_request(connection, round_id, request_id, proposed, result):
    connection.execute(
        '''INSERT INTO requests (round_id, request_id, input_json, state, result_json)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT (round_id, request_id) DO UPDATE
           SET state = excluded.state, result_json = excluded.result_json''',
        (round_id, request_id, encode(proposed), result['state'], encode(result)),
    )


def refresh_order_outcome(database, desk, round_id, order_id):
    try:
        evidence = desk.outcome(round_id, order_id)
    except PeerUnavailable:
        evidence = None
    with dispatch_transaction(database) as connection:
        return apply_confirmed_delivery(connection, round_id, order_id, evidence)


def lookup(database, desk, round_id, request_id):
    text(round_id, 'invalid_round_id')
    text(request_id, 'invalid_request_id')
    with open_dispatch_store(database) as connection:
        request = read_request(connection, round_id, request_id)
        if request is None:
            raise Problem('request_not_found', 404)
        if request.state != 'approved':
            return request.result
        order = read_order_commitment(connection, round_id, request.result['order']['order_id'])
    outcome = order.outcome
    if outcome is None:
        outcome = refresh_order_outcome(database, desk, order.round_id, order.order_id)
    return {**request.result, 'outcome': outcome}
