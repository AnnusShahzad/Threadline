import { useMemo } from "react";
import { LogDrawer } from "./logDrawer";
import { MenuBar, type MenuDefinition } from "./menuBar";
import { StatusBar } from "./statusBar";
import { TOOLBAR_ICONS, Toolbar, type ToolbarAction } from "./toolbar";
import { useApp } from "../state/AppContext";

export function AppShell(): React.ReactElement {
  const { state, commands } = useApp();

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
        items: [{ id: "edit.clearLogs", label: "Clear client log", onSelect: commands.clearLogs }],
      },
      {
        id: "view",
        label: "View",
        items: [
          {
            id: "view.panels",
            label: "Toggle panels",
            checked: state.panels.palette && state.panels.inspector,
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
    [commands, state.panels.inspector, state.panels.logs, state.panels.palette],
  );

  const toolbarActions = useMemo<ToolbarAction[]>(
    () => [
      { id: "addEntity", label: "Add entity", icon: TOOLBAR_ICONS.addEntity, disabled: true, onSelect: () => {} },
      { id: "addLink", label: "Add link", icon: TOOLBAR_ICONS.addLink, disabled: true, onSelect: () => {} },
      { id: "delete", label: "Delete selection", icon: TOOLBAR_ICONS.delete, disabled: true, onSelect: () => {} },
      { id: "zoomIn", label: "Zoom in", icon: TOOLBAR_ICONS.zoomIn, disabled: true, onSelect: () => {} },
      { id: "zoomOut", label: "Zoom out", icon: TOOLBAR_ICONS.zoomOut, disabled: true, onSelect: () => {} },
      { id: "fit", label: "Fit graph", icon: TOOLBAR_ICONS.fit, disabled: true, onSelect: () => {} },
      {
        id: "layout",
        label: `Layout: ${state.layout}`,
        icon: TOOLBAR_ICONS.layout,
        disabled: true,
        onSelect: () => {},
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
    [commands, state.layout, state.panels.logs],
  );

  return (
    <div className="shell">
      <MenuBar menus={menus} />
      <Toolbar actions={toolbarActions} />
      <main className="shell__main">
        <p className="graph-canvas__empty">No investigation open yet.</p>
      </main>
      {state.panels.logs ? <LogDrawer logs={state.logs} onClear={commands.clearLogs} /> : null}
      <StatusBar state={state} onToggleLogs={() => commands.togglePanel("logs")} />
    </div>
  );
}
