import "@fontsource-variable/inter/wght.css";
import "@fontsource-variable/sora/wght.css";
import "./styles/tokens.css";
import "./styles/base.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { LabPage } from "./lab/LabPage";
import { RunPage } from "./run/RunPage";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no element with the id root");

const isLab = /^\/lab\/?$/.test(window.location.pathname);

// The other screens follow. The header lists those that exist.
createRoot(root).render(
  <StrictMode>
    {isLab ? <LabPage /> : <RunPage />}
  </StrictMode>,
);
