import { useCallback, useMemo, useRef, useState } from "react";
import { LogDrawer } from "./logDrawer";
import { MenuBar, type MenuDefinition } from "./menuBar";
import { StatusBar } from "./statusBar";
import { TOOLBAR_ICONS, Toolbar, type ToolbarAction } from "./toolbar";
import { GraphAdapter } from "../graph/cytoscapeAdapter";
import { GraphCanvas, type ContextMenuTarget } from "../graph/GraphCanvas";
import { useApp } from "../state/AppContext";
import type { LayoutName } from "../state/appState";

export function AppShell(): React.ReactElement {
  const { state, commands } = useApp();
  const adapterRef = useRef<GraphAdapter | null>(null);
  const [contextMenu, setContextMenu] = useState<ContextMenuTarget | null>(null);

  const graphCommand = useCallback(
    (command: "zoomIn" | "zoomOut" | "fit" | "reset") => {
      const adapter = adapterRef.current;
      if (adapter === null) {
        return;
      }
      if (command === "zoomIn") {
        adapter.zoomIn();
      } else if (command === "zoomOut") {
        adapter.zoomOut();
      } else if (command === "fit") {
        adapter.fit();
      } else {
        adapter.reset();
      }
    },
    [],
  );

  const menus = useMemo<MenuDefinition[]>(
    () => [
      {
        id: "file",
        label: "File",
        items: [
          {
            id: "file.reload",
            label: "Reload backend status",
            onSelect: () => void commands.refreshHealth(),
          },
        ],
      },
      {
        id: "edit",
        label: "Edit",
        items: [
          {
            id: "edit.clearSelection",
            label: "Clear selection",
            disabled: state.selection.entityIds.length === 0 && state.selection.edgeIds.length === 0,
            onSelect: () => commands.select([], []),
          },
          { id: "edit.clearLogs", label: "Clear client log", onSelect: commands.clearLogs },
        ],
      },
      {
        id: "view",
        label: "View",
        items: [
          { id: "view.zoomIn", label: "Zoom in", onSelect: () => graphCommand("zoomIn") },
          { id: "view.zoomOut", label: "Zoom out", onSelect: () => graphCommand("zoomOut") },
          { id: "view.fit", label: "Fit graph", onSelect: () => graphCommand("fit") },
          { id: "view.reset", label: "Reset view", onSelect: () => graphCommand("reset") },
          {
            id: "view.layoutGrid",
            label: "Layout: Grid",
            checked: state.layout === "grid",
            separatorBefore: true,
            onSelect: () => commands.setLayout("grid"),
          },
          {
            id: "view.layoutConcentric",
            label: "Layout: Concentric",
            checked: state.layout === "concentric",
            onSelect: () => commands.setLayout("concentric"),
          },
          {
            id: "view.layoutBfs",
            label: "Layout: Breadth-first",
            checked: state.layout === "breadthfirst",
            onSelect: () => commands.setLayout("breadthfirst"),
          },
          {
            id: "view.panels",
            label: "Toggle panels",
            checked: state.panels.palette && state.panels.inspector,
            separatorBefore: true,
            onSelect: () => {
              commands.togglePanel("palette");
              commands.togglePanel("inspector");
            },
          },
          {
            id: "view.logs",
            label: "Toggle logs",
            checked: state.panels.logs,
            onSelect: () => commands.togglePanel("logs"),
          },
        ],
      },
      {
        id: "transform",
        label: "Transform",
        items: [{ id: "transform.run", label: "Run transform", disabled: true }],
      },
      {
        id: "tools",
        label: "Tools",
        items: [{ id: "tools.plugins", label: "Refresh plugin registry", disabled: true }],
      },
      {
        id: "help",
        label: "Help",
        items: [
          {
            id: "help.shortcuts",
            label: "Keyboard shortcuts",
            onSelect: () =>
              commands.log({
                severity: "info",
                message: "Menu bar: arrow keys move, Enter runs a command, Escape closes the menu.",
              }),
          },
        ],
      },
    ],
    [commands, graphCommand, state.layout, state.panels.inspector, state.panels.logs, state.panels.palette, state.selection],
  );

  const toolbarActions = useMemo<ToolbarAction[]>(
    () => [
      { id: "addEntity", label: "Add entity", icon: TOOLBAR_ICONS.addEntity, disabled: true, onSelect: () => {} },
      { id: "addLink", label: "Add link", icon: TOOLBAR_ICONS.addLink, disabled: true, onSelect: () => {} },
      { id: "delete", label: "Delete selection", icon: TOOLBAR_ICONS.delete, disabled: true, onSelect: () => {} },
      { id: "zoomIn", label: "Zoom in", icon: TOOLBAR_ICONS.zoomIn, onSelect: () => graphCommand("zoomIn") },
      { id: "zoomOut", label: "Zoom out", icon: TOOLBAR_ICONS.zoomOut, onSelect: () => graphCommand("zoomOut") },
      { id: "fit", label: "Fit graph", icon: TOOLBAR_ICONS.fit, onSelect: () => graphCommand("fit") },
      {
        id: "layout",
        label: `Layout: ${state.layout}`,
        icon: TOOLBAR_ICONS.layout,
        onSelect: () => {
          const order: LayoutName[] = ["grid", "concentric", "breadthfirst"];
          const next = order[(order.indexOf(state.layout) + 1) % order.length];
          commands.setLayout(next ?? "grid");
        },
      },
      { id: "filter", label: "Clear filter", icon: TOOLBAR_ICONS.filter, disabled: true, onSelect: () => {} },
      {
        id: "logs",
        label: state.panels.logs ? "Hide logs" : "Show logs",
        icon: TOOLBAR_ICONS.logs,
        onSelect: () => commands.togglePanel("logs"),
      },
      { id: "settings", label: "Settings", icon: TOOLBAR_ICONS.settings, disabled: true, onSelect: () => {} },
    ],
    [commands, graphCommand, state.layout, state.panels.logs],
  );

  return (
    <div className="shell">
      <MenuBar menus={menus} />
      <Toolbar actions={toolbarActions} />
      <div className="shell__workspace">
        <main className="shell__main">
          <GraphCanvas adapterRef={adapterRef} onContextMenu={setContextMenu} />
          {contextMenu !== null ? (
            <div
              className="context-menu"
              role="menu"
              aria-label="Entity actions"
              style={{ left: `${contextMenu.clientX}px`, top: `${contextMenu.clientY}px` }}
            >
              <button
                type="button"
                role="menuitem"
                className="context-menu__item"
                onClick={() => setContextMenu(null)}
              >
                Close menu
              </button>
            </div>
          ) : null}
        </main>
      </div>
      {state.panels.logs ? <LogDrawer logs={state.logs} onClear={commands.clearLogs} /> : null}
      <StatusBar state={state} onToggleLogs={() => commands.togglePanel("logs")} />
    </div>
  );
}
