import css from "./Site.module.css";
import { CODE, HOME } from "./links";
import { ExternalLink } from "../ui/ExternalLink";

/** The top of both public pages */
export function SiteHeader({ links }: { links: { name: string; href: string }[] }) {
  return (
    <header className={css.header}>
      <a className={css.brand} href={HOME}>
        Stockme
      </a>
      <nav className={css.nav} aria-label="Pages">
        {links.map(({ name, href }) => (
          <a key={name} href={href}>
            {name}
          </a>
        ))}
      </nav>
    </header>
  );
}

export function SiteFooter({ children }: { children: string }) {
  return (
    <footer className={css.footer}>
      <p>{children}</p>
      <ExternalLink address={CODE}>Code on GitHub</ExternalLink>
    </footer>
  );
}
