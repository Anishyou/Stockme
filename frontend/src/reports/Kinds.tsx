import css from "../ui/Switch.module.css";
import list from "./ReportList.module.css";

const KINDS = [
  { name: "Earnings", href: "/reports" },
  { name: "Share prices", href: "/prices" },
];

/** The two lists of what is forecast. They share one place in the header, which has no room left. */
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
