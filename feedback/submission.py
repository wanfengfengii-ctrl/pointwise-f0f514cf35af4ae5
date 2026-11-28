from dataclasses import asdict, dataclass

from dispatch.storage import dispatch_transaction
from feedback.citations import resolve_delivery_passage
from rounds.materials import read_round_material
from wire import Problem, positive_int, text


@dataclass(frozen=True)
class FeedbackNote:
    sequence: int
    receipt: str
    revision_id: int
    passage_id: str
    original_text: str
    comment: str

    def to_dict(self):
        return asdict(self)


def submit_feedback(database, desk, receipt, revision_id, passage_id, comment):
    text(receipt, 'invalid_receipt')
    positive_int(revision_id, 'invalid_revision')
    text(passage_id, 'invalid_passage_id')
    text(comment, 'empty_feedback')
    delivery = desk.receipt(receipt)
    if delivery is None:
        raise Problem('receipt_not_found', 404)
    passage = resolve_delivery_passage(delivery, revision_id, passage_id)
    with dispatch_transaction(database) as connection:
        material = read_round_material(connection, delivery['round_id'], delivery['author'])
        if material.revision.revision_id != revision_id or material.digest() != delivery['material_digest']:
            raise Problem('feedback_material_mismatch', 422)
        cursor = connection.execute(
            '''INSERT INTO feedback (round_id, receipt, revision_id, passage_id, original_text, comment)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (delivery['round_id'], receipt, revision_id, passage_id, passage['text'], comment),
        )
        note = FeedbackNote(cursor.lastrowid, receipt, revision_id, passage_id, passage['text'], comment)
    return note.to_dict()


def read_feedback_for_deliveries(connection, round_id, receipts):
    collected = {receipt: [] for receipt in receipts}
    if not collected:
        return collected
    rows = connection.execute(
        '''SELECT sequence, receipt, revision_id, passage_id, original_text, comment
           FROM feedback WHERE round_id = ? ORDER BY sequence''',
        (round_id,),
    )
    for row in rows:
        if row['receipt'] in collected:
            collected[row['receipt']].append(FeedbackNote(**dict(row)))
    return collected
