import { useEffect } from "react";
import { Kinds } from "../reports/Kinds";
import list from "../reports/ReportList.module.css";
import { Header } from "../ui/Header";
import { ByItself } from "./ByItself";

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
            <p>
              Choose a team once, and it starts on time without a press. Everything else is as when
              you start it yourself.
            </p>
          </div>
        </div>
        <ByItself kind="earnings" />
        <ByItself kind="price" />
      </main>
    </>
  );
}
