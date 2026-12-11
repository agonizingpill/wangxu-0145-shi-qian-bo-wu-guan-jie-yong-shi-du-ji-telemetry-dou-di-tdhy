CREATE TABLE schemas_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    request_version INTEGER NOT NULL CHECK (request_version BETWEEN 1 AND 3),
    expiry_minutes INTEGER NOT NULL CHECK (expiry_minutes BETWEEN 1 AND 1440),
    quorum INTEGER NOT NULL CHECK (quorum BETWEEN 1 AND 50),
    source_protocol INTEGER NOT NULL CHECK (source_protocol BETWEEN 1 AND 3),
    value_origin TEXT NOT NULL,
    loans_ref TEXT NOT NULL,
    loans_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES schemas_revisions (ref, revision),
    FOREIGN KEY (loans_ref,loans_revision) REFERENCES loans_revisions (ref, revision)
);
CREATE INDEX schemas_unwithdrawn_reference ON schemas_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX schemas_by_timestamp ON schemas_revisions (recorded_at, ref, revision);
CREATE VIEW schemas_current AS
    SELECT r.* FROM schemas_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM schemas_revisions AS v WHERE v.ref=r.ref
    );
