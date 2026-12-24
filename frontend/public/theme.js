/* global CustomEvent, document, localStorage, window */

/*
 * Light or dark, for the screens of the app. index.html loads this before anything is painted, so
 * that nothing flashes. A file of its own, because nginx.conf allows no script inside the page.
 * The switch in the header asks for a theme with the event "stockme:theme".
 */
(() => {
  const KEY = "stockme-theme";
  /** The colour of the header, for the bar of the browser: --surface in styles/tokens.css */
  const BAR = { light: "#ffffff", dark: "#111a2c" };

  function show(theme) {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="color-scheme"]')?.setAttribute("content", theme);
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", BAR[theme]);
  }

  /** What was chosen here but could not be stored. It lasts until the page closes. */
  let unsaved = null;

  function remembered() {
    if (unsaved) return unsaved;
    try {
      return localStorage.getItem(KEY) === "dark" ? "dark" : "light";
    } catch {
      return "light";
    }
  }

  const look = () => show(remembered());
  look();
  // Another tab has changed it, or the browser brings back a page from before the change.
  window.addEventListener("storage", (event) => {
    if (event.key === KEY) unsaved = null;
    look();
  });
  window.addEventListener("pageshow", look);

  window.addEventListener("stockme:theme", (event) => {
    if (!(event instanceof CustomEvent)) return;
    const theme = event.detail === "dark" ? "dark" : "light";
    show(theme);
    try {
      localStorage.setItem(KEY, theme);
      unsaved = null;
    } catch {
      unsaved = theme;
    }
  });
})();
