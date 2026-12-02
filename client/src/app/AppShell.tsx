import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
} from "lucide-react";
import { CollapsiblePaneSection } from "./CollapsiblePaneSection";
import { LogDrawer } from "./logDrawer";
import { MenuBar, type MenuDefinition } from "./menuBar";
import { PaneResizer } from "./PaneResizer";
import { ShortcutSettingsDialog } from "./ShortcutSettingsDialog";
import {
  clampPaneWidth,
  readPaneSections,
  readPaneVisibility,
  readPaneWidthOverrides,
  readPaneWidths,
  responsivePaneWidths,
  revealPaneSection,
  setPaneVisibility,
  togglePaneVisibility,
  writePaneSections,
  writePaneVisibility,
  writePaneWidths,
  type PaneSectionId,
  type PaneSectionState,
  type PaneSide,
  type PaneVisibility,
  type PaneWidth,
  type PaneWidthOverrides,
} from "./paneLayout";
import { StatusBar } from "./statusBar";
import { TOOLBAR_ICONS, Toolbar, type ToolbarAction } from "./toolbar";
import { GraphAdapter } from "../graph/cytoscapeAdapter";
import { GraphCanvas, type ContextMenuTarget } from "../graph/GraphCanvas";
import { EntityEditorDialog, type EntityEditorTarget } from "../panels/EntityEditorDialog";
import { EntityPalette } from "../panels/EntityPalette";
import { Inspector } from "../panels/Inspector";
import { InvestigationPicker } from "../panels/InvestigationPicker";
import { PluginManager } from "../panels/PluginManager";
import { RunStatus } from "../panels/RunStatus";
import { SettingsDialog } from "../panels/SettingsDialog";
import { applicableTransforms, TransformMenu } from "../panels/TransformMenu";
import {
  ariaKeyShortcuts,
  formatBinding,
  useShortcutBindings,
  useShortcuts,
  type ShortcutHandlers,
} from "../shortcuts";
import { useApp } from "../state/AppContext";
import type { LayoutName } from "../state/appState";
import { canRedo, canUndo } from "../state/graphHistory";

function moveContextMenuFocus(menu: HTMLElement, key: string): void {
  const enabled = [
    ...menu.querySelectorAll<HTMLButtonElement>('[role="menuitem"]:not(:disabled)'),
  ];
  if (enabled.length === 0) {
    return;
  }
  const current = enabled.indexOf(document.activeElement as HTMLButtonElement);
  let nextIndex: number;
  if (key === "Home") {
    nextIndex = 0;
  } else if (key === "End") {
    nextIndex = enabled.length - 1;
  } else if (current < 0) {
    nextIndex = key === "ArrowUp" ? enabled.length - 1 : 0;
  } else {
    const delta = key === "ArrowUp" ? -1 : 1;
    nextIndex = (current + delta + enabled.length) % enabled.length;
  }
  enabled[nextIndex]?.focus();
}

