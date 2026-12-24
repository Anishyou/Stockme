import type { ReactNode } from "react";
import css from "./ButtonLink.module.css";

/** A link to another page of this app that is as weighty as a button. */
export function ButtonLink({
  href,
  look = "main",
  children,
}: {
  href: string;
  look?: "main" | "outline";
  children: ReactNode;
}) {
  return (
    <a className={css[look]} href={href}>
      {children}
    </a>
  );
}
