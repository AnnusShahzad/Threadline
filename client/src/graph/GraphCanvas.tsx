import { useEffect, useMemo, useRef, useState } from "react";
import { EntityEditorDialog, type EntityEditorTarget } from "../panels/EntityEditorDialog";
import { useApp } from "../state/AppContext";
import { GraphAdapter } from "./cytoscapeAdapter";
import { readEntityDrag } from "./entityDrag";
import { colourForCategory } from "./icons";
import { entityIconDataUrl } from "./entityIcon";

export type ContextMenuTarget = {
  entityId: string;
  clientX: number;
  clientY: number;
};

export type GraphCanvasProps = {
  adapterRef: React.RefObject<GraphAdapter | null>;
  onContextMenu(target: ContextMenuTarget): void;
  onRequestContextMenu(entityId: string): void;
};

/**
 * Owns the Cytoscape adapter and hands it snapshots; React keeps no graph instance.
 */
export function GraphCanvas({
  adapterRef,
  onContextMenu,
  onRequestContextMenu,
}: GraphCanvasProps): React.ReactElement {
  const { state, commands } = useApp();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [ready, setReady] = useState(false);
  const [editor, setEditor] = useState<EntityEditorTarget | null>(null);
  const entitiesRef = useRef(state.graph.entities);
  entitiesRef.current = state.graph.entities;

  const typeById = useMemo(() => {
    return new Map(state.entityTypes.map((type) => [type.type_id, type]));
  }, [state.entityTypes]);

  const knownTypeIds = useMemo(() => {
    return state.entityTypes.map((type) => type.type_id);
  }, [state.entityTypes]);

  useEffect(() => {
    const container = containerRef.current;
    if (container === null) {
      return;
    }
    const adapter = new GraphAdapter({
      onSelectionChange: (selection) => {
        commands.select(selection.entityIds, selection.edgeIds);
      },
      onContextMenu: (target) => {
        onContextMenu(target);
      },
      onNodeDoubleClick: (entityId) => {
        const entity = entitiesRef.current.find((item) => item.id === entityId);
        if (entity === undefined) {
          return;
        }
        setEditor({ mode: "rename", entity });
      },
    });
    adapter.mount(container);
    adapterRef.current = adapter;
    setReady(true);
    return () => {
      adapter.destroy();
      adapterRef.current = null;
      setReady(false);
    };
  }, [adapterRef, commands, onContextMenu]);

  const snapshot = useMemo(() => {
    const text = state.filter.text.trim().toLowerCase();
    const matchingIds = new Set(
      state.graph.entities
        .filter((entity) => {
          if (state.filter.typeId !== null && entity.type !== state.filter.typeId) {
            return false;
          }
          if (text === "") {
            return true;
          }
          return entity.value.toLowerCase().includes(text) || entity.type.toLowerCase().includes(text);
        })
        .map((entity) => entity.id),
    );
    const filtering = state.filter.typeId !== null || text !== "";
    const highlighted = new Set(state.highlightedEntityIds);
    const entities = state.graph.entities.map((entity) => {
      const type = typeById.get(entity.type);
      const colour = colourForCategory(type?.category ?? "");
      return {
        entity,
        iconUrl: entityIconDataUrl(entity, type?.icon, colour),
        colour,
        dimmed: filtering && !matchingIds.has(entity.id),
        highlighted: highlighted.has(entity.id),
      };
    });
    const edges = state.graph.edges.map((edge) => ({
      edge,
      manual: edge.transform === null,
      dimmed: filtering && !(matchingIds.has(edge.source_id) && matchingIds.has(edge.target_id)),
    }));
    return { entities, edges };
  }, [state.filter, state.graph, state.highlightedEntityIds, typeById]);

  useEffect(() => {
    if (!ready) {
      return;
    }
    const stats = adapterRef.current?.apply(snapshot);
    const surface = containerRef.current;
    if (stats === undefined || surface === null) {
      return;
    }
    surface.dataset.graphNodes = String(stats.nodes);
    surface.dataset.graphEdges = String(stats.edges);
    surface.dataset.graphDataWrites = String(stats.dataWrites);
    surface.dataset.graphClassWrites = String(stats.classWrites);
    surface.dataset.graphAdded = String(stats.added);
    surface.dataset.graphRemoved = String(stats.removed);
    surface.dataset.graphApplyMs = stats.applyMs.toFixed(3);
  }, [adapterRef, ready, snapshot]);

  useEffect(() => {
    if (!ready) {
      return;
    }
    adapterRef.current?.setSelection(state.selection);
  }, [adapterRef, ready, state.selection]);

  useEffect(() => {
    if (!ready) {
      return;
    }
    adapterRef.current?.applyLayout(state.layout);
  }, [adapterRef, ready, state.layout]);

  const editorPosition =
    editor !== null && editor.mode === "create" ? editor.position : undefined;

  const handleDrop = (event: React.DragEvent<HTMLDivElement>): void => {
    event.preventDefault();
    const payload = readEntityDrag(event.dataTransfer, knownTypeIds);
    if (payload === null) {
      return;
    }
    const position = adapterRef.current?.modelPositionAt(event.clientX, event.clientY);
    setEditor({ mode: "create", typeId: payload.typeId, position: position ?? undefined });
  };

  return (
    <div className="graph-canvas">
      <div
        className="graph-canvas__surface"
        ref={containerRef}
        data-testid="graph-surface"
        tabIndex={0}
        role="application"
        aria-label="Graph canvas"
        onDragOver={(event) => {
          event.preventDefault();
          event.dataTransfer.dropEffect = "copy";
        }}
        onDrop={handleDrop}
        onKeyDown={(event) => {
          if (event.key === "ContextMenu" || event.key === "F10") {
            const entityId = state.selection.entityIds[0];
            if (entityId === undefined) {
              return;
            }
            event.preventDefault();
            onRequestContextMenu(entityId);
          }
        }}
      />
      {state.graph.entities.length === 0 ? (
        <p className="graph-canvas__empty">
          <span>Add an entity from the palette to begin mapping relationships.</span>
          <span className="graph-canvas__empty-detail">
            Drag a palette row onto the canvas, or press F10 to open entity actions.
          </span>
        </p>
      ) : null}
      {editor === null ? null : (
        <EntityEditorDialog
          target={editor}
          onClose={() => setEditor(null)}
          onCreated={(entity) => {
            setEditor(null);
            commands.select([entity.id], []);
            if (editorPosition !== undefined) {
              adapterRef.current?.setEntityPosition(entity.id, editorPosition);
            }
            void commands.refreshGraph();
          }}
          onRenamed={(entity) => {
            setEditor(null);
            commands.select([entity.id], []);
            void commands.refreshGraph();
          }}
        />
      )}
    </div>
  );
}
