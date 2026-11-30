import type * as apiClient from "../api/client";
import type { Edge } from "../api/types";
import {
  redoCommands,
  undoCommands,
  type EdgeDraft,
  type GraphHistoryEntry,
} from "./graphHistory.ts";

/** Narrow slice of the API client the history runner needs. */
export type GraphHistoryApi = Pick<
  typeof apiClient,
  "addEntity" | "deleteEntity" | "renameEntity" | "addEdge" | "deleteEdge"
>;

/** Server ids of restored rows, keyed by the id the history still names. */
type IdRemaps = {
  entities: Map<string, string>;
  edges: Map<string, string>;
};

/**
 * Log text for a failed history action.
 *
 * A partly applied restore leaves the server ahead of the app state, so the
 * message tells the analyst to refresh.
 */
export function historyFailureMessage(
  direction: "undo" | "redo",
  error: unknown,
): string {
  const message = error instanceof Error ? error.message : String(error);
  return `${direction === "undo" ? "Undo" : "Redo"} failed: ${message.replace(/\.$/, "")}. Refresh the graph.`;
}

/** Follow a remap chain to the id the server knows now. */
function resolveId(remap: Map<string, string>, id: string): string {
  let current = id;
  const seen = new Set<string>();
  while (remap.has(current) && !seen.has(current)) {
    seen.add(current);
    current = remap.get(current) as string;
  }
  return current;
}

/**
 * Runs history entries against the API.
 *
 * The runner owns id remapping and the edges that died with a deleted entity,
 * so the app state keeps only the history stacks.
 */
export class GraphHistoryRunner {
  private readonly api: GraphHistoryApi;
  private remaps: IdRemaps = { entities: new Map(), edges: new Map() };
  private deletedEntityEdges = new Map<string, string[]>();

  constructor(api: GraphHistoryApi) {
    this.api = api;
  }

  /**
   * Forget remaps and captured edges; the investigation changed.
   *
   * The maps are replaced, not cleared, so a running restore keeps the
   * mapping it started with.
   */
  reset(): void {
    this.remaps = { entities: new Map(), edges: new Map() };
    this.deletedEntityEdges = new Map();
  }

  /**
   * Capture the edges that die with a deleted entity.
   *
   * The drafts feed the history entry; the old ids let a restore remap them.
   */
  captureDeletedEntity(entityId: string, edges: Edge[]): EdgeDraft[] {
    const incident = edges.filter(
      (edge) => edge.source_id === entityId || edge.target_id === entityId,
    );
    this.deletedEntityEdges.set(
      entityId,
      incident.map((edge) => edge.id),
    );
    return incident.map((edge) => ({
      source_id: edge.source_id,
      target_id: edge.target_id,
      label: edge.label,
      properties: edge.properties,
    }));
  }

  /**
   * Run one history entry against the API and return its updated form.
   *
   * A failed call rejects; the caller keeps the history stacks untouched.
   * `isStale` reports that the graph changed under the run; the runner then
   * stops before the next write and returns the entry unrestored.
   */
  async apply(
    entry: GraphHistoryEntry,
    direction: "undo" | "redo",
    investigationId: string,
    isStale?: () => boolean,
  ): Promise<GraphHistoryEntry> {
    // Snapshot the mappings; a reset during this run swaps the runner maps
    // and must not strip the ids this restore already resolved.
    const remaps = this.remaps;
    const deletedEntityEdges = this.deletedEntityEdges;
    const commands = direction === "undo" ? undoCommands(entry) : redoCommands(entry);
    let updated = entry;
    for (const command of commands) {
      if (isStale?.() === true) {
        return updated;
      }
      switch (command.kind) {
        case "deleteEntity":
          await this.api.deleteEntity(resolveId(remaps.entities, command.entityId));
          if (direction === "redo" && updated.kind === "entityDeleted") {
            updated = { ...updated, restoredEntityId: undefined };
          }
          break;
        case "deleteEdge":
          await this.api.deleteEdge(resolveId(remaps.edges, command.edgeId));
          if (direction === "redo" && updated.kind === "edgeDeleted") {
            updated = { ...updated, restoredEdgeId: undefined };
          }
          break;
        case "renameEntity":
          await this.api.renameEntity(
            resolveId(remaps.entities, command.entityId),
            command.value,
          );
          break;
        case "createEntity": {
          const entity = await this.api.addEntity(investigationId, {
            type: command.entity.type,
            value: command.entity.value,
            properties: command.entity.properties,
          });
          if (updated.kind === "entityCreated") {
            remaps.entities.set(
              resolveId(remaps.entities, updated.entityId),
              entity.id,
            );
            updated = { ...updated, entityId: entity.id };
          }
          break;
        }
        case "createEdge": {
          const edge = await this.api.addEdge(investigationId, {
            source_id: resolveId(remaps.entities, command.edge.source_id),
            target_id: resolveId(remaps.entities, command.edge.target_id),
            label: command.edge.label,
            properties: command.edge.properties,
          });
          if (updated.kind === "edgeCreated") {
            remaps.edges.set(resolveId(remaps.edges, updated.edgeId), edge.id);
            updated = { ...updated, edgeId: edge.id };
          }
          break;
        }
        case "restoreEntity": {
          const entity = await this.api.addEntity(investigationId, {
            type: command.entity.type,
            value: command.entity.value,
            properties: command.entity.properties,
          });
          if (updated.kind !== "entityDeleted") {
            break;
          }
          remaps.entities.set(
            resolveId(remaps.entities, updated.entityId),
            entity.id,
          );
          const oldEdgeIds = deletedEntityEdges.get(updated.entityId) ?? [];
          for (const [index, edge] of command.edges.entries()) {
            if (isStale?.() === true) {
              return updated;
            }
            const restored = await this.api.addEdge(investigationId, {
              source_id: resolveId(remaps.entities, edge.source_id),
              target_id: resolveId(remaps.entities, edge.target_id),
              label: edge.label,
              properties: edge.properties,
            });
            const oldEdgeId = oldEdgeIds[index];
            if (oldEdgeId !== undefined) {
              remaps.edges.set(resolveId(remaps.edges, oldEdgeId), restored.id);
            }
          }
          updated = { ...updated, restoredEntityId: entity.id };
          break;
        }
        case "restoreEdge": {
          const edge = await this.api.addEdge(investigationId, {
            source_id: resolveId(remaps.entities, command.edge.source_id),
            target_id: resolveId(remaps.entities, command.edge.target_id),
            label: command.edge.label,
            properties: command.edge.properties,
          });
          if (updated.kind === "edgeDeleted") {
            remaps.edges.set(resolveId(remaps.edges, updated.edgeId), edge.id);
            updated = { ...updated, restoredEdgeId: edge.id };
          }
          break;
        }
      }
    }
    return updated;
  }
}
