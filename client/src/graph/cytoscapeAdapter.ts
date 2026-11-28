import cytoscape, { type Core, type ElementDefinition, type NodeSingular } from "cytoscape";
import type { Edge, Entity } from "../api/types";
import type { LayoutName } from "../state/appState";

export type NodeSpec = {
  entity: Entity;
  iconUrl: string;
  colour: string;
  dimmed: boolean;
  highlighted: boolean;
};

export type EdgeSpec = {
  edge: Edge;
  manual: boolean;
  dimmed: boolean;
};

export type GraphSnapshotInput = {
  entities: NodeSpec[];
  edges: EdgeSpec[];
};

export type GraphSelection = {
  entityIds: string[];
  edgeIds: string[];
};

export type GraphCallbacks = {
  onSelectionChange(selection: GraphSelection): void;
  onContextMenu(target: { entityId: string; clientX: number; clientY: number }): void;
};

const ENTITY_PREFIX = "entity:";
const EDGE_PREFIX = "edge:";

/** Distance in model units between neighbouring new nodes. */
const NEW_NODE_SPACING = 90;

/** Place the nth candidate on an outward spiral from the viewport centre. */
function spiralPosition(index: number): { x: number; y: number } {
  if (index === 0) {
    return { x: 0, y: 0 };
  }
  const angle = index * 2.399963;
  const radius = NEW_NODE_SPACING * Math.sqrt(index);
  return { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius };
}

/** True when a candidate position sits on top of an existing node. */
function overlaps(candidate: { x: number; y: number }, occupied: { x: number; y: number }[]): boolean {
  return occupied.some(
    (position) =>
      Math.hypot(candidate.x - position.x, candidate.y - position.y) < NEW_NODE_SPACING * 0.7,
  );
}

/**
 * Owns the Cytoscape instance and every mutation of it.
 *
 * React never holds the instance; it hands over snapshots and commands.
 */
export class GraphAdapter {
  private cy: Core | null = null;
  private container: HTMLElement | null = null;
  private onContextMenu: ((event: MouseEvent) => void) | null = null;
  private readonly callbacks: GraphCallbacks;
  private knownEntities = new Map<string, string>();
  private knownEdges = new Map<string, string>();
  private suppressSelectionEvent = false;

  constructor(callbacks: GraphCallbacks) {
    this.callbacks = callbacks;
  }

  mount(container: HTMLElement): void {
    this.cy = cytoscape({
      container,
      elements: [],
      style: [
        {
          selector: "node",
          style: {
            width: 34,
            height: 34,
            "background-color": "transparent",
            "background-image": "data(icon)",
            "background-fit": "contain",
            "background-width": "100%",
            "background-height": "100%",
            label: "data(label)",
            color: "#cbd5e1",
            "font-size": 10,
            "text-valign": "bottom",
            "text-halign": "center",
            "text-margin-y": 9,
            "text-wrap": "wrap",
            "text-max-width": "120px",
            "text-background-color": "#0b1220",
            "text-background-opacity": 0.92,
            "text-background-padding": "2px",
            "text-background-shape": "roundrectangle",
            "border-width": 2,
            "border-color": "data(colour)",
            "border-opacity": 0.35,
            "background-opacity": 0,
          },
        },
        {
          selector: "node:selected",
          style: {
            "border-opacity": 1,
            "border-width": 3,
            color: "#f8fafc",
            "text-background-opacity": 1,
          },
        },
        {
          selector: "node.dimmed",
          style: { opacity: 0.22 },
        },
        {
          selector: "node.highlighted",
          style: {
            "border-opacity": 1,
            "border-width": 3,
            "background-opacity": 0.35,
          },
        },
        {
          selector: "edge",
          style: {
            width: 1.5,
            "curve-style": "bezier",
            "line-color": "#64748b",
            "target-arrow-color": "#64748b",
            "target-arrow-shape": "triangle",
            label: "data(label)",
            color: "#94a3b8",
            "font-size": 9,
            "text-rotation": "autorotate",
            "text-background-color": "#0b1220",
            "text-background-opacity": 0.85,
            "text-background-padding": "1px",
          },
        },
        {
          selector: "edge.manual",
          style: {
            "line-style": "dashed",
            "line-color": "#f59e0b",
            "target-arrow-color": "#f59e0b",
          },
        },
        {
          selector: "edge.dimmed",
          style: { opacity: 0.12 },
        },
      ],
      layout: { name: "grid" },
    });

    this.cy.on("select unselect", () => {
      if (this.suppressSelectionEvent) {
        return;
      }
      this.emitSelection();
    });

    // Cytoscape exposes no contextmenu event, so the DOM event drives the menu.
    this.container = container;
    this.onContextMenu = (event: MouseEvent): void => {
      const node = this.nodeAt(event);
      if (node === null) {
        return;
      }
      event.preventDefault();
      node.select();
      this.callbacks.onContextMenu({
        entityId: node.id().replace(ENTITY_PREFIX, ""),
        clientX: event.clientX,
        clientY: event.clientY,
      });
    };
    container.addEventListener("contextmenu", this.onContextMenu);
  }

