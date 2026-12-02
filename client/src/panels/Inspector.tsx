import { memo } from "react";
import type { Edge, Entity, Observation, TransformRun } from "../api/types";

export type InspectorProps = {
  entity: Entity | undefined;
  observations: Observation[];
  runs: TransformRun[];
  edges: Edge[];
  onEdit(entityId: string): void;
  onDelete(entityId: string): void;
};

type ObservationGroup = {
  run: TransformRun | undefined;
  runId: string;
  properties: [string, unknown][];
};

function groupObservations(observations: Observation[], runs: TransformRun[]): ObservationGroup[] {
  const byRun = new Map<string, Observation[]>();
  for (const observation of observations) {
    const bucket = byRun.get(observation.run_id) ?? [];
    bucket.push(observation);
    byRun.set(observation.run_id, bucket);
  }
  return [...byRun.entries()].map(([runId, items]) => ({
    run: runs.find((run) => run.id === runId),
    runId,
    properties: items.flatMap((item) => Object.entries(item.properties)),
  }));
}

/** Canonical properties, analyst data, and observed property sets of one entity. */
export const Inspector = memo(function Inspector({
  entity,
  observations,
  runs,
  edges,
  onEdit,
  onDelete,
}: InspectorProps): React.ReactElement {
  if (entity === undefined) {
    return (
      <section className="panel" aria-label="Inspector">
        <header className="panel__header">
          <h2 className="panel__title">Inspector</h2>
        </header>
        <p className="panel__empty">Select a node to inspect properties and source evidence.</p>
      </section>
    );
  }

  const entityObservations = observations.filter((item) => item.entity_id === entity.id);
  const groups = groupObservations(entityObservations, runs);
  const relatedEdges = edges.filter((edge) => edge.source_id === entity.id || edge.target_id === entity.id);
  const analystProperties = Object.entries(entity.properties);

  return (
    <section className="panel" aria-label="Inspector">
      <header className="panel__header">
        <h2 className="panel__title">Inspector</h2>
      </header>
      <div className="panel__body">
        <dl className="inspector__identity">
          <dt>Type</dt>
          <dd>{entity.type}</dd>
          <dt>Value</dt>
          <dd className="inspector__value">{entity.value}</dd>
          <dt>Added</dt>
          <dd>{entity.created_at}</dd>
        </dl>

        <h3 className="inspector__section">Analyst properties</h3>
        {analystProperties.length === 0 ? (
          <p className="panel__empty">No analyst properties.</p>
        ) : (
          <dl className="inspector__properties">
            {analystProperties.map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>{typeof value === "string" ? value : JSON.stringify(value)}</dd>
              </div>
            ))}
          </dl>
        )}

        <h3 className="inspector__section">Observed properties</h3>
        {groups.length === 0 ? (
          <p className="panel__empty">No transform observations yet.</p>
        ) : (
          groups.map((group) => (
            <article
              className="inspector__observation"
              key={group.runId}
              data-status={group.run?.status ?? "unknown"}
            >
              <header>
                <span className="inspector__source">{group.run?.plugin_id ?? "unknown plugin"}</span>
                <span className="inspector__transform">{group.run?.transform_id ?? group.runId.slice(0, 8)}</span>
                <span className="inspector__status" data-status={group.run?.status ?? "unknown"}>
                  {group.run?.status ?? "unknown"}
                </span>
              </header>
              <dl className="inspector__properties">
                {group.properties.map(([key, value], index) => (
                  <div key={`${key}-${index}`}>
                    <dt>{key}</dt>
                    <dd>{typeof value === "string" ? value : JSON.stringify(value)}</dd>
                  </div>
                ))}
              </dl>
              <p className="inspector__time">
                {group.run?.started_at ?? group.run?.created_at ?? "unknown time"}
              </p>
            </article>
          ))
        )}

        <h3 className="inspector__section">Links</h3>
        {relatedEdges.length === 0 ? (
          <p className="panel__empty">No links.</p>
        ) : (
          <ul className="inspector__links">
            {relatedEdges.map((edge) => (
              <li key={edge.id}>
                {edge.source_id === entity.id ? "→" : "←"} {edge.label}
                {edge.transform === null ? " (manual)" : ` (${edge.transform})`}
              </li>
            ))}
          </ul>
        )}

        <button type="button" className="button" onClick={() => onEdit(entity.id)}>
          Edit entity
        </button>
        <button type="button" className="button button--danger" onClick={() => onDelete(entity.id)}>
          Delete entity
        </button>
      </div>
    </section>
  );
});
