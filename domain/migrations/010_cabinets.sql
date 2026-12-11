CREATE TABLE cabinets_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    room TEXT NOT NULL CHECK(length(room) BETWEEN 1 AND 400),
    material TEXT NOT NULL CHECK(length(material) BETWEEN 1 AND 400),
    floor_rh INTEGER NOT NULL CHECK (floor_rh BETWEEN 0 AND 100),
    ceil_rh INTEGER NOT NULL CHECK (ceil_rh BETWEEN 0 AND 100),
    isolated INTEGER NOT NULL CHECK (isolated IN (0,1)),
    baseline INTEGER NOT NULL CHECK (baseline BETWEEN 0 AND 100),
    conservancy TEXT NOT NULL,
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES cabinets_revisions (ref, revision)
);
CREATE INDEX cabinets_unwithdrawn_reference ON cabinets_revisions (ref, revision DESC)
    WHERE withdrawn=0;
CREATE INDEX cabinets_by_timestamp ON cabinets_revisions (recorded_at, ref, revision);
CREATE VIEW cabinets_current AS
    SELECT r.* FROM cabinets_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM cabinets_revisions AS v WHERE v.ref=r.ref
    );
