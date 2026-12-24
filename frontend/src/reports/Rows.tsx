import type { ReactNode } from "react";
import { useShowAll } from "../lib/useShowAll";
import { Button } from "../ui/Button";
import css from "./ReportList.module.css";

/** A long list opens in parts. */
const FIRST = 20;

interface Props<Item> {
  title: string;
  items: Item[];
  /** One item, as a link to its page */
  row: (item: Item) => ReactNode;
  /** Said if there are none */
  children?: string;
}

/** One part of a list, such as the reports that are ahead */
export function Rows<Item extends { id: number }>({ title, items, row, children }: Props<Item>) {
  const { list, shown, isCut, showAll } = useShowAll(items, FIRST);
  return (
    <section aria-label={title} className={css.section}>
      <h2 className="over">{title}</h2>
      {items.length === 0 && <p className={css.quiet}>{children}</p>}
      <ul ref={list} className={css.rows}>
        {shown.map((item) => (
          <li key={item.id}>{row(item)}</li>
        ))}
      </ul>
      {isCut && (
        <div>
          <Button onClick={showAll}>Show all {items.length}</Button>
        </div>
      )}
    </section>
  );
}
