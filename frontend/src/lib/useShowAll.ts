import { useEffect, useRef, useState } from "react";

/**
 * A long list shows its first items, and the rest on a click. The button is gone then, so the
 * keyboard goes on at the first item that is new. Put `list` on the element with the items.
 */
export function useShowAll<Item, List extends HTMLElement = HTMLUListElement>(items: Item[], first: number) {
  const [all, setAll] = useState(false);
  const list = useRef<List>(null);
  useEffect(() => {
    const item = all ? list.current?.children[first] : null;
    if (!(item instanceof HTMLElement)) return;
    const inside = item.firstElementChild;
    if (inside instanceof HTMLAnchorElement) {
      inside.focus();
    } else {
      item.tabIndex = -1;
      item.focus();
    }
  }, [all, first]);
  return {
    list,
    shown: all ? items : items.slice(0, first),
    isCut: !all && items.length > first,
    showAll: () => {
      setAll(true);
    },
  };
}
