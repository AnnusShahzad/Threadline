import { useRef, useState } from "react";
import { clampPaneWidth, PANE_LIMITS, type PaneSide } from "./paneLayout";

export type PaneResizerProps = {
  side: PaneSide;
  width: number;
  onWidthChange(width: number): void;
};

const KEYBOARD_STEP = 16;
const KEYBOARD_LARGE_STEP = 48;
const DOUBLE_CLICK_WINDOW_MS = 400;
const DOUBLE_CLICK_SLOP_PX = 6;

/**
 * Vertical separator that drags and keys the owning pane width.
 *
 * `aria-valuenow` is the pane width measured from the outer window edge, so
 * arrow keys move the separator in the pressed direction and the announced
 * value stays the distance from that edge.
 */
export function PaneResizer({ side, width, onWidthChange }: PaneResizerProps): React.ReactElement {
  const drag = useRef<{ pointerId: number; startX: number; startWidth: number } | null>(null);
  const lastTap = useRef<{ time: number; x: number } | null>(null);
  const [dragging, setDragging] = useState(false);
  const limits = PANE_LIMITS[side];

  const handlePointerDown = (event: React.PointerEvent<HTMLDivElement>): void => {
    if (event.button !== 0) {
      return;
    }
    event.preventDefault();
    event.currentTarget.focus();
    const previous = lastTap.current;
    lastTap.current = { time: event.timeStamp, x: event.clientX };
    // Cancelling pointerdown suppresses compatibility click events, so the
    // double click is detected from pointer timing instead of dblclick.
    if (
      previous !== null &&
      event.timeStamp - previous.time < DOUBLE_CLICK_WINDOW_MS &&
      Math.abs(event.clientX - previous.x) <= DOUBLE_CLICK_SLOP_PX
    ) {
      lastTap.current = null;
      onWidthChange(limits.default);
      return;
    }
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { pointerId: event.pointerId, startX: event.clientX, startWidth: width };
    setDragging(true);
  };

  const handlePointerMove = (event: React.PointerEvent<HTMLDivElement>): void => {
    const state = drag.current;
    if (state === null || state.pointerId !== event.pointerId) {
      return;
    }
    const delta = event.clientX - state.startX;
    const next = side === "left" ? state.startWidth + delta : state.startWidth - delta;
    onWidthChange(clampPaneWidth(side, next));
  };

  const handlePointerUp = (event: React.PointerEvent<HTMLDivElement>): void => {
    if (drag.current?.pointerId !== event.pointerId) {
      return;
    }
    drag.current = null;
    setDragging(false);
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLDivElement>): void => {
    const step = event.shiftKey ? KEYBOARD_LARGE_STEP : KEYBOARD_STEP;
    let next: number | null = null;
    if (event.key === "ArrowLeft") {
      next = side === "left" ? width - step : width + step;
    } else if (event.key === "ArrowRight") {
      next = side === "left" ? width + step : width - step;
    } else if (event.key === "Home") {
      next = limits.default;
    }
    if (next === null) {
      return;
    }
    event.preventDefault();
    onWidthChange(clampPaneWidth(side, next));
  };

  return (
    <div
      className={`pane-resizer pane-resizer--${side}`}
      data-dragging={dragging}
      role="separator"
      aria-orientation="vertical"
      aria-label={`Resize ${side} panel`}
      aria-valuemin={limits.min}
      aria-valuemax={limits.max}
      aria-valuenow={width}
      tabIndex={0}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
      onKeyDown={handleKeyDown}
    />
  );
}
