CREATE TABLE loans_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    caretaker TEXT NOT NULL CHECK(length(caretaker) BETWEEN 1 AND 400),
    start TEXT NOT NULL CHECK(length(start) BETWEEN 1 AND 400),
    stop TEXT NOT NULL CHECK(length(stop) BETWEEN 1 AND 400),
    active INTEGER NOT NULL CHECK (active IN (0,1)),
    first_at INTEGER NOT NULL CHECK (first_at BETWEEN 0 AND 4102444800),
    last_at INTEGER NOT NULL CHECK (last_at BETWEEN 1 AND 4102444800),
    loan_state TEXT NOT NULL,
    cabinets_ref TEXT NOT NULL,
    cabinets_revision INTEGER NOT NULL,
    loggers_ref TEXT NOT NULL,
    loggers_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES loans_revisions (ref, revision),
    FOREIGN KEY (cabinets_ref,cabinets_revision) REFERENCES cabinets_revisions (ref, revision),
    FOREIGN KEY (loggers_ref,loggers_revision) REFERENCES loggers_revisions (ref, revision)
);
CREATE INDEX loans_unwithdrawn_reference ON loans_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX loans_by_timestamp ON loans_revisions (recorded_at, ref, revision);
CREATE VIEW loans_current AS
    SELECT r.* FROM loans_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM loans_revisions AS v WHERE v.ref=r.ref
    );
