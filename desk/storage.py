from contextlib import contextmanager
import sqlite3


SCHEMA = '''
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS loaded_orders (
    round_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    bundle_json TEXT NOT NULL,
    PRIMARY KEY (round_id, order_id)
);
CREATE TABLE IF NOT EXISTS deliveries (
    sequence INTEGER PRIMARY KEY,
    round_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    option_id TEXT NOT NULL,
    receipt TEXT NOT NULL UNIQUE,
    body_json TEXT NOT NULL,
    UNIQUE (round_id, order_id),
    FOREIGN KEY (round_id, order_id) REFERENCES loaded_orders(round_id, order_id)
);
CREATE INDEX IF NOT EXISTS deliveries_by_round ON deliveries(round_id, sequence);
COMMIT;
'''


@contextmanager
def open_desk_store(database):
    connection = sqlite3.connect(database, isolation_level=None, timeout=10)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        yield connection
    finally:
        connection.close()


def initialize_desk_store(database):
    with open_desk_store(database) as connection:
        connection.executescript(SCHEMA)


@contextmanager
def desk_transaction(database):
    with open_desk_store(database) as connection:
        connection.execute('BEGIN IMMEDIATE')
        with connection:
            yield connection


@contextmanager
def desk_read_snapshot(database):
    with open_desk_store(database) as connection:
        connection.execute('BEGIN')
        with connection:
            yield connection


def next_delivery_sequence(connection):
    # Called inside the same immediate transaction that appends the delivery.
    return connection.execute('SELECT COALESCE(MAX(sequence), 0) + 1 FROM deliveries').fetchone()[0]
