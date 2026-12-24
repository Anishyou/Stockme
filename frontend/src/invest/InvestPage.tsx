import { useEffect, useState } from "react";
import { Header } from "../ui/Header";
import { Gate } from "./Gate";
import { HowItWent } from "./HowItWent";
import css from "./InvestPage.module.css";
import type { Answer, Answers, Setup } from "./money";
import { PlanCard } from "./PlanCard";
import { SetupForm } from "./SetupForm";

/**
 * A preview of a screen that does not exist yet, on invented data. It asks nobody and stores
 * nothing: all it knows is here, and gone after a reload.
 */
export function InvestPage() {
  const [setup, setSetup] = useState<Setup>({ amount: 10_000, style: "long", limit: 10 });
  const [answers, setAnswers] = useState<Answers>({});
  useEffect(() => {
    document.title = "Invest, a preview, Stockme";
  }, []);

  return (
    <>
      <Header current="Invest" />
      <p role="note" className={css.strip}>
        <strong>Preview.</strong> Play money, invented companies.
      </p>
      <main className={css.main}>
        <div className={css.top}>
          <h1>The agents plan. You say yes.</h1>
          <p className={css.lead}>
            This is how investing with the agents could look one day. Try it: nothing is ordered,
            sent or stored, and a reload clears it.
          </p>
        </div>
        <div className={css.start}>
          <SetupForm
            setup={setup}
            onChange={(change) => {
              setSetup({ ...setup, ...change });
              // Another plan has other orders, so nobody has said yes to these.
              setAnswers({});
            }}
          />
          <PlanCard setup={setup} />
        </div>
        <HowItWent
          setup={setup}
          answers={answers}
          onAnswer={(id: string, answer: Answer | undefined) => {
            setAnswers({ ...answers, [id]: answer });
          }}
        />
        <Gate />
        <p className={css.foot}>
          Research project. Not investment advice, and no promise of a return. You can lose money
          with shares.
        </p>
      </main>
    </>
  );
}
