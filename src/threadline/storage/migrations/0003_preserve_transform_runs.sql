-- Rebuild transform_runs so a deleted seed entity keeps its run and observations.
--
-- The 0002 schema made input_entity_id mandatory and cascaded its deletion, which
-- destroyed the run history of an investigation. SQLite cannot alter a column
-- constraint in place, so the table is rebuilt: rows are copied into the new
-- definition, the old table is dropped, and the new table takes its name.
--
-- Foreign keys stay off for the rebuild so dropping the old table cannot cascade
-- transform_observations away. The child table already references the name
-- transform_runs, and nothing references transform_runs_new, so the rename leaves
-- those references untouched.

PRAGMA foreign_keys = OFF;

CREATE TABLE transform_runs_rebuilt (
    id TEXT PRIMARY KEY,
    investigation_id TEXT NOT NULL REFERENCES investigations (id) ON DELETE CASCADE,
    plugin_id TEXT NOT NULL,
    plugin_version TEXT NOT NULL,
    transform_id TEXT NOT NULL,
    input_entity_id TEXT REFERENCES entities (id) ON DELETE SET NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    error_code TEXT,
    error_message TEXT,
    log TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT
);

INSERT INTO transform_runs_rebuilt (
    id, investigation_id, plugin_id, plugin_version, transform_id,
    input_entity_id, status, error_code, error_message, log,
    created_at, started_at, completed_at
)
SELECT
    id, investigation_id, plugin_id, plugin_version, transform_id,
    input_entity_id, status, error_code, error_message, log,
    created_at, started_at, completed_at
FROM transform_runs;

DROP TABLE transform_runs;

ALTER TABLE transform_runs_rebuilt RENAME TO transform_runs;

CREATE INDEX IF NOT EXISTS transform_runs_by_investigation
    ON transform_runs (investigation_id, created_at);

PRAGMA foreign_keys = ON;
