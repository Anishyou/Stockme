import { useEffect, useRef, useState } from "react";
import { useMedia } from "../lib/browser";
import { cx } from "./cx";
import buttons from "./Buttons.module.css";
import { Icon } from "./Icons";
import css from "./Frame.module.css";
import { APP, CODE, HOME, NEXT } from "./links";
import { PauseButton } from "./motion";
import { ExternalLink } from "../ui/ExternalLink";

export type Page = "welcome" | "next";

/** The same links on both pages, so that nothing jumps from one to the other */
const linksOn = (page: Page) => {
  const start = page === "welcome" ? "" : HOME;
  return [
    { name: "How it works", href: `${start}#how` },
    { name: "Track record", href: `${start}#record` },
    { name: "Coming next", href: NEXT, current: page === "next" },
  ];
};

/** The two sides and the locked answer between them, as in public/icon.svg */
export function Mark({ size }: { size: number }) {
  return (
    <svg className={css.mark} width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="8" />
      <circle cx="7.5" cy="20" r="3" />
      <circle cx="24.5" cy="20" r="3" />
      <circle cx="16" cy="13.5" r="5.5" />
    </svg>
  );
}

function Brand() {
  return (
    <a className={css.brand} href={HOME}>
      <Mark size={30} />
      Stockme
    </a>
  );
}

/** The top of both public pages. In a narrow window the links are behind a button. */
export function SiteHeader({ page }: { page: Page }) {
  const narrow = useMedia("(max-width: 899px)");
  const [open, setOpen] = useState(false);
  const header = useRef<HTMLElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = () => {
    setOpen(false);
  };
  // A tap anywhere else closes the menu as well.
  useEffect(() => {
    if (!open) return;
    const elsewhere = ({ target }: Event) => {
      if (!header.current?.contains(target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", elsewhere);
    document.addEventListener("focusin", elsewhere);
    return () => {
      document.removeEventListener("pointerdown", elsewhere);
      document.removeEventListener("focusin", elsewhere);
    };
  }, [open]);

  const links = (
    <nav id="pages" className={cx(css.nav, open && css.open)} aria-label="Pages">
      {linksOn(page).map(({ name, href, current }) => (
        <a key={name} href={href} aria-current={current ? "page" : undefined} onClick={close}>
          {name}
        </a>
      ))}
      <a className={css.only} href={APP}>
        Open the app
      </a>
    </nav>
  );
  return (
    <header
      ref={header}
      className={cx(css.header, narrow && css.narrow)}
      onKeyDown={({ key }) => {
        if (key !== "Escape" || !open) return;
        close();
        button.current?.focus();
      }}
    >
      <Brand />
      {!narrow && links}
      <PauseButton />
      <a className={cx(buttons.main, buttons.small, css.app)} href={APP}>
        Open the app
      </a>
      {narrow && (
        <button
          ref={button}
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
      )}
      {/* After its button, so that the next Tab leads into the menu */}
      {narrow && links}
    </header>
  );
}

/** A price that runs across the panel and ends in a locked point */
const LINE =
  "0,74 70,74 104,66 138,78 172,70 210,82 250,60 286,68 322,50 360,62 398,46 436,56 474,40 516,54 556,44 598,58 640,48 684,62 728,42 770,50 812,34 856,46 900,38 942,50 984,30 1030,40 1076,26 1120,36";

export function SiteFooter({ page, children }: { page: Page; children: string }) {
  return (
    <footer className={cx(css.ground, page === "welcome" && css.grey)}>
      <div className={css.footer}>
        <svg
          className={css.line}
          viewBox="0 0 1200 100"
          preserveAspectRatio="xMaxYMid slice"
          aria-hidden="true"
        >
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
            {linksOn(page).map(({ name, href }) => (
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
