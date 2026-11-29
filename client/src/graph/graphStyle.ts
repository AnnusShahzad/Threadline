import type { StylesheetJsonBlock } from "cytoscape";

/** Token values the graph chrome reads from the DOM shell's custom properties. */
export type GraphTokens = {
  surfacePanel: string;
  textPrimary: string;
  textSecondary: string;
  textMuted: string;
  warning: string;
};

/**
 * Cytoscape stylesheet built from the current token values.
 *
 * Pure so a rebuild (e.g. after a prefers-contrast flip) provably picks
 * up the freshly read custom properties instead of stale captured ones.
 */
export function graphStyle(t: GraphTokens): StylesheetJsonBlock[] {
  return [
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
        color: t.textSecondary,
        "font-size": 10,
        "text-valign": "bottom",
        "text-halign": "center",
        "text-margin-y": 9,
        "text-wrap": "wrap",
        "text-max-width": "120px",
        "text-background-color": t.surfacePanel,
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
      selector: "node:hover",
      style: { "border-opacity": 0.8 },
    },
    {
      selector: "node:selected",
      style: {
        "border-opacity": 1,
        "border-width": 3,
        color: t.textPrimary,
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
        "line-color": t.textMuted,
        "target-arrow-color": t.textMuted,
        "target-arrow-shape": "triangle",
        label: "data(label)",
        color: t.textMuted,
        "font-size": 9,
        "text-rotation": "autorotate",
        "text-background-color": t.surfacePanel,
        "text-background-opacity": 0.85,
        "text-background-padding": "1px",
      },
    },
    {
      selector: "edge:hover",
      style: {
        width: 2.5,
        "line-color": t.textSecondary,
        "target-arrow-color": t.textSecondary,
      },
    },
    {
      selector: "edge.manual",
      style: {
        "line-style": "dashed",
        "line-color": t.warning,
        "target-arrow-color": t.warning,
      },
    },
    {
      selector: "edge.dimmed",
      style: { opacity: 0.12 },
    },
  ];
}
