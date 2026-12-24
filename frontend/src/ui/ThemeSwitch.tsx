import type { ReactNode } from "react";
import { useSyncExternalStore } from "react";
import css from "./ThemeSwitch.module.css";

/** public/theme.js shows and remembers the theme. It stands on <html>, also before React does. */
const html = document.documentElement;

function follow(changed: () => void) {
  const observer = new MutationObserver(changed);
  observer.observe(html, { attributeFilter: ["data-theme"] });
  return () => {
    observer.disconnect();
  };
}

const THEMES: { theme: string; name: string; icon: ReactNode }[] = [
  {
    theme: "light",
    name: "Light",
    icon: (
      <>
        <circle cx="12" cy="12" r="4.2" />
        <path d="M12 2.8v2M12 19.2v2M2.8 12h2M19.2 12h2M5.5 5.5l1.4 1.4M17.1 17.1l1.4 1.4M5.5 18.5l1.4-1.4M17.1 6.9l1.4-1.4" />
      </>
    ),
  },
  {
    theme: "dark",
    name: "Dark",
    icon: <path d="M19.8 14.6A8.2 8.2 0 0 1 9.4 4.2a8.2 8.2 0 1 0 10.4 10.4z" />,
  },
];

/** Light or dark, at the end of the header */
export function ThemeSwitch() {
  const current = useSyncExternalStore(follow, () => html.dataset.theme ?? "light");
  return (
    <div role="group" aria-label="Colours" className={css.themes}>
      {THEMES.map(({ theme, name, icon }) => (
        <button
          key={theme}
          type="button"
          aria-label={name}
          title={name}
          aria-pressed={theme === current}
          onClick={() => {
            window.dispatchEvent(new CustomEvent("stockme:theme", { detail: theme }));
          }}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            {icon}
          </svg>
        </button>
      ))}
    </div>
  );
}
