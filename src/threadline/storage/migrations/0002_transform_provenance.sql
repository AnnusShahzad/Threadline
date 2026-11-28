-- Preserve the canonical graph while recording transform runs and source observations.

ALTER TABLE edges ADD COLUMN properties TEXT NOT NULL DEFAULT '{}';

CREATE TABLE transform_runs (
    id TEXT PRIMARY KEY,
    investigation_id TEXT NOT NULL REFERENCES investigations (id) ON DELETE CASCADE,
    plugin_id TEXT NOT NULL,
    plugin_version TEXT NOT NULL,
    transform_id TEXT NOT NULL,
    input_entity_id TEXT NOT NULL REFERENCES entities (id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    error_code TEXT,
    error_message TEXT,
    log TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT
);

CREATE TABLE transform_observations (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES transform_runs (id) ON DELETE CASCADE,
    entity_id TEXT REFERENCES entities (id) ON DELETE CASCADE,
    edge_id TEXT REFERENCES edges (id) ON DELETE CASCADE,
    properties_json TEXT NOT NULL DEFAULT '{}',
    CHECK (
        (entity_id IS NOT NULL AND edge_id IS NULL) OR
        (entity_id IS NULL AND edge_id IS NOT NULL)
    ),
    UNIQUE (run_id, entity_id),
    UNIQUE (run_id, edge_id)
);

CREATE INDEX transform_runs_by_investigation
    ON transform_runs (investigation_id, created_at);

CREATE INDEX transform_observations_by_entity
    ON transform_observations (entity_id);

CREATE INDEX transform_observations_by_edge
    ON transform_observations (edge_id);
