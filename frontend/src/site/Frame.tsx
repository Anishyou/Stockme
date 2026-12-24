import { useState } from "react";
import { cx } from "./cx";
import buttons from "./Buttons.module.css";
import { Icon } from "./Icons";
import css from "./Frame.module.css";
import { APP, CODE, HOME } from "./links";
import { PauseButton } from "./motion";
import { ExternalLink } from "../ui/ExternalLink";

interface Place {
  name: string;
  href: string;
}

/** The two sides and the locked answer between them */
function Brand() {
  return (
    <a className={css.brand} href={HOME}>
      <svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true">
        <rect width="30" height="30" rx="8" />
        <circle cx="7.6" cy="18.6" r="3" opacity="0.7" />
        <circle cx="22.4" cy="18.6" r="3" opacity="0.7" />
        <circle cx="15" cy="12.6" r="5.2" />
      </svg>
      Stockme
    </a>
  );
}

/** The top of both public pages. On phones the links are behind a button. */
export function SiteHeader({ links }: { links: Place[] }) {
  const [open, setOpen] = useState(false);
  const close = () => {
    setOpen(false);
  };
  return (
    <header
      className={css.header}
      onKeyDown={({ key }) => {
        if (key === "Escape") close();
      }}
    >
      <Brand />
      <nav id="pages" className={cx(css.nav, open && css.open)} aria-label="Pages">
        {links.map(({ name, href }) => (
          <a key={name} href={href} onClick={close}>
            {name}
          </a>
        ))}
        <a className={css.only} href={APP}>
          Open the app
        </a>
      </nav>
      <PauseButton />
      <a className={cx(buttons.main, buttons.small, css.app)} href={APP}>
        Open the app
      </a>
      <button
        type="button"
        className={cx(buttons.icon, css.menu)}
        aria-label="Menu"
        aria-expanded={open}
        aria-controls="pages"
        onClick={() => {
          setOpen(!open);
        }}
      >
        <Icon name={open ? "close" : "menu"} size={24} />
      </button>
    </header>
  );
}

/** A price that runs across the panel and ends in a locked point */
const LINE =
  "0,74 70,74 104,66 138,78 172,70 210,82 250,60 286,68 322,50 360,62 398,46 436,56 474,40 516,54 556,44 598,58 640,48 684,62 728,42 770,50 812,34 856,46 900,38 942,50 984,30 1030,40 1076,26 1120,36";

export function SiteFooter({ children, links }: { children: string; links: Place[] }) {
  return (
    <footer className={css.ground}>
      <div className={css.footer}>
        <svg className={css.line} viewBox="0 0 1200 100" preserveAspectRatio="xMaxYMid slice" aria-hidden="true">
          <polyline points={LINE} />
          <circle cx="1120" cy="36" r="14" opacity="0.3" />
          <circle cx="1120" cy="36" r="7" />
        </svg>
        <div className={css.foot}>
          <div>
            <Brand />
            <p>{children}</p>
          </div>
          <ul>
            {links.map(({ name, href }) => (
              <li key={name}>
                <a href={href}>{name}</a>
              </li>
            ))}
            <li>
              <ExternalLink address={CODE}>Code on GitHub</ExternalLink>
            </li>
          </ul>
        </div>
      </div>
    </footer>
  );
}
