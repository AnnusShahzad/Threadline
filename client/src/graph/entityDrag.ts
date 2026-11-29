/** Drag payload that moves an entity type from the palette onto the graph. */

export const ENTITY_DRAG_MIME = "application/x-threadline-entity-type";

export type DraggedEntityPayload = {
  kind: "threadline-entity-type";
  typeId: string;
};

/** The part of `DataTransfer` the graph needs to read one payload. */
export type EntityDragSource = {
  types: readonly string[];
  getData(mime: string): string;
};

/** Encode one entity type for the drag data store. */
export function serializeEntityPayload(typeId: string): string {
  const payload: DraggedEntityPayload = { kind: "threadline-entity-type", typeId };
  return JSON.stringify(payload);
}

/** Decode one payload; malformed JSON or a wrong shape returns null. */
export function parseEntityPayload(text: string): DraggedEntityPayload | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return null;
  }
  if (typeof parsed !== "object" || parsed === null) {
    return null;
  }
  const candidate = parsed as { kind?: unknown; typeId?: unknown };
  if (candidate.kind !== "threadline-entity-type" || typeof candidate.typeId !== "string") {
    return null;
  }
  const typeId = candidate.typeId.trim();
  if (typeId === "") {
    return null;
  }
  return { kind: "threadline-entity-type", typeId };
}

/** True when the payload names an entity type the registry knows. */
export function isKnownEntityType(
  payload: DraggedEntityPayload,
  knownTypeIds: Iterable<string>,
): boolean {
  for (const typeId of knownTypeIds) {
    if (typeId === payload.typeId) {
      return true;
    }
  }
  return false;
}

/** Read one drag; a wrong MIME type, malformed payload, or unknown type is rejected. */
export function readEntityDrag(
  source: EntityDragSource,
  knownTypeIds: Iterable<string>,
): DraggedEntityPayload | null {
  if (!source.types.includes(ENTITY_DRAG_MIME)) {
    return null;
  }
  const payload = parseEntityPayload(source.getData(ENTITY_DRAG_MIME));
  if (payload === null) {
    return null;
  }
  return isKnownEntityType(payload, knownTypeIds) ? payload : null;
}
