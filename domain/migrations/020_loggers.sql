CREATE TABLE loggers_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    serial TEXT NOT NULL CHECK(length(serial) BETWEEN 1 AND 400),
    protocol INTEGER NOT NULL CHECK (protocol BETWEEN 1 AND 3),
    scale_bp INTEGER NOT NULL CHECK (scale_bp BETWEEN 1 AND 30000),
    offset_bp INTEGER NOT NULL CHECK (offset_bp BETWEEN -2500 AND 2500),
    format TEXT NOT NULL,
    calibration TEXT NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES loggers_revisions (ref, revision)
);
CREATE INDEX loggers_unwithdrawn_reference ON loggers_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX loggers_by_timestamp ON loggers_revisions (recorded_at, ref, revision);
CREATE VIEW loggers_current AS
    SELECT r.* FROM loggers_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM loggers_revisions AS v WHERE v.ref=r.ref
    );
