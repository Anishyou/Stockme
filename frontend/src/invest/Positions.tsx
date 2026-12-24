import type { ReactNode } from "react";
import card from "./InvestPage.module.css";
import { change, changeOf, euro, type Holdings, type Position, type Setup } from "./money";
import css from "./Positions.module.css";
import { SampleTag } from "./SampleTag";

/** Every position, with its gain or loss in the same words, size and colour */
export function Positions({ setup, holdings }: { setup: Setup; holdings: Holdings }) {
  const { held, sold, cash, total } = holdings;
  const most = Math.max(1, ...[...held, ...sold].map(({ paid, now }) => Math.abs(now - paid)));
  const row = (position: Position) => <Row key={position.name} position={position} most={most} />;
  return (
    <section aria-labelledby="positions" className={`${card.card ?? ""} ${css.positions ?? ""}`}>
      <div className={card.head}>
        <h2 id="positions">Positions</h2>
        <SampleTag />
      </div>
      <table className={css.table}>
        <caption className="unseen">Sample positions, all with play money</caption>
        <thead>
          <tr>
            <th scope="col">Company</th>
            <th scope="col" className={css.paid}>
              Put in
            </th>
            <th scope="col">Worth</th>
            <th scope="col" className={css.chart}>
              <span className={css.ends}>
                <span>Loss</span>
                <span>Gain</span>
              </span>
            </th>
            <th scope="col">
              <span className="unseen">Gain or loss</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {held.map(row)}
          <tr>
            <th scope="row">
              Cash
              <Note paid={null}>{sold.length > 0 && "With the money from sales"}</Note>
            </th>
            <td className={css.paid} />
            <td>{euro(cash)}</td>
            <td className={css.chart} />
            <td />
          </tr>
          <tr className={css.total}>
            <th scope="row">
              Together
              <Note paid={setup.amount} />
            </th>
            <td className={css.paid}>{euro(setup.amount)}</td>
            <td>{euro(total)}</td>
            <td className={css.chart} />
            <td>
              <Result paid={setup.amount} now={total} />
            </td>
          </tr>
        </tbody>
        {sold.length > 0 && (
          <tbody>
            <tr className={css.group}>
              <th scope="rowgroup" colSpan={5}>
                Sold, now part of the cash
              </th>
            </tr>
            {sold.map(row)}
          </tbody>
        )}
      </table>
    </section>
  );
}

function Row({ position: { name, paid, now, note }, most }: { position: Position; most: number }) {
  const gain = now - paid;
  const size = (Math.abs(gain) / most) * 50;
  return (
    <tr>
      <th scope="row">
        {name}
        <Note paid={paid}>{note}</Note>
      </th>
      <td className={css.paid}>{euro(paid)}</td>
      <td>{euro(now)}</td>
      <td className={css.chart}>
        <span aria-hidden="true" className={css.track}>
          <span
            className={gain < 0 ? css.loss : css.gain}
            style={{ width: `${size}%`, [gain < 0 ? "right" : "left"]: "50%" }}
          />
        </span>
      </td>
      <td>
        <Result paid={paid} now={now} />
      </td>
    </tr>
  );
}

function Result({ paid, now }: { paid: number; now: number }) {
  return (
    <>
      <strong>{change(now - paid)}</strong>
      <span className={css.percent}>{changeOf(now - paid, paid)}</span>
    </>
  );
}

/** Below the name. On phones, what was put in stands here, since its column has no room. */
function Note({ paid, children }: { paid: number | null; children?: ReactNode }) {
  return (
    <>
      {children && <span className={css.note}>{children}</span>}
      {paid !== null && <span className={`${css.note ?? ""} ${css.phone ?? ""}`}>{euro(paid)} put in</span>}
    </>
  );
}
