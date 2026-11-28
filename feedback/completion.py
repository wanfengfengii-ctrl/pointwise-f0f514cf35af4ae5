from dispatch.storage import dispatch_transaction
from feedback.reports import assemble_report, find_report, read_frozen_round_report, store_report
from feedback.submission import read_feedback_for_deliveries
from rounds.lifecycle import close_issuance
from wire import Problem, text


def close_round(database, desk, round_id, close_id):
    text(round_id, 'invalid_round_id')
    text(close_id, 'invalid_close_id')
    with dispatch_transaction(database) as connection:
        original = find_report(connection, close_id)
        if original is not None:
            if original.round_id != round_id:
                raise Problem('close_id_mismatch', 409)
            return original.to_dict()
        report = read_frozen_round_report(connection, round_id)
        if report is None:
            close_issuance(connection, round_id)
            deliveries = desk.deliveries(round_id)
            notes = read_feedback_for_deliveries(connection, round_id, (row['receipt'] for row in deliveries))
            report = assemble_report(round_id, deliveries, notes)
        store_report(connection, close_id, report)
    return report.to_dict()
