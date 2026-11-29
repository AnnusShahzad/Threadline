import { LUCIDE_ICON_NODES, type IconNode } from "./lucideIconData.ts";

const FALLBACK_ICON = "circle-help";

/** Built-in entity types keep their icon even when the registry omits them. */
const BUILTIN_ICONS = new Map<string, string>([
  ["domain", "globe"],
  ["ipv4_address", "network"],
  ["ipv6_address", "network"],
  ["dns_record", "file-text"],
  ["email_address", "mail"],
  ["url", "link"],
  ["username", "at-sign"],
  ["person", "user-round"],
  ["organization", "building-2"],
]);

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
  if (declaredIcon !== undefined && LUCIDE_ICON_NODES.has(declaredIcon)) {
    return declaredIcon;
  }
  return BUILTIN_ICONS.get(typeId) ?? FALLBACK_ICON;
}

/** Numeric character references keep the markup safe inside a quoted attribute. */
function escapeAttribute(value: string): string {
  return value
    .replace(/&/g, "&#38;")
    .replace(/"/g, "&#34;")
    .replace(/</g, "&#60;")
    .replace(/>/g, "&#62;");
}

/** Colour of the icon strokes; an embedded SVG cannot inherit `currentColor`. */
const ICON_STROKE = "#e2e8f0";

function renderIcon(nodes: IconNode[], stroke: string): string {
  const body = nodes
    .filter(([element]) => ALLOWED_ELEMENTS.has(element))
    .map(([element, attributes]) => {
      const rendered = Object.entries(attributes)
        .filter(([name]) => name !== "key")
        .map(([name, value]) => {
          // `currentColor` resolves to black inside an isolated SVG document,
          // so every reference becomes the explicit stroke colour.
          const resolved = value === "currentColor" ? stroke : String(value);
          return `${name}="${escapeAttribute(resolved)}"`;
        })
        .join(" ");
      return `<${element} ${rendered} />`;
    })
    .join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="${stroke}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">${body}</svg>`;
}

/**
 * Build one sanitized SVG data URL for an entity type icon.
 *
 * The stroke colour is explicit because a data URL is an isolated document that
 * cannot resolve `currentColor` against the page.
 */
export function iconDataUrl(typeId: string, declaredIcon?: string, stroke: string = ICON_STROKE): string {
  const name = iconNameFor(typeId, declaredIcon);
  const key = `${name}|${stroke}`;
  const cached = cache.get(key);
  if (cached !== undefined) {
    return cached;
  }
  const nodes = LUCIDE_ICON_NODES.get(name) ?? LUCIDE_ICON_NODES.get(FALLBACK_ICON) ?? [];
  const url = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(renderIcon(nodes, stroke))}`;
  cache.set(key, url);
  return url;
}

/** Icon colour by entity category, so types read apart at a glance. */
const CATEGORY_COLOURS = new Map<string, string>([
  ["network", "#38bdf8"],
  ["people", "#a78bfa"],
  ["infrastructure", "#f59e0b"],
  ["security", "#f87171"],
]);

export function colourForCategory(category: string): string {
  return CATEGORY_COLOURS.get(category.toLowerCase()) ?? "#38bdf8";
}
