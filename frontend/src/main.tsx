import "@fontsource-variable/inter/wght.css";
import "./styles/tokens.css";
import "./styles/base.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { screenAt } from "./screens";
import { Fallback } from "./ui/Fallback";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no element with the id root");

const Screen = screenAt(window.location.pathname);

createRoot(root).render(
  <StrictMode>
    <Fallback>
      <Screen />
    </Fallback>
  </StrictMode>,
);