  /** Screen position of a node, used to anchor the keyboard context menu. */
  nodePosition(entityId: string): { clientX: number; clientY: number } | null {
    const cy = this.cy;
    const bounds = this.container?.getBoundingClientRect();
    if (cy === null || bounds === undefined) {
      return null;
    }
    const node = cy.getElementById(`${ENTITY_PREFIX}${entityId}`);
    if (node.empty()) {
      return null;
    }
    const rendered = node.renderedPosition();
    return {
      clientX: bounds.left + rendered.x,
      clientY: bounds.top + rendered.y,
    };
  }

  /** Find the node under a pointer position, if any. */
  private nodeAt(event: MouseEvent): NodeSingular | null {
    const cy = this.cy;
    if (cy === null) {
      return null;
    }
    const bounds = this.container?.getBoundingClientRect();
    if (bounds === undefined) {
      return null;
    }
    const x = event.clientX - bounds.left;
    const y = event.clientY - bounds.top;
    let found: NodeSingular | null = null;
    cy.nodes().forEach((node) => {
      const box = node.renderedBoundingBox();
      if (x >= box.x1 && x <= box.x2 && y >= box.y1 && y <= box.y2) {
        found = node as NodeSingular;
      }
    });
    return found;
  }

  /** Apply a snapshot with incremental add, update, and remove operations. */
  apply(snapshot: GraphSnapshotInput): void {
    const cy = this.cy;
    if (cy === null) {
      return;
    }

    const nextEntities = new Map(snapshot.entities.map((spec) => [spec.entity.id, spec]));
    const nextEdges = new Map(snapshot.edges.map((spec) => [spec.edge.id, spec]));

    const removedNodes: string[] = [];
    for (const [entityId, nodeId] of this.knownEntities) {
      if (!nextEntities.has(entityId)) {
        removedNodes.push(nodeId);
      }
    }
    const removedEdges: string[] = [];
    for (const [edgeId, edgeNodeId] of this.knownEdges) {
      if (!nextEdges.has(edgeId)) {
        removedEdges.push(edgeNodeId);
      }
    }

    for (const nodeId of removedEdges) {
      cy.getElementById(nodeId).remove();
    }
    for (const nodeId of removedNodes) {
      cy.getElementById(nodeId).remove();
    }
    this.knownEntities = new Map();
    this.knownEdges = new Map();

    const additions: ElementDefinition[] = [];
    const updates: { id: string; data: Record<string, string | number> }[] = [];
    const centre = this.viewportCentre();
    // Existing nodes keep their positions; new nodes spiral out from the
    // viewport centre until they find free space.
    const occupied = cy
      .nodes()
      .map((node) => {
        const position = node.position();
        return { x: position.x, y: position.y };
      });
    let addedCount = 0;

    for (const spec of snapshot.entities) {
      const nodeId = `${ENTITY_PREFIX}${spec.entity.id}`;
      const data = {
        label: spec.entity.value,
        icon: spec.iconUrl,
        colour: spec.colour,
      };
      if (!cy.getElementById(nodeId).empty()) {
        updates.push({ id: nodeId, data });
      } else {
        let offset = spiralPosition(addedCount);
        let attempt = addedCount;
        while (overlaps({ x: centre.x + offset.x, y: centre.y + offset.y }, occupied)) {
          attempt += 1;
          offset = spiralPosition(attempt);
        }
        const position = { x: centre.x + offset.x, y: centre.y + offset.y };
        occupied.push(position);
        additions.push({
          group: "nodes",
          data: { ...data, id: nodeId },
          position,
        });
        addedCount = attempt + 1;
      }
      this.knownEntities.set(spec.entity.id, nodeId);
    }

    for (const spec of snapshot.edges) {
      const edgeId = `${EDGE_PREFIX}${spec.edge.id}`;
      const data = { label: spec.edge.label };
      if (!cy.getElementById(edgeId).empty()) {
        updates.push({ id: edgeId, data });
      } else {
        additions.push({
          group: "edges",
          data: {
            ...data,
            id: edgeId,
            source: `${ENTITY_PREFIX}${spec.edge.source_id}`,
            target: `${ENTITY_PREFIX}${spec.edge.target_id}`,
          },
        });
      }
      this.knownEdges.set(spec.edge.id, edgeId);
    }

    if (additions.length > 0) {
      cy.add(additions);
    }
    for (const update of updates) {
      cy.getElementById(update.id).data(update.data);
    }

    this.applyClasses(snapshot);
  }

