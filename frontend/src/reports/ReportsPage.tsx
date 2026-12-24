import { useState } from "react";
import { Header } from "../ui/Header";
import { readPlace } from "./address";
import { ReportList } from "./ReportList";
import { ReportPage } from "./ReportPage";

/** The list of all reports, or the one that the address names. */
export function ReportsPage() {
  const [{ event, version }] = useState(readPlace);
  return (
    <>
      <Header current="Forecasts" />
      {event === null ? <ReportList /> : <ReportPage id={event} version={version} />}
    </>
  );
}
