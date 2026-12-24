import type { ReactNode } from "react";
import css from "./Header.module.css";

/** All screens of the app */
const SCREENS: { name: string; href: string; preview?: boolean }[] = [
  { name: "Ask", href: "/" },
  { name: "Forecasts", href: "/prices" },
  { name: "Lab", href: "/lab" },
  { name: "Invest", href: "/invest", preview: true },
];

/** The top of every screen. What it shows on the right belongs to the screen. */
export function Header({ current, children }: { current: string; children?: ReactNode }) {
  return (
    <header className={css.header}>
      <div className={css.left}>
        <a className={css.brand} href="/">
          <span>Stockme</span>
        </a>
        <nav className={css.nav} aria-label="Screens">
          {SCREENS.map(({ name, href, preview }) => (
            <a key={name} href={href} aria-current={name === current ? "page" : undefined}>
              {name}
              {preview && (
                <>
                  {" "}
                  <span className={css.preview}>preview</span>
                </>
              )}
            </a>
          ))}
          <a href="/welcome">About</a>
        </nav>
      </div>
      <div className={css.right}>{children}</div>
    </header>
  );
}
