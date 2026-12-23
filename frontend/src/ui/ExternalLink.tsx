import type { ReactNode } from "react";
import { webAddress } from "../lib/webAddress";

/**
 * A link that came with a document. Only http and https open, in a new tab that knows
 * nothing about this one. Any other address is shown as plain text.
 */
export function ExternalLink({ address, children }: { address: string; children: ReactNode }) {
  const safe = webAddress(address);
  if (safe === null) return <span>{children}</span>;
  return (
    <a href={safe} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  );
}
