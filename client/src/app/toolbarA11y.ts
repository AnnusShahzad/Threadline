import type { ReactElement } from "react";

type ToolbarActionBase = {
  id: string;
  /** Accessible name; for toggle actions it must stay stable across states. */
  label: string;
  icon: ReactElement;
  group?: string;
  disabled?: boolean;
  onSelect(): void;
};

/**
 * Toolbar actions come in two kinds: ordinary actions never expose
 * aria-pressed, toggle actions always do and carry a stable label,
 * so the accessible name never contradicts the pressed state.
 */
export type ToolbarAction =
  | (ToolbarActionBase & { pressed?: undefined })
  | (ToolbarActionBase & { pressed: boolean });

/** The aria-pressed value for a toolbar button: undefined for ordinary actions. */
export function ariaPressedOf(action: ToolbarAction): boolean | undefined {
  return action.pressed;
}
