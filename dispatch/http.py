import argparse
from functools import partial
from http.client import HTTPException
from http.server import ThreadingHTTPServer

from dispatch.orders import issue
from dispatch.status import lookup
from dispatch.storage import initialize_dispatch_store
from feedback.completion import close_round
from feedback.submission import submit_feedback
from manuscripts.intake import put_manuscript
from rounds.opening import open_round
from wire import JSONHandler, PeerUnavailable, send_json


class DeskReadClient:
    def __init__(self, port):
        self.port = port

    def _read(self, path, **payload):
        try:
            status, result = send_json(self.port, path, payload, timeout=2)
        except (OSError, HTTPException, ValueError, RecursionError) as exc:
            raise PeerUnavailable() from exc
        if status != 200 or not isinstance(result, dict):
            raise PeerUnavailable()
        return result

    def outcome(self, round_id, order_id):
        return self._read('/order_outcome', round_id=round_id, order_id=order_id)

    def receipt(self, receipt):
        result = self._read('/receipt', receipt=receipt)
        if 'delivery' not in result:
            raise PeerUnavailable()
        delivery = result['delivery']
        if delivery is not None and (not isinstance(delivery, dict) or delivery.get('receipt') != receipt):
            raise PeerUnavailable()
        return delivery

    def deliveries(self, round_id):
        result = self._read('/round_deliveries', round_id=round_id)
        deliveries = result.get('deliveries')
        if result.get('round_id') != round_id or not isinstance(deliveries, list):
            raise PeerUnavailable()
        if any(not isinstance(row, dict) or row.get('round_id') != round_id for row in deliveries):
            raise PeerUnavailable()
        return deliveries


class DispatchHandler(JSONHandler):
    """JSON endpoints for intake, dispatch, feedback and completion."""


def serve_dispatch(database, desk_port, port=0):
    initialize_dispatch_store(database)
    desk = DeskReadClient(desk_port)
    server = ThreadingHTTPServer(('127.0.0.1', port), DispatchHandler)
    server.routes = {
        '/put_manuscript': partial(put_manuscript, database),
        '/open_round': partial(open_round, database),
        '/issue': partial(issue, database),
        '/lookup': partial(lookup, database, desk),
        '/submit_feedback': partial(submit_feedback, database, desk),
        '/close_round': partial(close_round, database, desk),
    }
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the workshop dispatch service on loopback')
    parser.add_argument('--db', required=True)
    parser.add_argument('--desk-port', type=int, required=True)
    parser.add_argument('--port', type=int, default=8040)
    args = parser.parse_args()
    with serve_dispatch(args.db, args.desk_port, args.port) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
