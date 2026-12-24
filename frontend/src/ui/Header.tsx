import type { ReactNode } from "react";
import css from "./Header.module.css";

/** All screens of the app */
const SCREENS = [
  { name: "Run", href: "/" },
  { name: "Reports", href: "/reports" },
  { name: "Lab", href: "/lab" },
];

/** The top of every screen. What it shows on the right belongs to the screen. */
export function Header({ current, children }: { current: string; children?: ReactNode }) {
  return (
    <header className={css.header}>
      <div className={css.left}>
        <a className={css.brand} href="/">
          Stockme
        </a>
        <nav className={css.nav} aria-label="Screens">
          {SCREENS.map(({ name, href }) => (
            <a key={name} href={href} aria-current={name === current ? "page" : undefined}>
              {name}
            </a>
          ))}
          <a href="/welcome">About</a>
        </nav>
      </div>
      <div className={css.right}>{children}</div>
    </header>
  );
}
