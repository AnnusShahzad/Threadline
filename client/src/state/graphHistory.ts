import type { Edge, Entity } from "../api/types";

/** Entity fields needed to recreate one entity after the graph changed. */
export type EntityDraft = Pick<Entity, "type" | "value" | "properties">;

/** Edge fields needed to recreate one edge after the graph changed. */
export type EdgeDraft = Pick<Edge, "source_id" | "target_id" | "label" | "properties">;

export type GraphHistoryEntry =
  | { kind: "entityCreated"; entityId: string; entity: EntityDraft }
  | { kind: "entityRenamed"; entityId: string; before: string; after: string }
  | {
      kind: "entityDeleted";
      entityId: string;
      entity: EntityDraft;
      edges: EdgeDraft[];
      restoredEntityId?: string;
    }
  | { kind: "edgeCreated"; edgeId: string; edge: EdgeDraft }
  | { kind: "edgeDeleted"; edgeId: string; edge: EdgeDraft; restoredEdgeId?: string };

export type GraphHistoryCommand =
  | { kind: "deleteEntity"; entityId: string }
  | { kind: "restoreEntity"; entity: EntityDraft; edges: EdgeDraft[] }
  | { kind: "createEntity"; entity: EntityDraft }
  | { kind: "renameEntity"; entityId: string; value: string }
  | { kind: "deleteEdge"; edgeId: string }
  | { kind: "restoreEdge"; edge: EdgeDraft }
  | { kind: "createEdge"; edge: EdgeDraft };

export type GraphHistoryState = {
  undo: GraphHistoryEntry[];
  redo: GraphHistoryEntry[];
};

function frozenStack(): GraphHistoryEntry[] {
  return Object.freeze([] as GraphHistoryEntry[]) as GraphHistoryEntry[];
}

/** Shared empty history; frozen stacks stop callers from mutating it. */
export const EMPTY_GRAPH_HISTORY: GraphHistoryState = Object.freeze({
  undo: frozenStack(),
  redo: frozenStack(),
});

/** Record one completed mutation; a new edit drops the redo branch. */
export function pushHistoryEntry(
  state: GraphHistoryState,
  entry: GraphHistoryEntry,
): GraphHistoryState {
  return { undo: [...state.undo, entry], redo: [] };
}

/** Undo consumed one undo entry; keep it on the redo branch. */
export function moveUndoToRedo(
  state: GraphHistoryState,
  entry: GraphHistoryEntry,
): GraphHistoryState {
  return { undo: state.undo.slice(0, -1), redo: [...state.redo, entry] };
}

/** Redo consumed one redo entry; keep it on the undo branch. */
export function moveRedoToUndo(
  state: GraphHistoryState,
  entry: GraphHistoryEntry,
): GraphHistoryState {
  return { undo: [...state.undo, entry], redo: state.redo.slice(0, -1) };
}

export function resetHistory(): GraphHistoryState {
  return { undo: [], redo: [] };
}

export function canUndo(state: GraphHistoryState): boolean {
  return state.undo.length > 0;
}

export function canRedo(state: GraphHistoryState): boolean {
  return state.redo.length > 0;
}

/** Commands that reverse one entry. */
export function undoCommands(entry: GraphHistoryEntry): GraphHistoryCommand[] {
  switch (entry.kind) {
    case "entityCreated":
      return [{ kind: "deleteEntity", entityId: entry.entityId }];
    case "entityRenamed":
      return [{ kind: "renameEntity", entityId: entry.entityId, value: entry.before }];
    case "entityDeleted":
      return [{ kind: "restoreEntity", entity: entry.entity, edges: entry.edges }];
    case "edgeCreated":
      return [{ kind: "deleteEdge", edgeId: entry.edgeId }];
    case "edgeDeleted":
      return [{ kind: "restoreEdge", edge: entry.edge }];
  }
}

/** Commands that replay one entry; restored IDs win over original IDs. */
export function redoCommands(entry: GraphHistoryEntry): GraphHistoryCommand[] {
  switch (entry.kind) {
    case "entityCreated":
      return [{ kind: "createEntity", entity: entry.entity }];
    case "entityRenamed":
      return [{ kind: "renameEntity", entityId: entry.entityId, value: entry.after }];
    case "entityDeleted":
      return [{ kind: "deleteEntity", entityId: entry.restoredEntityId ?? entry.entityId }];
    case "edgeCreated":
      return [{ kind: "createEdge", edge: entry.edge }];
    case "edgeDeleted":
      return [{ kind: "deleteEdge", edgeId: entry.restoredEdgeId ?? entry.edgeId }];
  }
}
