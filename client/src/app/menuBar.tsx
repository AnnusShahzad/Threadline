import { Fragment, useEffect, useRef, useState } from "react";
import { ariaKeyShortcutsFromLabel } from "../shortcuts/keys";

export type MenuItem = {
  id: string;
  label: string;
  disabled?: boolean;
  /** Marks a checkable item; the role becomes menuitemcheckbox or menuitemradio. */
  checkRole?: "menuitemcheckbox" | "menuitemradio";
  checked?: boolean;
  separatorBefore?: boolean;
  /** Visible shortcut hint, for example "Ctrl+N". */
  shortcutLabel?: string;
  /** ARIA key token, for example "Control+N". */
  ariaKeyShortcuts?: string;
  onSelect?(): void;
};

export type MenuDefinition = {
  id: string;
  label: string;
  items: MenuItem[];
};

export type MenuBarProps = {
  menus: MenuDefinition[];
};

/**
 * Keyboard-accessible menu bar: arrows move, Enter activates, Escape closes.
 */
export function MenuBar({ menus }: MenuBarProps): React.ReactElement {
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const barRef = useRef<HTMLDivElement | null>(null);
  const triggerRefs = useRef(new Map<string, HTMLButtonElement>());
  const itemRefs = useRef(new Map<string, HTMLButtonElement>());

  const openMenu = (menu: MenuDefinition): void => {
    const firstEnabled = menu.items.findIndex((item) => item.disabled !== true);
    setActiveIndex(firstEnabled < 0 ? 0 : firstEnabled);
    setOpenMenuId(menu.id);
  };

  useEffect(() => {
    if (openMenuId === null) {
      return;
    }
    const menu = menus.find((item) => item.id === openMenuId);
    if (menu === undefined) {
      return;
    }
    const enabled = menu.items.filter((item) => item.disabled !== true);
    if (enabled.length === 0) {
      return;
    }
    const item = menu.items[activeIndex];
    if (item !== undefined) {
      itemRefs.current.get(item.id)?.focus();
    }
  }, [activeIndex, menus, openMenuId]);

  useEffect(() => {
    if (openMenuId === null) {
      return;
    }
    const onPointerDown = (event: PointerEvent): void => {
      if (barRef.current?.contains(event.target as Node) === true) {
        return;
      }
      setOpenMenuId(null);
    };
    window.addEventListener("pointerdown", onPointerDown);
    return () => window.removeEventListener("pointerdown", onPointerDown);
  }, [openMenuId]);

  const move = (delta: number): void => {
    const menu = menus.find((item) => item.id === openMenuId);
    if (menu === undefined || menu.items.length === 0) {
      return;
    }
    let next = activeIndex;
    for (let step = 0; step < menu.items.length; step += 1) {
      next = (next + delta + menu.items.length) % menu.items.length;
      if (menu.items[next]?.disabled !== true) {
        break;
      }
    }
    setActiveIndex(next);
  };

  const moveToMenu = (delta: number): void => {
    const currentIndex = menus.findIndex((item) => item.id === openMenuId);
    if (currentIndex < 0) {
      return;
    }
    const nextIndex = (currentIndex + delta + menus.length) % menus.length;
    const next = menus[nextIndex];
    if (next === undefined) {
      return;
    }
    openMenu(next);
    triggerRefs.current.get(next.id)?.focus();
  };

  const activate = (item: MenuItem): void => {
    if (item.disabled === true) {
      return;
    }
    const id = openMenuId;
    setOpenMenuId(null);
    if (id !== null) {
      triggerRefs.current.get(id)?.focus();
    }
    item.onSelect?.();
  };

  const close = (): void => {
    const id = openMenuId;
    setOpenMenuId(null);
    if (id !== null) {
      triggerRefs.current.get(id)?.focus();
    }
  };

  return (
    <div className="menu-bar" ref={barRef} role="menubar" aria-label="Application menu">
      {menus.map((menu) => {
        const open = openMenuId === menu.id;
        return (
          <div className="menu-bar__group" key={menu.id}>
            <button
              type="button"
              className="menu-bar__trigger"
              role="menuitem"
              aria-haspopup="menu"
              aria-expanded={open}
              ref={(node) => {
                if (node === null) {
                  triggerRefs.current.delete(menu.id);
                } else {
                  triggerRefs.current.set(menu.id, node);
                }
              }}
              onClick={() => (open ? close() : openMenu(menu))}
              onKeyDown={(event) => {
                if (event.key === "ArrowDown" || event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  openMenu(menu);
                } else if (event.key === "ArrowUp") {
                  event.preventDefault();
                  const lastEnabled = menu.items.map((item) => item.disabled !== true).lastIndexOf(true);
                  setActiveIndex(lastEnabled < 0 ? 0 : lastEnabled);
                  setOpenMenuId(menu.id);
                } else if (event.key === "Escape" && open) {
                  event.preventDefault();
                  close();
                } else if (event.key === "ArrowRight" && open) {
                  event.preventDefault();
                  moveToMenu(1);
                } else if (event.key === "ArrowLeft" && open) {
                  event.preventDefault();
                  moveToMenu(-1);
                }
              }}
            >
              {menu.label}
            </button>
            {open ? (
              <div
                className="menu-bar__menu"
                role="menu"
                aria-label={menu.label}
                onKeyDown={(event) => {
                  if (event.key === "ArrowDown") {
                    event.preventDefault();
                    move(1);
                  } else if (event.key === "ArrowUp") {
                    event.preventDefault();
                    move(-1);
                  } else if (event.key === "Escape") {
                    event.preventDefault();
                    close();
                  } else if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    const item = menu.items[activeIndex];
                    if (item !== undefined) {
                      activate(item);
                    }
                  } else if (event.key === "ArrowRight") {
                    event.preventDefault();
                    moveToMenu(1);
                  } else if (event.key === "ArrowLeft") {
                    event.preventDefault();
                    moveToMenu(-1);
                  } else if (event.key === "Home") {
                    event.preventDefault();
                    const firstEnabled = menu.items.findIndex((item) => item.disabled !== true);
                    setActiveIndex(firstEnabled < 0 ? 0 : firstEnabled);
                  } else if (event.key === "End") {
                    event.preventDefault();
                    const lastEnabled = menu.items.map((item) => item.disabled !== true).lastIndexOf(true);
                    setActiveIndex(lastEnabled < 0 ? 0 : lastEnabled);
                  }
                }}
              >
                {menu.items.map((item, index) => (
                  <Fragment key={item.id}>
                    {item.separatorBefore === true ? (
                      <hr className="menu-bar__separator" />
                    ) : null}
                    <button
                      type="button"
                      role={item.checkRole ?? "menuitem"}
                      className="menu-bar__item"
                      disabled={item.disabled === true}
                      aria-checked={
                        item.checkRole === undefined ? undefined : (item.checked ?? false)
                      }
                      aria-keyshortcuts={
                        item.ariaKeyShortcuts ??
                        (item.shortcutLabel === undefined
                          ? undefined
                          : ariaKeyShortcutsFromLabel(item.shortcutLabel))
                      }
                      tabIndex={index === activeIndex ? 0 : -1}
                      ref={(node) => {
                        if (node === null) {
                          itemRefs.current.delete(item.id);
                        } else {
                          itemRefs.current.set(item.id, node);
                        }
                      }}
                      onClick={() => activate(item)}
                      onMouseEnter={() => setActiveIndex(index)}
                    >
                      <span className="menu-bar__check" aria-hidden="true">
                        {item.checked === true ? "✓" : ""}
                      </span>
                      {item.label}
                      {item.shortcutLabel === undefined ? null : (
                        <span className="menu-bar__shortcut">{item.shortcutLabel}</span>
                      )}
                    </button>
                  </Fragment>
                ))}
              </div>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
