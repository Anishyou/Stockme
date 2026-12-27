import { ByItselfPage } from "./byItself/ByItselfPage";
import { InvestPage } from "./invest/InvestPage";
import { LabPage } from "./lab/LabPage";
import { PricesPage } from "./prices/PricesPage";
import { ReportsPage } from "./reports/ReportsPage";
import { RunPage } from "./run/RunPage";
import { NotFound } from "./ui/NotFound";

/** Each screen is a page of its own. The header lists most of them. */
const SCREENS = new Map([
  ["", RunPage],
  ["/index.html", RunPage],
  ["/reports", ReportsPage],
  ["/prices", PricesPage],
  ["/by-itself", ByItselfPage],
  ["/lab", LabPage],
  ["/invest", InvestPage],
]);

/** The page of an address, or the one that says that there is none */
export const screenAt = (path: string) => SCREENS.get(path.replace(/\/$/, "")) ?? NotFound;
