import "@fontsource-variable/inter/wght.css";
import "./styles/tokens.css";
import "./styles/base.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { ByItselfPage } from "./byItself/ByItselfPage";
import { InvestPage } from "./invest/InvestPage";
import { LabPage } from "./lab/LabPage";
import { PricesPage } from "./prices/PricesPage";
import { ReportsPage } from "./reports/ReportsPage";
import { RunPage } from "./run/RunPage";
import { Fallback } from "./ui/Fallback";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no element with the id root");

// Each screen is a page of its own. The header lists most of them. Any other address asks.
const SCREENS: Record<string, typeof RunPage> = {
  "/reports": ReportsPage,
  "/prices": PricesPage,
  "/by-itself": ByItselfPage,
  "/lab": LabPage,
  "/invest": InvestPage,
};
const Screen = SCREENS[window.location.pathname.replace(/\/$/, "")] ?? RunPage;

createRoot(root).render(
  <StrictMode>
    <Fallback>
      <Screen />
    </Fallback>
  </StrictMode>,
);
