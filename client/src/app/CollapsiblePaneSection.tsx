import { ChevronRight } from "lucide-react";
import type { PaneSectionId } from "./paneLayout";

export type CollapsiblePaneSectionProps = {
  id: PaneSectionId;
  title: string;
  collapsed: boolean;
  onToggle(id: PaneSectionId): void;
  children: React.ReactNode;
};

/**
 * Disclosure header for one analyst panel section.
 *
 * The body stays mounted while collapsed so panel state (search text, open
 * rows, filters) survives a collapse.
 */
export function CollapsiblePaneSection({
  id,
  title,
  collapsed,
  onToggle,
  children,
}: CollapsiblePaneSectionProps): React.ReactElement {
  const headingId = `pane-section-${id}-heading`;
  const panelId = `pane-section-${id}-panel`;

  return (
    <section className="pane-section" aria-labelledby={headingId}>
      <h2 className="pane-section__heading" id={headingId}>
        <button
          type="button"
          className="pane-section__toggle"
          aria-expanded={!collapsed}
          aria-controls={panelId}
          onClick={() => onToggle(id)}
        >
          <ChevronRight className="pane-section__chevron" aria-hidden="true" />
          <span className="pane-section__title">{title}</span>
        </button>
      </h2>
      <div className="pane-section__body" id={panelId} hidden={collapsed}>
        {children}
      </div>
    </section>
  );
}
