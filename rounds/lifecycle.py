from rounds.opening import read_round
from wire import Problem


def require_open_round(connection, round_id):
    workshop = read_round(connection, round_id)
    if workshop.state != 'open':
        raise Problem('round_closed', 409)
    return workshop


def close_issuance(connection, round_id):
    require_open_round(connection, round_id)
    connection.execute("UPDATE rounds SET state = 'closed' WHERE round_id = ?", (round_id,))
