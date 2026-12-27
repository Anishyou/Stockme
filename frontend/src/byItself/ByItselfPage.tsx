import { useEffect } from "react";
import { showSwitch } from "../api/lookingBack";
import { useVisits } from "../lib/browser";
import { usdUp } from "../lib/decimal";
import { useAnswer } from "../lib/useAnswer";
import { IN_LAB } from "../lookback/words";
import { Kinds } from "../reports/Kinds";
import list from "../reports/ReportList.module.css";
import { Header } from "../ui/Header";
import { ByItself } from "./ByItself";
import css from "./ByItself.module.css";

/** Both switches, with what they plan and what has become of it */
export function ByItselfPage() {
  useEffect(() => {
    document.title = "Forecasts by themselves · Stockme";
  }, []);
  return (
    <>
      <Header current="Forecasts" />
      <main className={list.page}>
        <div className={list.top}>
          <div>
            <Kinds current="/by-itself" />
            <h1>Forecasts that start by themselves</h1>
            <p className={css.intro}>
              Choose a team once, and its forecasts start on time without a press. The app must be
              running then: what it misses is listed here and never started late. Everything else is
              as when you start it yourself.
            </p>
            <LookBacks />
          </div>
        </div>
        <ByItself kind="earnings" />
        <ByItself kind="price" />
      </main>
    </>
  );
}

/** The other switch costs money for the same forecasts, once their results are there. */
function LookBacks() {
  const { data } = useAnswer(showSwitch, String(useVisits()));
  if (!data?.is_on || data.at_most_usd === null || !/[1-9]/.test(data.at_most_usd)) return null;
  return (
    <p className={css.intro}>
      <a href={`/lab#${IN_LAB}`}>Look back by itself</a> is on as well, so each forecast that gets a
      result can also cost a look back of at most {usdUp(data.at_most_usd)}.
    </p>
  );
}
