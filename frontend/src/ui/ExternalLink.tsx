import type { ReactNode } from "react";
import { webAddress } from "../lib/webAddress";

/**
 * A link that came with a document. Only http and https open, in a new tab that knows
 * nothing about this one. Any other address is shown as plain text. The bdi keeps text that
 * runs from right to left from turning what stands around it.
 */
export function ExternalLink({ address, children }: { address: string; children: ReactNode }) {
  const safe = webAddress(address);
  if (safe === null) return <bdi>{children}</bdi>;
  return (
    <a href={safe} target="_blank" rel="noopener noreferrer">
      <bdi>{children}</bdi>
    </a>
  );
}
