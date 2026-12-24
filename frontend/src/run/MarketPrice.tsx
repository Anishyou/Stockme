import type { Market } from "../api/types";
import { showWhen } from "../lib/dates";
import { percent } from "../lib/decimal";
import { ExternalLink } from "../ui/ExternalLink";
import css from "./MarketPrice.module.css";

/** Why there is no price. The other states have nothing worth saying: nobody was asked. */
const WITHOUT_PRICE: Partial<Record<Market["status"], string>> = {
  no_market: "Polymarket had no market for this question.",
  other_question: "Polymarket asked a different question, so its price cannot be compared.",
  closed: "The market at Polymarket was already closed.",
  no_trades: "Nobody had traded at Polymarket yet, so there is no price to compare.",
  failed: "The price at Polymarket could not be fetched.",
};

interface Props {
  market: Market;
  /** It did not come, and nobody asks for it any more */
  gaveUp: boolean;
}

/** What an outside market thought right after the lock, for comparison. Never shown before. */
export function MarketPrice({ market, gaveUp }: Props) {
  const { status, price, question, url, fetched_at, thin } = market;
  // Kept on one line, so that no time stands alone on the next
  const when = fetched_at && showWhen(fetched_at).replace(/ /g, "\u00a0");
  if (status === "saved" && price != null) {
    return (
      <div role="status" className={css.market}>
        <strong className={css.price}>{percent(price)}%</strong>
        <div>
          <p>says Polymarket, an outside market{when && `, ${when}`}.</p>
          {url && (
            <p>
              <ExternalLink address={url}>{question ?? "Look at the market"}</ExternalLink>
            </p>
          )}
          {thin && <p className={css.thin}>Little is traded there, so this price means little.</p>}
        </div>
      </div>
    );
  }
  const text =
    status === "fetching"
      ? gaveUp
        ? "The price at Polymarket has not arrived. Reload the page to look again."
        : "Looking up what Polymarket, an outside market, says."
      : WITHOUT_PRICE[status];
  if (!text) return null;
  return (
    <div role="status" className={css.market}>
      <p>
        {text}
        {status !== "fetching" && url && (
          <>
            {" "}
            <ExternalLink address={url}>Look at the market</ExternalLink>
          </>
        )}
      </p>
    </div>
  );
}
