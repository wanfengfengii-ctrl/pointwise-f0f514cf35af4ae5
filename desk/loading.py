from dataclasses import dataclass
import json

from desk.storage import desk_transaction
from manuscripts.passages import validate_passages
from wire import Problem, encode, fields, fingerprint, positive_int, text


@dataclass(frozen=True)
class LoadedOrder:
    order: dict
    materials: dict

    def find_option(self, option_id):
        for option in self.order['options']:
            if option['option_id'] == option_id:
                return option
        raise Problem('option_not_permitted', 422)


def _check_material(round_id, option, material):
    fields(material, 'round_id', 'author', 'revision_id', 'manuscript', 'passages')
    positive_int(material['revision_id'], 'invalid_revision')
    text(material['manuscript'], 'invalid_manuscript')
    validate_passages(material['passages'])
    if material['round_id'] != round_id:
        raise Problem('round_binding_mismatch', 422)
    if (material['author'], material['revision_id']) != (option['author'], option['revision_id']):
        raise Problem('material_binding_mismatch', 422)
    if fingerprint(material) != option['material_digest']:
        raise Problem('material_binding_mismatch', 422)


def _validate_bundle(round_id, order, materials):
    fields(order, 'round_id', 'order_id', 'kind', 'options')
    text(round_id, 'invalid_round_id')
    if order['round_id'] != round_id:
        raise Problem('round_binding_mismatch', 422)
    text(order['order_id'], 'invalid_order_id')
    kind = order['kind']
    if kind not in ('online', 'choice'):
        raise Problem('invalid_order_kind')
    options = order['options']
    if not isinstance(options, list) or len(options) != (1 if kind == 'online' else 2):
        raise Problem('invalid_option_count')
    identifiers = set()
    for option in options:
        fields(option, 'option_id', 'reviewer', 'author', 'revision_id', 'material_digest')
        option_id = text(option['option_id'], 'invalid_option_id')
        if option_id in identifiers:
            raise Problem('duplicate_option')
        identifiers.add(option_id)
        text(option['reviewer'], 'invalid_reviewer')
        text(option['author'], 'invalid_author')
        positive_int(option['revision_id'], 'invalid_revision')
    if not isinstance(materials, dict) or set(materials) != identifiers:
        raise Problem('material_binding_mismatch', 422)
    for option in options:
        _check_material(round_id, option, materials[option['option_id']])


def load(database, round_id, order, materials):
    _validate_bundle(round_id, order, materials)
    order_id = order['order_id']
    bundle = {'order': order, 'materials': materials}
    encoded = encode(bundle)
    with desk_transaction(database) as connection:
        previous = read_loaded_order(connection, round_id, order_id)
        if previous is None:
            connection.execute(
                'INSERT INTO loaded_orders (round_id, order_id, bundle_json) VALUES (?, ?, ?)',
                (round_id, order_id, encoded),
            )
        elif previous != LoadedOrder(**bundle):
            raise Problem('loaded_order_mismatch', 409)
    return {'state': 'loaded', 'round_id': round_id, 'order_id': order_id}


def read_loaded_order(connection, round_id, order_id):
    row = connection.execute(
        'SELECT bundle_json FROM loaded_orders WHERE round_id = ? AND order_id = ?',
        (round_id, order_id),
    ).fetchone()
    return LoadedOrder(**json.loads(row['bundle_json'])) if row is not None else None
