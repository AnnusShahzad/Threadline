import type { Edge, Entity } from "../api/types";
import { LUCIDE_ICON_NODES, type IconNode } from "./lucideIconData";

const FALLBACK_ICON = "circle-help";

/** Built-in entity types keep their icon even when the registry omits them. */
const BUILTIN_ICONS: Record<string, string> = {
  domain: "globe",
  ipv4_address: "network",
  ipv6_address: "network",
  dns_record: "file-text",
  email_address: "mail",
  url: "link",
  username: "at-sign",
  person: "user-round",
  organization: "building-2",
};

const ALLOWED_ELEMENTS = new Set([
  "circle",
  "ellipse",
  "line",
  "path",
  "polygon",
  "polyline",
  "rect",
]);

const cache = new Map<string, string>();

function iconNameFor(typeId: string, declaredIcon: string | undefined): string {
  if (declaredIcon !== undefined && declaredIcon in LUCIDE_ICON_NODES) {
    return declaredIcon;
  }
  const builtin = BUILTIN_ICONS[typeId];
  if (builtin !== undefined) {
    return builtin;
  }
  return FALLBACK_ICON;
}

/** Numeric character references keep the markup safe inside a quoted attribute. */
function escapeAttribute(value: string): string {
  return value
    .replace(/&/g, "&#38;")
    .replace(/"/g, "&#34;")
    .replace(/</g, "&#60;")
    .replace(/>/g, "&#62;");
}

function renderIcon(nodes: IconNode[]): string {
  const body = nodes
    .filter(([element]) => ALLOWED_ELEMENTS.has(element))
    .map(([element, attributes]) => {
      const rendered = Object.entries(attributes)
        .filter(([name]) => name !== "key")
        .map(([name, value]) => `${name}="${escapeAttribute(String(value))}"`)
        .join(" ");
      return `<${element} ${rendered} />`;
    })
    .join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">${body}</svg>`;
}

/** Build one sanitized SVG data URL for an entity type icon. */
export function iconDataUrl(typeId: string, declaredIcon?: string): string {
  const name = iconNameFor(typeId, declaredIcon);
  const cached = cache.get(name);
  if (cached !== undefined) {
    return cached;
  }
  const nodes = LUCIDE_ICON_NODES[name] ?? LUCIDE_ICON_NODES[FALLBACK_ICON] ?? [];
  const url = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(renderIcon(nodes))}`;
  cache.set(name, url);
  return url;
}

/** Icon colour by entity category, so types read apart at a glance. */
const CATEGORY_COLOURS: Record<string, string> = {
  network: "#38bdf8",
  people: "#a78bfa",
  infrastructure: "#f59e0b",
  security: "#f87171",
};

export function colourForCategory(category: string): string {
  return CATEGORY_COLOURS[category.toLowerCase()] ?? "#38bdf8";
}

export type GraphElementInput = {
  entity: Entity;
  iconUrl: string;
  colour: string;
  dimmed: boolean;
  highlighted: boolean;
};

export type GraphEdgeInput = {
  edge: Edge;
  manual: boolean;
  dimmed: boolean;
};

export function elementKey(entityId: string): string {
  return `entity:${entityId}`;
}

export function edgeKey(edgeId: string): string {
  return `edge:${edgeId}`;
}
