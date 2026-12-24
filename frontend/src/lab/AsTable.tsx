import { useId, type ReactNode } from "react";
import css from "./AsTable.module.css";

interface Props {
  /** What the table holds, for those who cannot see what it stands below */
  caption: string;
  summary?: string;
  head: string[];
  /** The first cell names its row. */
  rows: { key: string; cells: ReactNode[] }[];
}

/** The numbers of a chart, one press away. */
export function AsTable({ caption, summary = "Read as a table", head, rows }: Props) {
  const id = useId();
  return (
    <details className={css.details}>
      <summary>
        {summary}
        <span className="unseen">: {caption}</span>
      </summary>
      {/* It can be wider than the page, and then the keyboard has to reach it to scroll. */}
      <div className={css.scroll} role="region" aria-labelledby={id} tabIndex={0}>
        <table>
          <caption id={id} className="unseen">
            {caption}
          </caption>
          <thead>
            <tr>
              {head.map((name) => (
                <th key={name} scope="col">
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(({ key, cells: [name, ...cells] }) => (
              <tr key={key}>
                <th scope="row">{name}</th>
                {cells.map((cell, i) => (
                  <td key={head[i + 1]}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
