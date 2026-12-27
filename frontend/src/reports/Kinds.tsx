import css from "../ui/Switch.module.css";
import list from "./ReportList.module.css";

const KINDS = [
  { name: "Share price", href: "/prices" },
  { name: "Earnings", href: "/reports" },
  { name: "By itself", href: "/by-itself" },
];

/** The parts of Forecasts */
export function Kinds({ current }: { current: string }) {
  return (
    <nav aria-label="What is forecast" className={list.kinds}>
      <div className={css.switch}>
        {KINDS.map(({ name, href }) => (
          <a key={href} href={href} aria-current={href === current ? "page" : undefined}>
            {name}
          </a>
        ))}
      </div>
    </nav>
  );
}