export function AppShell(): React.ReactElement {
  const { state, commands } = useApp();
  const adapterRef = useRef<GraphAdapter | null>(null);
  const contextMenuRef = useRef<HTMLDivElement | null>(null);
  const contextMenuReturnFocusRef = useRef<HTMLElement | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [editorTarget, setEditorTarget] = useState<EntityEditorTarget | null>(null);
  const [pluginManagerOpen, setPluginManagerOpen] = useState(false);
  const [shortcutSettingsOpen, setShortcutSettingsOpen] = useState(false);
  const { bindings, setBindings } = useShortcutBindings();
  const [contextMenu, setContextMenu] = useState<ContextMenuTarget | null>(null);
  const [linkMode, setLinkMode] = useState(false);
  const [linkSourceId, setLinkSourceId] = useState<string | null>(null);
  const [linkLabel, setLinkLabel] = useState("");
  const [paneWidths, setPaneWidths] = useState<PaneWidth>(() => readPaneWidths());
  const [paneOverrides, setPaneOverrides] = useState<PaneWidthOverrides>(() =>
    readPaneWidthOverrides(),
  );
  const [collapsedSections, setCollapsedSections] = useState<PaneSectionState>(() =>
    readPaneSections(),
  );
  const [visibility, setVisibility] = useState<PaneVisibility>(() => readPaneVisibility());
  const paneOverridesRef = useRef(paneOverrides);
  paneOverridesRef.current = paneOverrides;

  const setPaneWidth = useCallback((side: PaneSide, width: number) => {
    const clamped = clampPaneWidth(side, width);
    setPaneWidths((current) => ({ ...current, [side]: clamped }));
    setPaneOverrides((current) => ({ ...current, [side]: clamped }));
  }, []);

  const setPaneVisible = useCallback((side: PaneSide, visible: boolean) => {
    setVisibility((current) => setPaneVisibility(current, side, visible));
  }, []);

  const togglePane = useCallback((side: PaneSide) => {
    setVisibility((current) => togglePaneVisibility(current, side));
  }, []);

  const leftPaneVisible = visibility.left;
  const rightPaneVisible = visibility.right;

  // Storage writes live in effects; state updaters stay pure.
  useEffect(() => {
    writePaneWidths(paneOverrides);
  }, [paneOverrides]);

  // The stylesheet tokens follow the viewport; the resizer needs the same width.
  useEffect(() => {
    const syncResponsiveWidths = () => {
      const responsive = responsivePaneWidths();
      setPaneWidths((current) => {
        const next = {
          left: paneOverridesRef.current.left ?? responsive.left,
          right: paneOverridesRef.current.right ?? responsive.right,
        };
        return next.left === current.left && next.right === current.right ? current : next;
      });
    };
    window.addEventListener("resize", syncResponsiveWidths);
    return () => window.removeEventListener("resize", syncResponsiveWidths);
  }, []);

  useEffect(() => {
    writePaneSections(collapsedSections);
  }, [collapsedSections]);

  useEffect(() => {
    writePaneVisibility(visibility);
  }, [visibility]);

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {
      adapterRef.current?.resize();
    });
    return () => window.cancelAnimationFrame(frame);
  }, [visibility]);

  /** Applies a section change to the pane state. */
  const updatePaneSections = useCallback(
    (update: (current: PaneSectionState) => PaneSectionState) => {
      setCollapsedSections((current) => update(current));
    },
    [],
  );

  const togglePaneSection = useCallback(
    (id: PaneSectionId) => {
      updatePaneSections((current) => ({ ...current, [id]: !current[id] }));
    },
    [updatePaneSections],
  );

  /** Opens a pane and the section an action works in. */
  const showPaneSection = useCallback(
    (side: PaneSide, section: PaneSectionId) => {
      setPaneVisible(side, true);
      updatePaneSections((current) => revealPaneSection(current, section));
    },
    [setPaneVisible, updatePaneSections],
  );

  const workspaceStyle = useMemo(
    () =>
      ({
        "--panel-left-width":
          paneOverrides.left === undefined ? undefined : `${paneOverrides.left}px`,
        "--panel-right-width":
          paneOverrides.right === undefined ? undefined : `${paneOverrides.right}px`,
      }) as React.CSSProperties,
    [paneOverrides],
  );

  const selectedEntityId = state.selection.entityIds[0];
  const selectedEntity = useMemo(
    () => state.graph.entities.find((entity) => entity.id === selectedEntityId),
    [selectedEntityId, state.graph.entities],
  );
  const selectedTypeId = selectedEntity?.type;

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

  const closeContextMenu = useCallback((restoreFocus: boolean) => {
    const returnFocus = contextMenuReturnFocusRef.current;
    contextMenuReturnFocusRef.current = null;
    setContextMenu(null);
    if (restoreFocus && returnFocus?.isConnected === true) {
      returnFocus.focus();
    }
  }, []);

  /** Opens the same context menu from the keyboard, anchored to the selected node. */
  const openContextMenuFor = useCallback((entityId: string) => {
    const position = adapterRef.current?.nodePosition(entityId);
    if (position === undefined || position === null) {
      return;
    }
    const active = document.activeElement;
    contextMenuReturnFocusRef.current = active instanceof HTMLElement ? active : null;
    setContextMenu({ entityId, ...position });
  }, []);

  const openPointerContextMenu = useCallback((target: ContextMenuTarget) => {
    contextMenuReturnFocusRef.current = document.querySelector<HTMLElement>(".graph-canvas__surface");
    setContextMenu(target);
  }, []);

  useEffect(() => {
    if (contextMenu === null) {
      return;
    }
    contextMenuRef.current
      ?.querySelector<HTMLButtonElement>('[role="menuitem"]:not(:disabled)')
      ?.focus();
  }, [contextMenu]);

  useEffect(() => {
    if (contextMenu === null) {
      return;
    }
    const onPointerDown = (event: PointerEvent): void => {
      if (contextMenuRef.current?.contains(event.target as Node) === true) {
        return;
      }
      closeContextMenu(false);
    };
    window.addEventListener("pointerdown", onPointerDown);
    return () => window.removeEventListener("pointerdown", onPointerDown);
  }, [closeContextMenu, contextMenu]);

  const startLink = useCallback(() => {
    setLinkMode(true);
    setLinkSourceId(null);
    setLinkLabel("");
    commands.select([], []);
    commands.log({ severity: "info", message: "Link mode: pick the source entity" });
  }, [commands]);

  const cancelLink = useCallback(() => {
    setLinkMode(false);
    setLinkSourceId(null);
    setLinkLabel("");
  }, []);

  const pickLinkTarget = useCallback(
    (entityId: string) => {
      if (linkSourceId === null) {
        setLinkSourceId(entityId);
        commands.log({ severity: "info", message: "Link mode: pick the target entity" });
        return;
      }
      if (linkSourceId === entityId) {
        commands.log({ severity: "warning", message: "An entity cannot link to itself" });
        return;
      }
      const label = linkLabel.trim() === "" ? "linked to" : linkLabel.trim();
      void commands.addEdge(linkSourceId, entityId, label);
      cancelLink();
    },
    [cancelLink, commands, linkLabel, linkSourceId],
  );

  /** A graph click completes link mode: first click is source, second is target. */
  useEffect(() => {
    if (!linkMode) {
      return;
    }
    const entityId = state.selection.entityIds[0];
    if (entityId === undefined || entityId === linkSourceId) {
      return;
    }
    pickLinkTarget(entityId);
  }, [linkMode, linkSourceId, pickLinkTarget, state.selection.entityIds]);

  const deleteSelection = useCallback(() => {
    const entityId = state.selection.entityIds[0];
    const edgeId = state.selection.edgeIds[0];
    if (entityId !== undefined) {
      if (window.confirm("Delete this entity? Its incident edges and observations are removed too.")) {
        void commands.deleteEntity(entityId);
      }
      return;
    }
    if (edgeId !== undefined && window.confirm("Delete this link?")) {
      void commands.deleteEdge(edgeId);
    }
  }, [commands, state.selection]);

  const runTransform = useCallback(
    (transformId: string, entityId: string) => {
      void commands.startTransform(transformId, entityId);
    },
    [commands],
  );

  /** Run one transform, or every applicable transform one after another. */
  const runTransforms = useCallback(
    (all: boolean) => {
      if (selectedEntity === undefined) {
        return;
      }
      const candidates = applicableTransforms(state.plugins, selectedEntity.type).filter(
        (item) => item.missingSettings.length === 0 && item.plugin.enabled,
      );
      const queue = candidates.map((item) => item.transform.transform_id);
      const ordered = all ? queue : queue.slice(0, 1);
      const runNext = (index: number): void => {
        const transformId = ordered[index];
        if (transformId === undefined) {
          return;
        }
        void commands.startTransform(transformId, selectedEntity.id).then(() => {
          runNext(index + 1);
        });
      };
      runNext(0);
    },
    [commands, selectedEntity, state.plugins],
  );

  const createInvestigationWithPrompt = useCallback(() => {
    const title = window.prompt("Investigation title");
    if (title !== null && title.trim() !== "") {
      void commands.createInvestigation(title.trim());
    }
  }, [commands]);

  /** Shows the results filter, which lives in the right pane. */
  const openFilters = useCallback(() => {
    showPaneSection("right", "results");
  }, [showPaneSection]);

  const shortcutHandlers = useMemo<ShortcutHandlers>(
    () => ({
      newInvestigation: createInvestigationWithPrompt,
      openInvestigation: () => showPaneSection("left", "investigations"),
      addEntity: () => showPaneSection("left", "entities"),
      addLink: startLink,
      deleteSelection,
      runTransform: () => runTransforms(false),
      openFilters,
      toggleLogs: () => commands.toggleLogs(),
      toggleLeftPane: () => togglePane("left"),
      toggleRightPane: () => togglePane("right"),
      openSettings: () => setSettingsOpen(true),
      layoutGrid: () => commands.setLayout("grid"),
      layoutConcentric: () => commands.setLayout("concentric"),
      layoutBreadthfirst: () => commands.setLayout("breadthfirst"),
      undo: () => {
        if (state.history.running) {
          return;
        }
        void commands.undo();
      },
      redo: () => {
        if (state.history.running) {
          return;
        }
        void commands.redo();
      },
    }),
    [
      commands,
      createInvestigationWithPrompt,
      deleteSelection,
      openFilters,
      runTransforms,
      showPaneSection,
      startLink,
      state.history.running,
      togglePane,
    ],
  );

  useShortcuts(
    bindings,
    shortcutHandlers,
    !settingsOpen && !pluginManagerOpen && !shortcutSettingsOpen,
  );

  const investigationTitles = useMemo(
    () => new Map(state.investigations.map((item) => [item.id, item.title])),
    [state.investigations],
  );

  const menus = useMemo<MenuDefinition[]>(
    () => [
      {
        id: "file",
        label: "File",
        items: [
          {
            id: "file.new",
            label: "New investigation",
            shortcutLabel: formatBinding(bindings.newInvestigation),
            onSelect: createInvestigationWithPrompt,
          },
          {
            id: "file.open",
            label: "Open investigation",
            shortcutLabel: formatBinding(bindings.openInvestigation),
            onSelect: () => showPaneSection("left", "investigations"),
          },
          {
            id: "file.rename",
            label: "Rename investigation",
            disabled: state.activeInvestigationId === null,
            onSelect: () => {
              const id = state.activeInvestigationId;
              if (id === null) {
                return;
              }
              const current = investigationTitles.get(id) ?? "";
              const title = window.prompt("New title", current);
              if (title !== null && title.trim() !== "") {
                void commands.renameInvestigation(id, title.trim());
              }
            },
          },
          {
            id: "file.delete",
            label: "Delete investigation",
            disabled: state.activeInvestigationId === null,
            separatorBefore: true,
            onSelect: () => {
              const id = state.activeInvestigationId;
              if (id === null) {
                return;
              }
              const title = investigationTitles.get(id) ?? "this investigation";
              if (window.confirm(`Delete investigation "${title}" and its whole graph?`)) {
                void commands.deleteInvestigation(id);
              }
            },
          },
          {
            id: "file.refresh",
            label: "Refresh graph",
            disabled: state.activeInvestigationId === null,
            separatorBefore: true,
            onSelect: () => void commands.refreshGraph(),
          },
        ],
      },
      {
        id: "edit",
        label: "Edit",
        items: [
          {
            id: "edit.undo",
            label: "Undo",
            shortcutLabel: formatBinding(bindings.undo),
            ariaKeyShortcuts: ariaKeyShortcuts(bindings.undo),
            disabled: state.history.running || !canUndo(state.history),
            onSelect: () => void commands.undo(),
          },
          {
            id: "edit.redo",
            label: "Redo",
            shortcutLabel: formatBinding(bindings.redo),
            ariaKeyShortcuts: ariaKeyShortcuts(bindings.redo),
            disabled: state.history.running || !canRedo(state.history),
            onSelect: () => void commands.redo(),
          },
          {
            id: "edit.addEntity",
            label: "Add entity",
            shortcutLabel: formatBinding(bindings.addEntity),
            separatorBefore: true,
            onSelect: () => showPaneSection("left", "entities"),
          },
          {
            id: "edit.addLink",
            label: "Add link",
            shortcutLabel: formatBinding(bindings.addLink),
            onSelect: startLink,
          },
          {
            id: "edit.delete",
            label: "Delete selection",
            shortcutLabel: formatBinding(bindings.deleteSelection),
            disabled: state.selection.entityIds.length === 0 && state.selection.edgeIds.length === 0,
            onSelect: deleteSelection,
          },
          {
            id: "edit.clearSelection",
            label: "Clear selection",
            disabled: state.selection.entityIds.length === 0 && state.selection.edgeIds.length === 0,
            separatorBefore: true,
            onSelect: () => commands.select([], []),
          },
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
            checkRole: "menuitemradio",
            checked: state.layout === "grid",
            shortcutLabel: formatBinding(bindings.layoutGrid),
            separatorBefore: true,
            onSelect: () => commands.setLayout("grid"),
          },
          {
            id: "view.layoutConcentric",
            label: "Layout: Concentric",
            checkRole: "menuitemradio",
            checked: state.layout === "concentric",
            shortcutLabel: formatBinding(bindings.layoutConcentric),
            onSelect: () => commands.setLayout("concentric"),
          },
          {
            id: "view.layoutBfs",
            label: "Layout: Breadth-first",
            checkRole: "menuitemradio",
            checked: state.layout === "breadthfirst",
            shortcutLabel: formatBinding(bindings.layoutBreadthfirst),
            onSelect: () => commands.setLayout("breadthfirst"),
          },
          {
            id: "view.leftPane",
            label: "Toggle left panel",
            checkRole: "menuitemcheckbox",
            checked: visibility.left,
            shortcutLabel: formatBinding(bindings.toggleLeftPane),
            separatorBefore: true,
            onSelect: () => togglePane("left"),
          },
          {
            id: "view.rightPane",
            label: "Toggle right panel",
            checkRole: "menuitemcheckbox",
            checked: visibility.right,
            shortcutLabel: formatBinding(bindings.toggleRightPane),
            onSelect: () => togglePane("right"),
          },
          {
            id: "view.logs",
            label: "Toggle logs",
            checkRole: "menuitemcheckbox",
            checked: state.panels.logs,
            shortcutLabel: formatBinding(bindings.toggleLogs),
            onSelect: () => commands.toggleLogs(),
          },
        ],
      },
      {
        id: "transform",
        label: "Transform",
        items: [
          {
            id: "transform.run",
            label: "Run transform",
            disabled: selectedEntity === undefined,
            shortcutLabel: formatBinding(bindings.runTransform),
            onSelect: () => runTransforms(false),
          },
          {
            id: "transform.runAll",
            label: "Run all applicable",
            disabled: selectedEntity === undefined,
            onSelect: () => runTransforms(true),
          },
          {
            id: "transform.settings",
            label: "Settings",
            separatorBefore: true,
            onSelect: () => setSettingsOpen(true),
          },
        ],
      },
      {
        id: "tools",
        label: "Tools",
        items: [
          {
            id: "tools.manager",
            label: "Plugin manager",
            onSelect: () => setPluginManagerOpen(true),
          },
          {
            id: "tools.refresh",
            label: "Refresh plugin registry",
            onSelect: () => void commands.refreshPlugins(),
          },
          {
            id: "tools.settings",
            label: "Plugin settings",
            shortcutLabel: formatBinding(bindings.openSettings),
            onSelect: () => setSettingsOpen(true),
          },
          {
            id: "tools.shortcuts",
            label: "Shortcut settings",
            separatorBefore: true,
            onSelect: () => setShortcutSettingsOpen(true),
          },
        ],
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
          {
            id: "help.plugins",
            label: "Plugin registry",
            onSelect: () =>
              commands.log({
                severity: "info",
                message: `Plugin registry holds ${state.plugins.length} plugin folders.`,
              }),
          },
        ],
      },
    ],
    [
      bindings,
      commands,
      createInvestigationWithPrompt,
      deleteSelection,
      graphCommand,
      investigationTitles,
      runTransforms,
      selectedEntity,
      showPaneSection,
      startLink,
      state.activeInvestigationId,
      state.history,
      state.layout,
      state.panels.logs,
      state.plugins.length,
      state.selection,
      togglePane,
      visibility.left,
      visibility.right,
    ],
  );

  const toolbarActions = useMemo<ToolbarAction[]>(
    () => [
      {
        id: "addEntity",
        group: "edit",
        label: "Add entity",
        icon: TOOLBAR_ICONS.addEntity,
        onSelect: () => showPaneSection("left", "entities"),
      },
      {
        id: "addLink",
        group: "edit",
        label: "Add link",
        icon: TOOLBAR_ICONS.addLink,
        onSelect: startLink,
      },
      {
        id: "delete",
        group: "edit",
        label: "Delete selection",
        icon: TOOLBAR_ICONS.delete,
        disabled: state.selection.entityIds.length === 0 && state.selection.edgeIds.length === 0,
        onSelect: deleteSelection,
      },
      {
        id: "zoomIn",
        group: "view",
        label: "Zoom in",
        icon: TOOLBAR_ICONS.zoomIn,
        onSelect: () => graphCommand("zoomIn"),
      },
      {
        id: "zoomOut",
        group: "view",
        label: "Zoom out",
        icon: TOOLBAR_ICONS.zoomOut,
        onSelect: () => graphCommand("zoomOut"),
      },
      {
        id: "fit",
        group: "view",
        label: "Fit graph",
        icon: TOOLBAR_ICONS.fit,
        onSelect: () => graphCommand("fit"),
      },
      {
        id: "layout",
        group: "view",
        label: `Layout: ${state.layout}`,
        icon: TOOLBAR_ICONS.layout,
        onSelect: () => {
          const order: LayoutName[] = ["grid", "concentric", "breadthfirst"];
          const next = order[(order.indexOf(state.layout) + 1) % order.length];
          commands.setLayout(next ?? "grid");
        },
      },
      {
        id: "filter",
        group: "view",
        label: "Clear filter",
        icon: TOOLBAR_ICONS.filter,
        disabled: state.filter.typeId === null && state.filter.text === "",
        onSelect: () => commands.setFilter(null, ""),
      },
      {
        id: "logs",
        group: "workspace",
        label: "Logs",
        icon: TOOLBAR_ICONS.logs,
        pressed: state.panels.logs,
        onSelect: () => commands.toggleLogs(),
      },
      {
        id: "settings",
        group: "workspace",
        label: "Settings",
        icon: TOOLBAR_ICONS.settings,
        onSelect: () => setSettingsOpen(true),
      },
    ],
    [commands, deleteSelection, graphCommand, showPaneSection, startLink, state.filter, state.layout, state.panels.logs, state.selection],
  );

  const filterActive = state.filter.typeId !== null || state.filter.text.trim() !== "";
  const visibleEntities = useMemo(() => {
    const text = state.filter.text.trim().toLowerCase();
    return state.graph.entities.filter((entity) => {
      if (state.filter.typeId !== null && entity.type !== state.filter.typeId) {
        return false;
      }
      if (text === "") {
        return true;
      }
      return entity.value.toLowerCase().includes(text) || entity.type.toLowerCase().includes(text);
    });
  }, [state.filter, state.graph.entities]);

  const contextTransforms = useMemo(() => {
    const contextEntity = state.graph.entities.find((entity) => entity.id === contextMenu?.entityId);
    return applicableTransforms(state.plugins, contextEntity?.type ?? selectedTypeId);
  }, [contextMenu?.entityId, selectedTypeId, state.graph.entities, state.plugins]);

  const openInvestigation = useCallback(
    (id: string) => {
      showPaneSection("left", "investigations");
      void commands.openInvestigation(id);
    },
    [commands, showPaneSection],
  );
  const createInvestigation = useCallback((title: string) => void commands.createInvestigation(title), [commands]);
  const renameInvestigation = useCallback(
    (id: string, title: string) => void commands.renameInvestigation(id, title),
    [commands],
  );
  const deleteInvestigation = useCallback((id: string) => void commands.deleteInvestigation(id), [commands]);
  const deleteSelectedEntity = useCallback(
    (id: string) => {
      if (window.confirm("Delete this entity? Its incident edges and observations are removed too.")) {
        void commands.deleteEntity(id);
      }
    },
    [commands],
  );
  const selectEntity = useCallback((id: string) => commands.select([id], []), [commands]);

  return (
    <div className="shell">
      <MenuBar menus={menus} />
      <Toolbar actions={toolbarActions} />
      {state.transformError === null ? null : (
        <div className="transform-failure" role="alert">
          <span className="transform-failure__label">Transform could not run</span>
          <span className="transform-failure__text">
            {state.transformError.label}: {state.transformError.message}
          </span>
          <button type="button" className="button" onClick={commands.clearTransformError}>
            Dismiss
          </button>
        </div>
      )}
      <div className="shell__workspace" style={workspaceStyle}>
        <aside
          className="shell__side shell__side--left"
          id="shell-left-pane"
          aria-label="Left panels"
          hidden={!visibility.left}
        >
          <CollapsiblePaneSection
            id="investigations"
            title="Investigations"
            collapsed={collapsedSections.investigations}
            onToggle={togglePaneSection}
          >
            <InvestigationPicker
              investigations={state.investigations}
              activeId={state.activeInvestigationId}
              onOpen={openInvestigation}
              onCreate={createInvestigation}
              onRename={renameInvestigation}
              onDelete={deleteInvestigation}
            />
          </CollapsiblePaneSection>
          <CollapsiblePaneSection
            id="entities"
            title="Entities"
            collapsed={collapsedSections.entities}
            onToggle={togglePaneSection}
          >
            <EntityPalette entityTypes={state.entityTypes} />
          </CollapsiblePaneSection>
        </aside>

        {visibility.left ? (
          <PaneResizer
            side="left"
            width={paneWidths.left}
            onWidthChange={(width) => setPaneWidth("left", width)}
          />
        ) : null}

        <main className="shell__main">
          {linkMode ? (
            <div className="link-bar">
              <label className="field">
                Link label
                <input
                  type="text"
                  value={linkLabel}
                  placeholder="resolved to"
                  onChange={(event) => setLinkLabel(event.target.value)}
                />
              </label>
              <span className="link-bar__hint" role="status">
                {linkSourceId === null ? "Pick the source entity" : "Pick the target entity"}
              </span>
              <button type="button" className="button" onClick={cancelLink}>
                Cancel
              </button>
            </div>
          ) : null}

          <div className="shell__graph">
            <GraphCanvas
              adapterRef={adapterRef}
              onContextMenu={openPointerContextMenu}
              onRequestContextMenu={openContextMenuFor}
            />

            <button
              type="button"
              className="pane-toggle pane-toggle--left"
              aria-expanded={leftPaneVisible}
              aria-controls="shell-left-pane"
              aria-label={leftPaneVisible ? "Collapse left panel" : "Show left panel"}
              title={leftPaneVisible ? "Collapse left panel" : "Show left panel"}
              onClick={() => togglePane("left")}
            >
              {leftPaneVisible ? (
                <PanelLeftClose aria-hidden="true" />
              ) : (
                <PanelLeftOpen aria-hidden="true" />
              )}
            </button>

            <button
              type="button"
              className="pane-toggle pane-toggle--right"
              aria-expanded={rightPaneVisible}
              aria-controls="shell-right-pane"
              aria-label={rightPaneVisible ? "Collapse right panel" : "Show right panel"}
              title={rightPaneVisible ? "Collapse right panel" : "Show right panel"}
              onClick={() => togglePane("right")}
            >
              {rightPaneVisible ? (
                <PanelRightClose aria-hidden="true" />
              ) : (
                <PanelRightOpen aria-hidden="true" />
              )}
            </button>
          </div>

          <div className="graph-controls" role="group" aria-label="Graph view controls">
            <button
              type="button"
              className="graph-controls__button"
              aria-label="Zoom in"
              title="Zoom in"
              onClick={() => graphCommand("zoomIn")}
            >
              {TOOLBAR_ICONS.zoomIn}
            </button>
            <button
              type="button"
              className="graph-controls__button"
              aria-label="Zoom out"
              title="Zoom out"
              onClick={() => graphCommand("zoomOut")}
            >
              {TOOLBAR_ICONS.zoomOut}
            </button>
            <button
              type="button"
              className="graph-controls__button"
              aria-label="Fit graph to view"
              title="Fit graph"
              onClick={() => graphCommand("fit")}
            >
              {TOOLBAR_ICONS.fit}
            </button>
          </div>

          {contextMenu !== null ? (
            <div
              className="context-menu"
              role="menu"
              aria-label="Entity actions"
              ref={contextMenuRef}
              tabIndex={-1}
              style={{ left: `${contextMenu.clientX}px`, top: `${contextMenu.clientY}px` }}
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  event.preventDefault();
                  closeContextMenu(true);
                  return;
                }
                if (
                  event.key === "ArrowDown" ||
                  event.key === "ArrowUp" ||
                  event.key === "Home" ||
                  event.key === "End"
                ) {
                  event.preventDefault();
                  moveContextMenuFocus(event.currentTarget, event.key);
                }
              }}
            >
              {contextTransforms.length === 0 ? (
                <p className="context-menu__empty" role="none">
                  No transforms available.
                </p>
              ) : (
                contextTransforms.map(({ plugin, transform, missingSettings }) => (
                  <button
                    type="button"
                    role="menuitem"
                    key={`${plugin.id}.${transform.transform_id}`}
                    className="context-menu__item"
                    disabled={missingSettings.length > 0 || plugin.enabled === false}
                    onClick={() => {
                      setContextMenu(null);
                      runTransform(transform.transform_id, contextMenu.entityId);
                    }}
                  >
                    {transform.label}
                    {missingSettings.length > 0 ? " (needs key)" : ""}
                  </button>
                ))
              )}
              <button
                type="button"
                role="menuitem"
                className="context-menu__item"
                onClick={() => {
                  setLinkMode(true);
                  setLinkSourceId(contextMenu.entityId);
                  setContextMenu(null);
                  commands.log({ severity: "info", message: "Link mode: pick a target entity" });
                }}
              >
                Link from here
              </button>
              <button
                type="button"
                role="menuitem"
                className="context-menu__item"
                onClick={() => {
                  const id = contextMenu.entityId;
                  setContextMenu(null);
                  if (window.confirm("Delete this entity and its incident edges?")) {
                    void commands.deleteEntity(id);
                  }
                }}
              >
                Delete entity
              </button>
            </div>
          ) : null}
        </main>

        {visibility.right ? (
          <PaneResizer
            side="right"
            width={paneWidths.right}
            onWidthChange={(width) => setPaneWidth("right", width)}
          />
        ) : null}

        <aside
          className="shell__side shell__side--right"
          id="shell-right-pane"
          aria-label="Right panels"
          hidden={!visibility.right}
        >
          <CollapsiblePaneSection
            id="inspector"
            title="Inspector"
            collapsed={collapsedSections.inspector}
            onToggle={togglePaneSection}
          >
            <Inspector
              entity={selectedEntity}
              observations={state.graph.observations}
              runs={state.runs}
              edges={state.graph.edges}
              onEdit={(id) => {
                const entity = state.graph.entities.find((item) => item.id === id);
                if (entity !== undefined) {
                  setEditorTarget({ mode: "edit", entity });
                }
              }}
              onDelete={deleteSelectedEntity}
            />
          </CollapsiblePaneSection>
          <CollapsiblePaneSection
            id="transforms"
            title="Transforms"
            collapsed={collapsedSections.transforms}
            onToggle={togglePaneSection}
          >
            <div className="panel__body">
              <TransformMenu
                plugins={state.plugins}
                entityTypeId={selectedTypeId}
                entityId={selectedEntityId}
                onRun={runTransform}
                onOpenSettings={() => setSettingsOpen(true)}
                disabled={state.activeInvestigationId === null}
              />
            </div>
          </CollapsiblePaneSection>
          <CollapsiblePaneSection
            id="runs"
            title="Runs"
            collapsed={collapsedSections.runs}
            onToggle={togglePaneSection}
          >
            <div className="panel__body">
              <RunStatus runs={state.runs} />
            </div>
          </CollapsiblePaneSection>
          <CollapsiblePaneSection
            id="results"
            title="Results"
            collapsed={collapsedSections.results}
            onToggle={togglePaneSection}
          >
            <div className="panel__body">
              <label className="field">
                Filter by type
                <select
                  value={state.filter.typeId ?? ""}
                  onChange={(event) =>
                    commands.setFilter(
                      event.target.value === "" ? null : event.target.value,
                      state.filter.text,
                    )
                  }
                >
                  <option value="">All types</option>
                  {state.entityTypes.map((type) => (
                    <option key={type.type_id} value={type.type_id}>
                      {type.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                Filter by text
                <input
                  type="search"
                  value={state.filter.text}
                  placeholder="Value or type"
                  onChange={(event) => commands.setFilter(state.filter.typeId, event.target.value)}
                />
              </label>
              <ol className="results">
                {visibleEntities.map((entity) => (
                  <li key={entity.id}>
                    <button
                      type="button"
                      className="results__item"
                      aria-current={entity.id === selectedEntityId}
                      onClick={() => selectEntity(entity.id)}
                    >
                      <span className="results__type">{entity.type}</span>
                      <span className="results__value">{entity.value}</span>
                    </button>
                  </li>
                ))}
              </ol>
              {visibleEntities.length === 0 ? (
                <p className="panel__empty">
                  {filterActive
                    ? "No entities match the current filters."
                    : "No entities yet. Add one from the palette."}
                </p>
              ) : null}
            </div>
          </CollapsiblePaneSection>
        </aside>
      </div>

      {editorTarget === null ? null : (
        <EntityEditorDialog
          target={editorTarget}
          onClose={() => setEditorTarget(null)}
          onCreated={() => setEditorTarget(null)}
          onUpdated={() => setEditorTarget(null)}
        />
      )}

      {state.panels.logs ? <LogDrawer logs={state.logs} onClear={commands.clearLogs} /> : null}
      <StatusBar state={state} onToggleLogs={() => commands.toggleLogs()} />

      <SettingsDialog
        open={settingsOpen}
        plugins={state.plugins}
        settings={state.settings.items}
        available={state.settings.available}
        error={state.settings.error}
        onClose={() => setSettingsOpen(false)}
        onPut={(id, value) => commands.putSetting(id, value)}
        onDelete={(id) => void commands.deleteSetting(id)}
        onRefresh={() => void commands.refreshSettings()}
      />

      <PluginManager
        open={pluginManagerOpen}
        plugins={state.plugins}
        onClose={() => setPluginManagerOpen(false)}
        onRefresh={() => void commands.refreshPlugins()}
      />

      {shortcutSettingsOpen ? (
        <ShortcutSettingsDialog
          bindings={bindings}
          onSave={(next) => {
            setBindings(next);
          }}
          onClose={() => setShortcutSettingsOpen(false)}
        />
      ) : null}
    </div>
  );
}
