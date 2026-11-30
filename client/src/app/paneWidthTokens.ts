/** Responsive panel width tokens the stylesheet defines for the viewport. */

export type PaneWidthTokens = {
  left: number | null;
  right: number | null;
};

/** A style source that reports one custom property value. */
export type StyleSource = {
  getPropertyValue(property: string): string;
};

/** Parse one px token; a missing, malformed, or non-positive value reports null. */
export function parsePaneWidthToken(value: string): number | null {
  const trimmed = value.trim();
  if (!trimmed.endsWith("px")) {
    return null;
  }
  const pixels = Number.parseFloat(trimmed);
  if (!Number.isFinite(pixels) || pixels <= 0) {
    return null;
  }
  return pixels;
}

/** Read the panel width tokens for the current viewport; no document reports nulls. */
export function readPaneWidthTokens(): PaneWidthTokens {
  if (typeof document === "undefined") {
    return { left: null, right: null };
  }
  try {
    const styles = getComputedStyle(document.documentElement);
    return {
      left: parsePaneWidthToken(styles.getPropertyValue("--size-panel-left")),
      right: parsePaneWidthToken(styles.getPropertyValue("--size-panel-right")),
    };
  } catch {
    return { left: null, right: null };
  }
}
