import {
  CirclePlus,
  Eraser,
  Filter,
  LayoutGrid,
  Link2,
  Maximize,
  ScrollText,
  Settings,
  Trash2,
  ZoomIn,
  ZoomOut,
} from "lucide-react";

export type ToolbarAction = {
  id: string;
  label: string;
  icon: React.ReactElement;
  disabled?: boolean;
  onSelect(): void;
};

export type ToolbarProps = {
  actions: ToolbarAction[];
};

export function Toolbar({ actions }: ToolbarProps): React.ReactElement {
  return (
    <div className="toolbar" role="toolbar" aria-label="Graph tools">
      {actions.map((action) => (
        <button
          type="button"
          key={action.id}
          className="toolbar__button"
          title={action.label}
          aria-label={action.label}
          disabled={action.disabled === true}
          onClick={action.onSelect}
        >
          {action.icon}
        </button>
      ))}
    </div>
  );
}

export const TOOLBAR_ICONS = {
  addEntity: <CirclePlus size={17} aria-hidden="true" />,
  addLink: <Link2 size={17} aria-hidden="true" />,
  delete: <Trash2 size={17} aria-hidden="true" />,
  zoomIn: <ZoomIn size={17} aria-hidden="true" />,
  zoomOut: <ZoomOut size={17} aria-hidden="true" />,
  fit: <Maximize size={17} aria-hidden="true" />,
  layout: <LayoutGrid size={17} aria-hidden="true" />,
  filter: <Filter size={17} aria-hidden="true" />,
  logs: <ScrollText size={17} aria-hidden="true" />,
  settings: <Settings size={17} aria-hidden="true" />,
  clear: <Eraser size={17} aria-hidden="true" />,
};
