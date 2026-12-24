import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { capital, count } from "../lib/words";
import { Button } from "../ui/Button";
import card from "./InvestPage.module.css";
import { euro, sizeOf, type Answer, type Answers, type Setup } from "./money";
import css from "./Orders.module.css";
import { SAMPLES, type Order } from "./samples";
import { SampleTag } from "./SampleTag";

/**
 * The step that will always be there: nothing is ordered without a yes. Both answers look the
 * same, so that the page leans towards neither.
 */
export function Orders({
  setup,
  answers,
  onAnswer,
}: {
  setup: Setup;
  answers: Answers;
  onAnswer: (id: string, answer: Answer | undefined) => void;
}) {
  const { orders } = SAMPLES[setup.style];
  const open = orders.filter(({ id }) => !answers[id]).length;
  return (
    <section aria-labelledby="waiting" className={`${card.card ?? ""} ${css.waiting ?? ""}`}>
      <div>
        <div className={card.head}>
          <h2 id="waiting">
            {open === 0 ? "No order waits" : `${count(open, "order")} ${open === 1 ? "waits" : "wait"}`}
          </h2>
          <SampleTag />
        </div>
        <p className={card.about}>
          Nothing happens without your yes. In this preview, a yes only changes the positions below.
        </p>
      </div>
      <ul className={css.orders}>
        {orders.map((order) => (
          <OrderRow
            key={order.id}
            order={order}
            size={sizeOf(order, setup)}
            answer={answers[order.id]}
            onAnswer={(answer) => {
              onAnswer(order.id, answer);
            }}
          />
        ))}
      </ul>
    </section>
  );
}

/** So long after an answer, a press was still meant for it and not for taking it back. */
const SETTLE = 1000;

function OrderRow({
  order: { kind, name, why },
  size,
  answer,
  onAnswer,
}: {
  order: Order;
  size: number;
  answer: Answer | undefined;
  onAnswer: (answer: Answer | undefined) => void;
}) {
  const first = useRef<HTMLButtonElement>(null);
  const [settled, setSettled] = useState(answer);
  useEffect(() => {
    if (settled === answer) return;
    const timer = setTimeout(() => {
      setSettled(answer);
    }, SETTLE);
    return () => {
      clearTimeout(timer);
    };
  }, [settled, answer]);
  const what = kind === "sell" ? `sell all of ${name}` : `buy ${name}`;
  return (
    <li>
      <h3>{capital(what)}</h3>
      <p className={css.size}>For about {euro(size)}{answer ? "" : ", waits for your yes"}</p>
      <p className={css.why}>{why}</p>
      <div className={css.buttons}>
        <Button
          ref={first}
          idle={settled !== answer}
          onKeyDown={(key: KeyboardEvent) => {
            if (key.repeat && key.key === "Enter") key.preventDefault();
          }}
          aria-label={answer ? `Take it back: ${what}` : `Yes, ${what}`}
          onClick={() => {
            onAnswer(answer ? undefined : "yes");
          }}
        >
          {answer ? "Take it back" : "Yes"}
        </Button>
        {!answer && (
          <Button
            aria-label={`No, do not ${what}`}
            idle={settled !== answer}
            onClick={() => {
              onAnswer("no");
              // This button goes away, and the focus must not go with it.
              first.current?.focus();
            }}
          >
            No
          </Button>
        )}
      </div>
      <p role="status" className={css.status}>
        {answer === "yes"
          ? "You said yes. The positions have changed. Nothing was ordered."
          : answer === "no"
            ? "You said no. Nothing changes."
            : ""}
      </p>
    </li>
  );
}
