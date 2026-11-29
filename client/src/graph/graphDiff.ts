export type NodeVisualState = {
  label: string;
  icon: string;
  colour: string;
  dimmed: boolean;
  highlighted: boolean;
};

export type EdgeVisualState = {
  label: string;
  manual: boolean;
  dimmed: boolean;
};

export type GraphStyleDiff = {
  data: Record<string, string>;
  classes: Array<{ name: string; enabled: boolean }>;
};

export function diffNodeState(previous: NodeVisualState, next: NodeVisualState): GraphStyleDiff {
  const data: Record<string, string> = {};
  if (previous.label !== next.label) {
    data.label = next.label;
  }
  if (previous.icon !== next.icon) {
    data.icon = next.icon;
  }
  if (previous.colour !== next.colour) {
    data.colour = next.colour;
  }
  const classes: GraphStyleDiff["classes"] = [];
  if (previous.dimmed !== next.dimmed) {
    classes.push({ name: "dimmed", enabled: next.dimmed });
  }
  if (previous.highlighted !== next.highlighted) {
    classes.push({ name: "highlighted", enabled: next.highlighted });
  }
  return { data, classes };
}

export function diffEdgeState(previous: EdgeVisualState, next: EdgeVisualState): GraphStyleDiff {
  const data: Record<string, string> = {};
  if (previous.label !== next.label) {
    data.label = next.label;
  }
  const classes: GraphStyleDiff["classes"] = [];
  if (previous.manual !== next.manual) {
    classes.push({ name: "manual", enabled: next.manual });
  }
  if (previous.dimmed !== next.dimmed) {
    classes.push({ name: "dimmed", enabled: next.dimmed });
  }
  return { data, classes };
}
