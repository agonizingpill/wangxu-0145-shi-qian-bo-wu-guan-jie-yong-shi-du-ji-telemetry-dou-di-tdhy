CREATE TABLE rosters_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewer TEXT NOT NULL CHECK(length(reviewer) BETWEEN 1 AND 400),
    alternate_rh INTEGER NOT NULL CHECK (alternate_rh BETWEEN 0 AND 100),
    max_disagreement_bp INTEGER NOT NULL CHECK (max_disagreement_bp BETWEEN 0 AND 10000),
    conservative_rh INTEGER NOT NULL CHECK (conservative_rh BETWEEN 0 AND 100),
    route TEXT NOT NULL,
    schemas_ref TEXT NOT NULL,
    schemas_revision INTEGER NOT NULL,
    cabinets_ref TEXT NOT NULL,
    cabinets_revision INTEGER NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES rosters_revisions (ref, revision),
    FOREIGN KEY (schemas_ref,schemas_revision) REFERENCES schemas_revisions (ref, revision),
    FOREIGN KEY (cabinets_ref,cabinets_revision) REFERENCES cabinets_revisions (ref, revision)
);
CREATE INDEX rosters_unwithdrawn_reference ON rosters_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX rosters_by_timestamp ON rosters_revisions (recorded_at, ref, revision);
CREATE VIEW rosters_current AS
    SELECT r.* FROM rosters_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM rosters_revisions AS v WHERE v.ref=r.ref
    );


CREATE TABLE humidity_samples (
    sample TEXT PRIMARY KEY,
    loan TEXT NOT NULL,
    loan_revision INTEGER NOT NULL,
    observed_at INTEGER NOT NULL,
    basis_points INTEGER NOT NULL CHECK(basis_points BETWEEN 0 AND 10000),
    FOREIGN KEY(loan,loan_revision) REFERENCES loans_revisions(ref,revision)
);
CREATE INDEX humidity_by_current_loan ON humidity_samples(loan,loan_revision,observed_at DESC);
