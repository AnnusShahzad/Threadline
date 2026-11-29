import { useEffect, useRef, type ReactNode } from "react";
import { X } from "lucide-react";

const FOCUSABLE =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export type DialogProps = {
  title: string;
  onClose(): void;
  children: ReactNode;
  footer?: ReactNode;
  banner?: ReactNode;
};

/** Modal dialog with focus containment, initial focus, and Escape to close. */
export function Dialog({ title, onClose, children, footer, banner }: DialogProps): React.ReactElement {
  const panelRef = useRef<HTMLDivElement | null>(null);
  const onCloseRef = useRef(onClose);
  const didFocusInitialControl = useRef(false);
  const titleId = `dialog-${title.toLowerCase().replace(/[^a-z]+/g, "-")}`;
  onCloseRef.current = onClose;

  useEffect(() => {
    if (didFocusInitialControl.current) {
      return;
    }
    didFocusInitialControl.current = true;
    panelRef.current?.querySelector<HTMLElement>(FOCUSABLE)?.focus();
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab") {
        return;
      }
      const panel = panelRef.current;
      if (panel === null) {
        return;
      }
      const focusable = [...panel.querySelectorAll<HTMLElement>(FOCUSABLE)];
      if (focusable.length === 0) {
        return;
      }
      const firstItem = focusable[0];
      const lastItem = focusable[focusable.length - 1];
      if (firstItem === undefined || lastItem === undefined) {
        return;
      }
      if (event.shiftKey && document.activeElement === firstItem) {
        event.preventDefault();
        lastItem.focus();
      } else if (!event.shiftKey && document.activeElement === lastItem) {
        event.preventDefault();
        firstItem.focus();
      }
    };

    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <div className="dialog-backdrop" role="presentation" onClick={onClose}>
      <div
        className="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        ref={panelRef}
        onClick={(event) => event.stopPropagation()}
      >
        <header className="dialog__header">
          <h2 id={titleId} className="dialog__title">
            {title}
          </h2>
          <button
            type="button"
            className="dialog__close"
            onClick={onClose}
            aria-label={`Close ${title.toLowerCase()}`}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </header>
        {banner}
        <div className="dialog__body">{children}</div>
        {footer === undefined ? null : <footer className="dialog__footer">{footer}</footer>}
      </div>
    </div>
  );
}
