import json

from desk.delivery import read_delivery_for_order
from desk.loading import read_loaded_order
from desk.storage import desk_read_snapshot
from wire import text


def read_order_outcome(database, round_id, order_id):
    text(round_id, 'invalid_round_id')
    text(order_id, 'invalid_order_id')
    identity = {'round_id': round_id, 'order_id': order_id}
    with desk_read_snapshot(database) as connection:
        loaded = read_loaded_order(connection, round_id, order_id)
        if loaded is None:
            return {**identity, 'state': 'unknown'}
        delivery = read_delivery_for_order(connection, round_id, order_id)
        if delivery is None:
            return {**identity, 'state': 'open'}
        excluded = sorted(
            option['option_id'] for option in loaded.order['options'] if option['option_id'] != delivery.option_id
        )
        return {
            **identity,
            'state': 'delivered',
            'delivery': delivery.to_dict(),
            'excluded_option_ids': excluded,
        }


def read_round_deliveries(database, round_id):
    text(round_id, 'invalid_round_id')
    with desk_read_snapshot(database) as connection:
        rows = connection.execute(
            'SELECT body_json FROM deliveries WHERE round_id = ? ORDER BY sequence', (round_id,)
        )
        deliveries = [json.loads(row['body_json']) for row in rows]
    return {'round_id': round_id, 'deliveries': deliveries}
