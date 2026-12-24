import css from "./Wires.module.css";

type Light = "plain" | "bull" | "bear";

/** The middle of each of a number of equal columns, as a share of the width */
const middles = (columns: number) =>
  Array.from({ length: columns }, (_, i) => (i + 0.5) / columns);

/**
 * The lines between two rows of steps. When the second row starts, one pulse of light
 * runs along each line: this is what the next agents have to work with.
 */
export function Wires({
  width,
  from,
  to,
  lit,
}: {
  width: number;
  /** Which columns above and below are part of the lineup */
  from: boolean[];
  to: boolean[];
  /** Colours of the pulse. With one step below, there is one for each line. */
  lit: Light[] | null;
}) {
  const x = (at: number) => Math.round(width * at);
  const lines = middles(from.length).flatMap((above, row) =>
    middles(to.length)
      .map((below, column) => ({ above, below, row, column }))
      .filter(() => from[row])
      .filter(({ column }) => to[column])
      .map(({ below, column }) => ({
        id: `${row}-${column}`,
        path: `M${x(above)} 0C${x(above)} 24 ${x(below)} 16 ${x(below)} 40`,
        light: lit?.[to.length === 1 ? row : column],
      })),
  );
  return (
    <svg viewBox={`0 0 ${width} 40`} className={css.wires} aria-hidden="true">
      {lines.map(({ id, path }) => (
        <path key={id} d={path} className={css.line} />
      ))}
      {lines.map(({ id, path, light }) =>
        light ? <path key={id} d={path} className={`${css.pulse ?? ""} ${css[light] ?? ""}`} /> : null,
      )}
    </svg>
  );
}
