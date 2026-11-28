import { useEffect, useRef, useState } from "react";

export type MenuItem = {
  id: string;
  label: string;
  disabled?: boolean;
  checked?: boolean;
  separatorBefore?: boolean;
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
 * Keyboard-accessible menu bar: arrow keys move, Enter activates, Escape closes.
 */
export function MenuBar({ menus }: MenuBarProps): React.ReactElement {
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const barRef = useRef<HTMLDivElement | null>(null);
  const buttonRefs = useRef(new Map<string, HTMLButtonElement>());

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
    const firstEnabled = menu.items.findIndex((item) => item.disabled !== true);
    const button = buttonRefs.current.get(openMenuId);
    button?.focus();
    setActiveIndex(firstEnabled < 0 ? 0 : firstEnabled);
  }, [openMenuId, menus]);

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

  const openMenu = (menu: MenuDefinition, index: number): void => {
    setOpenMenuId(menu.id);
    const firstEnabled = menu.items.findIndex((item) => item.disabled !== true);
    setActiveIndex(firstEnabled < 0 ? 0 : firstEnabled);
    void index;
  };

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

  const activate = (item: MenuItem): void => {
    if (item.disabled === true) {
      return;
    }
    setOpenMenuId(null);
    item.onSelect?.();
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
                  buttonRefs.current.delete(menu.id);
                } else {
                  buttonRefs.current.set(menu.id, node);
                }
              }}
              onClick={() => (open ? setOpenMenuId(null) : openMenu(menu, 0))}
              onKeyDown={(event) => {
                if (event.key === "ArrowDown" || event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  openMenu(menu, 0);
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
                    setOpenMenuId(null);
                    buttonRefs.current.get(menu.id)?.focus();
                  } else if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    const item = menu.items[activeIndex];
                    if (item !== undefined) {
                      activate(item);
                    }
                  }
                }}
              >
                {menu.items.map((item, index) =>
                  item.separatorBefore === true ? (
                    <hr className="menu-bar__separator" key={`${item.id}-separator`} />
                  ) : (
                    <button
                      type="button"
                      role="menuitem"
                      key={item.id}
                      className="menu-bar__item"
                      disabled={item.disabled === true}
                      aria-checked={item.checked === undefined ? undefined : item.checked}
                      tabIndex={index === activeIndex ? 0 : -1}
                      onClick={() => activate(item)}
                      onMouseEnter={() => setActiveIndex(index)}
                    >
                      <span className="menu-bar__check" aria-hidden="true">
                        {item.checked === true ? "✓" : ""}
                      </span>
                      {item.label}
                    </button>
                  ),
                )}
              </div>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
