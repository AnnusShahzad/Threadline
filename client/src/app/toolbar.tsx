import { Fragment } from "react";
import {
  CirclePlus,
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
import { ariaPressedOf, type ToolbarAction } from "./toolbarA11y";

export type { ToolbarAction } from "./toolbarA11y";

export type ToolbarProps = {
  actions: ToolbarAction[];
};

export function Toolbar({ actions }: ToolbarProps): React.ReactElement {
  return (
    <div className="toolbar" role="toolbar" aria-label="Graph tools">
      {actions.map((action, index) => {
        const previous = actions[index - 1];
        const separated =
          previous !== undefined &&
          previous.group !== undefined &&
          previous.group !== action.group;
        return (
          <Fragment key={action.id}>
            {separated ? <span className="toolbar__separator" aria-hidden="true" /> : null}
            <button
              type="button"
              className="toolbar__button"
              title={action.label}
              aria-label={action.label}
              aria-pressed={ariaPressedOf(action)}
              disabled={action.disabled === true}
              onClick={action.onSelect}
            >
              {action.icon}
            </button>
          </Fragment>
        );
      })}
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
};
