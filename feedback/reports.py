from dataclasses import dataclass
import json

from wire import encode


@dataclass(frozen=True)
class CompletionReport:
    round_id: str
    deliveries: tuple[dict, ...]

    def to_dict(self):
        return {'round_id': self.round_id, 'deliveries': list(self.deliveries)}

    @classmethod
    def from_json(cls, body_json):
        value = json.loads(body_json)
        return cls(value['round_id'], tuple(value['deliveries']))


def assemble_report(round_id, deliveries, notes_by_receipt):
    rows = []
    for delivery in sorted(deliveries, key=lambda row: row['sequence']):
        notes = notes_by_receipt.get(delivery['receipt'], ())
        rows.append({**delivery, 'feedback': [note.to_dict() for note in notes]})
    return CompletionReport(round_id, tuple(rows))


def find_report(connection, close_id):
    row = connection.execute(
        '''SELECT r.body_json FROM close_ids c JOIN reports r ON r.round_id = c.round_id
           WHERE c.close_id = ?''',
        (close_id,),
    ).fetchone()
    return CompletionReport.from_json(row['body_json']) if row is not None else None


def read_frozen_round_report(connection, round_id):
    row = connection.execute('SELECT body_json FROM reports WHERE round_id = ?', (round_id,)).fetchone()
    return CompletionReport.from_json(row['body_json']) if row is not None else None


def store_report(connection, close_id, report):
    connection.execute(
        'INSERT INTO reports (round_id, body_json) VALUES (?, ?) ON CONFLICT (round_id) DO NOTHING',
        (report.round_id, encode(report.to_dict())),
    )
    connection.execute('INSERT INTO close_ids (close_id, round_id) VALUES (?, ?)', (close_id, report.round_id))
