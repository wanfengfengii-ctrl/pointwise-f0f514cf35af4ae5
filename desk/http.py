import argparse
from functools import partial
from http.server import ThreadingHTTPServer

from desk.delivery import deliver
from desk.loading import load
from desk.outcomes import read_order_outcome, read_round_deliveries
from desk.receipts import read_receipt
from desk.storage import initialize_desk_store
from wire import JSONHandler


class DeskHandler(JSONHandler):
    """Loopback endpoints for offline load, delivery and committed reads."""


def serve_desk(database, port=0):
    initialize_desk_store(database)
    server = ThreadingHTTPServer(('127.0.0.1', port), DeskHandler)
    server.routes = {
        '/load': partial(load, database),
        '/deliver': partial(deliver, database),
        '/order_outcome': partial(read_order_outcome, database),
        '/receipt': partial(read_receipt, database),
        '/round_deliveries': partial(read_round_deliveries, database),
    }
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the workshop delivery desk on loopback')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8041)
    args = parser.parse_args()
    with serve_desk(args.db, args.port) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
