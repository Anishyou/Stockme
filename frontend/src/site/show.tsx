import "@fontsource-variable/inter/wght.css";
import "@fontsource-variable/sora/wght.css";
import "../styles/tokens.css";
import "../styles/base.css";
import { StrictMode, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";

/** Puts one public page on the screen. */
export function show(page: ReactNode) {
  const root = document.getElementById("root");
  if (!root) throw new Error("The page has no element with the id root");
  // At once, so that the browser finds the part that an address like /welcome#record names.
  flushSync(() => {
    createRoot(root).render(<StrictMode>{page}</StrictMode>);
  });
}