  private applyClasses(snapshot: GraphSnapshotInput): void {
    const cy = this.cy;
    if (cy === null) {
      return;
    }
    for (const spec of snapshot.entities) {
      const node = cy.getElementById(`${ENTITY_PREFIX}${spec.entity.id}`);
      node.toggleClass("dimmed", spec.dimmed);
      node.toggleClass("highlighted", spec.highlighted);
    }
    for (const spec of snapshot.edges) {
      const edge = cy.getElementById(`${EDGE_PREFIX}${spec.edge.id}`);
      edge.toggleClass("manual", spec.manual);
      edge.toggleClass("dimmed", spec.dimmed);
    }
  }

  setSelection(selection: GraphSelection): void {
    const cy = this.cy;
    if (cy === null) {
      return;
    }
    const wanted = new Set(selection.entityIds.map((id) => `${ENTITY_PREFIX}${id}`));
    this.suppressSelectionEvent = true;
    cy.nodes().forEach((node) => {
      if (wanted.has(node.id())) {
        node.select();
      } else {
        node.unselect();
      }
    });
    this.suppressSelectionEvent = false;
  }

  zoomIn(): void {
    const cy = this.cy;
    if (cy === null) {
      return;
    }
    cy.zoom({
      level: Math.min(4, cy.zoom() * 1.2),
      renderedPosition: this.renderedCentre(),
    });
  }

  zoomOut(): void {
    const cy = this.cy;
    if (cy === null) {
      return;
    }
    cy.zoom({
      level: Math.max(0.05, cy.zoom() / 1.2),
      renderedPosition: this.renderedCentre(),
    });
  }

  fit(): void {
    this.cy?.fit(undefined, 60);
  }

  reset(): void {
    this.cy?.reset();
  }

  applyLayout(layout: LayoutName): void {
    const cy = this.cy;
    if (cy === null) {
      return;
    }
    if (layout === "grid") {
      cy.layout({ name: "grid", animate: false, padding: 60 }).run();
      return;
    }
    if (layout === "concentric") {
      cy.layout({
        name: "concentric",
        animate: false,
        padding: 60,
        concentric: (node: NodeSingular) => node.degree(),
        levelWidth: () => 1,
      }).run();
      return;
    }
    cy.layout({
      name: "breadthfirst",
      animate: false,
      padding: 60,
      directed: false,
      spacingFactor: 1.2,
    }).run();
  }

  private centre(): { x: number; y: number } {
    const cy = this.cy;
    if (cy === null) {
      return { x: 0, y: 0 };
    }
    const extent = cy.extent();
    return { x: (extent.x1 + extent.x2) / 2, y: (extent.y1 + extent.y2) / 2 };
  }

  /**
   * Centre of the visible area in model coordinates.
   *
   * `cy.extent()` already reports the model-space viewport box, so its midpoint
   * needs no further conversion.
   */
  private viewportCentre(): { x: number; y: number } {
    return this.centre();
  }

  /** Centre of the visible area in rendered pixels, for zoom anchoring. */
  private renderedCentre(): { x: number; y: number } {
    const cy = this.cy;
    if (cy === null) {
      return { x: 0, y: 0 };
    }
    const extent = cy.renderedExtent();
    return { x: (extent.x1 + extent.x2) / 2, y: (extent.y1 + extent.y2) / 2 };
  }

  private emitSelection(): void {
    const cy = this.cy;
    if (cy === null) {
      return;
    }
    const entityIds: string[] = [];
    const edgeIds: string[] = [];
    cy.nodes(":selected").forEach((node) => {
      entityIds.push(node.id().replace(ENTITY_PREFIX, ""));
    });
    cy.edges(":selected").forEach((edge) => {
      edgeIds.push(edge.id().replace(EDGE_PREFIX, ""));
    });
    this.callbacks.onSelectionChange({ entityIds, edgeIds });
  }

  destroy(): void {
    if (this.container !== null && this.onContextMenu !== null) {
      this.container.removeEventListener("contextmenu", this.onContextMenu);
    }
    this.container = null;
    this.onContextMenu = null;
    this.cy?.destroy();
    this.cy = null;
    this.knownEntities.clear();
    this.knownEdges.clear();
  }
}
