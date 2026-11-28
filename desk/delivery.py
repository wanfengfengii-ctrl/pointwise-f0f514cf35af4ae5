from dataclasses import asdict, dataclass
import json

from desk.loading import read_loaded_order
from desk.receipts import create_receipt
from desk.storage import desk_transaction, next_delivery_sequence
from manuscripts.passages import Passage
from wire import Problem, encode, text


@dataclass(frozen=True)
class DeliveryRecord:
    round_id: str
    order_id: str
    option_id: str
    reviewer: str
    author: str
    revision_id: int
    material_digest: str
    manuscript: str
    passages: tuple[Passage, ...]
    sequence: int
    receipt: str

    def to_dict(self):
        result = asdict(self)
        result['passages'] = list(result['passages'])
        return result

    @classmethod
    def from_json(cls, body_json):
        value = json.loads(body_json)
        value['passages'] = tuple(Passage(**item) for item in value['passages'])
        return cls(**value)


def read_delivery_for_order(connection, round_id, order_id):
    row = connection.execute(
        'SELECT body_json FROM deliveries WHERE round_id = ? AND order_id = ?', (round_id, order_id)
    ).fetchone()
    return DeliveryRecord.from_json(row['body_json']) if row is not None else None


def deliver(database, round_id, order_id, option_id):
    text(round_id, 'invalid_round_id')
    text(order_id, 'invalid_order_id')
    text(option_id, 'invalid_option_id')
    with desk_transaction(database) as connection:
        loaded = read_loaded_order(connection, round_id, order_id)
        if loaded is None:
            raise Problem('order_not_loaded', 404)
        option = loaded.find_option(option_id)
        previous = read_delivery_for_order(connection, round_id, order_id)
        if previous is not None:
            if previous.option_id != option_id:
                raise Problem('choice_already_delivered', 409)
            return previous.to_dict()

        material = loaded.materials[option_id]
        receipt = create_receipt(next_delivery_sequence(connection))
        record = DeliveryRecord(
            round_id=round_id,
            order_id=order_id,
            **option,
            manuscript=material['manuscript'],
            passages=tuple(Passage(**item) for item in material['passages']),
            sequence=receipt.sequence,
            receipt=receipt.token,
        )
        result = record.to_dict()
        connection.execute(
            'INSERT INTO deliveries (sequence, round_id, order_id, option_id, receipt, body_json) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (record.sequence, round_id, order_id, option_id, record.receipt, encode(result)),
        )
    return result
