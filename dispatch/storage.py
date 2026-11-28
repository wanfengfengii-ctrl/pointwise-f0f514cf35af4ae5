from contextlib import contextmanager
import sqlite3


SCHEMA = '''
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS manuscripts (
    manuscript TEXT PRIMARY KEY NOT NULL,
    author TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS revisions (
    revision_id INTEGER PRIMARY KEY AUTOINCREMENT,
    manuscript TEXT NOT NULL REFERENCES manuscripts(manuscript)
);
CREATE TABLE IF NOT EXISTS passages (
    revision_id INTEGER NOT NULL REFERENCES revisions(revision_id),
    position INTEGER NOT NULL,
    passage_id TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (revision_id, position),
    UNIQUE (revision_id, passage_id)
);
CREATE TABLE IF NOT EXISTS rounds (
    round_id TEXT PRIMARY KEY NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('open', 'closed'))
);
CREATE TABLE IF NOT EXISTS round_members (
    round_id TEXT NOT NULL REFERENCES rounds(round_id),
    member TEXT NOT NULL,
    position INTEGER NOT NULL,
    PRIMARY KEY (round_id, member),
    UNIQUE (round_id, position)
);
CREATE TABLE IF NOT EXISTS round_materials (
    round_id TEXT NOT NULL,
    author TEXT NOT NULL,
    revision_id INTEGER NOT NULL REFERENCES revisions(revision_id),
    position INTEGER NOT NULL,
    PRIMARY KEY (round_id, author),
    UNIQUE (round_id, position),
    FOREIGN KEY (round_id, author) REFERENCES round_members(round_id, member)
);
CREATE TABLE IF NOT EXISTS requests (
    round_id TEXT NOT NULL REFERENCES rounds(round_id),
    request_id TEXT NOT NULL,
    input_json TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('approved', 'pending', 'conflict')),
    result_json TEXT NOT NULL,
    PRIMARY KEY (round_id, request_id)
);
CREATE TABLE IF NOT EXISTS commitments (
    round_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('online', 'choice')),
    options_json TEXT NOT NULL,
    outcome_json TEXT,
    PRIMARY KEY (round_id, order_id),
    FOREIGN KEY (round_id, order_id) REFERENCES requests(round_id, request_id)
);
CREATE TABLE IF NOT EXISTS feedback (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    round_id TEXT NOT NULL REFERENCES rounds(round_id),
    receipt TEXT NOT NULL,
    revision_id INTEGER NOT NULL,
    passage_id TEXT NOT NULL,
    original_text TEXT NOT NULL,
    comment TEXT NOT NULL,
    FOREIGN KEY (revision_id, passage_id) REFERENCES passages(revision_id, passage_id)
);
CREATE INDEX IF NOT EXISTS feedback_by_round ON feedback(round_id, sequence);
CREATE TABLE IF NOT EXISTS reports (
    round_id TEXT PRIMARY KEY NOT NULL REFERENCES rounds(round_id),
    body_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS close_ids (
    close_id TEXT PRIMARY KEY NOT NULL,
    round_id TEXT NOT NULL REFERENCES reports(round_id)
);
CREATE TABLE IF NOT EXISTS sample_installations (
    sample_id TEXT PRIMARY KEY NOT NULL
);
CREATE TABLE IF NOT EXISTS followups (
    followup_id INTEGER PRIMARY KEY AUTOINCREMENT,
    manuscript TEXT NOT NULL REFERENCES manuscripts(manuscript),
    base_revision_id INTEGER NOT NULL REFERENCES revisions(revision_id),
    branch_no INTEGER NOT NULL,
    edit_json TEXT NOT NULL,
    UNIQUE (base_revision_id, branch_no)
);
CREATE TABLE IF NOT EXISTS followup_passages (
    followup_id INTEGER NOT NULL REFERENCES followups(followup_id),
    position INTEGER NOT NULL,
    passage_id TEXT NOT NULL,
    body TEXT NOT NULL,
    origins_json TEXT NOT NULL,
    PRIMARY KEY (followup_id, position)
);
CREATE TABLE IF NOT EXISTS merge_plans (
    merge_id INTEGER PRIMARY KEY AUTOINCREMENT,
    manuscript TEXT NOT NULL REFERENCES manuscripts(manuscript),
    base_revision_id INTEGER NOT NULL REFERENCES revisions(revision_id),
    left_followup_id INTEGER NOT NULL REFERENCES followups(followup_id),
    right_followup_id INTEGER NOT NULL REFERENCES followups(followup_id),
    plan_json TEXT NOT NULL,
    decision_json TEXT,
    UNIQUE (left_followup_id, right_followup_id)
);
CREATE TABLE IF NOT EXISTS merge_passages (
    merge_id INTEGER NOT NULL REFERENCES merge_plans(merge_id),
    position INTEGER NOT NULL,
    passage_id TEXT NOT NULL,
    body TEXT NOT NULL,
    origins_json TEXT NOT NULL,
    PRIMARY KEY (merge_id, position)
);
CREATE TABLE IF NOT EXISTS publications (
    publication_id INTEGER PRIMARY KEY AUTOINCREMENT,
    manuscript TEXT NOT NULL,
    merge_id INTEGER REFERENCES merge_plans(merge_id),
    revision_id INTEGER NOT NULL REFERENCES revisions(revision_id),
    base_revision_id INTEGER NOT NULL REFERENCES revisions(revision_id),
    UNIQUE (merge_id)
);
CREATE TABLE IF NOT EXISTS annotations (
    annotation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    revision_id INTEGER NOT NULL REFERENCES revisions(revision_id),
    passage_id TEXT NOT NULL,
    start_index INTEGER NOT NULL,
    end_index INTEGER NOT NULL,
    original_text TEXT NOT NULL,
    comment TEXT NOT NULL,
    receipt TEXT,
    created_sequence INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS annotations_by_revision ON annotations(revision_id, passage_id);
COMMIT;
'''


@contextmanager
def open_dispatch_store(database):
    connection = sqlite3.connect(database, isolation_level=None, timeout=10)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        yield connection
    finally:
        connection.close()


def initialize_dispatch_store(database):
    with open_dispatch_store(database) as connection:
        connection.executescript(SCHEMA)


@contextmanager
def dispatch_transaction(database):
    with open_dispatch_store(database) as connection:
        connection.execute('BEGIN IMMEDIATE')
        with connection:
            yield connection
