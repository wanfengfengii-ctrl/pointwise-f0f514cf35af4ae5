from dataclasses import dataclass
import json

from desk.storage import open_desk_store
from wire import text


@dataclass(frozen=True)
class Receipt:
    sequence: int
    token: str


def create_receipt(sequence):
    return Receipt(sequence, f'D-{sequence}')


def read_receipt(database, receipt):
    text(receipt, 'invalid_receipt')
    with open_desk_store(database) as connection:
        row = connection.execute('SELECT body_json FROM deliveries WHERE receipt = ?', (receipt,)).fetchone()
    return {'delivery': json.loads(row['body_json']) if row is not None else None}
