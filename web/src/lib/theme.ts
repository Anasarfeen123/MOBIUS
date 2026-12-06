import { useEffect, useState } from "react";

// Dark is the default theme (forest ground, as in the design references); light is one click away. Persisted per viewer.
export type Theme = "light" | "dark";
const KEY = "mobius.theme";

export function readTheme(): Theme {
  try {
    const v = window.localStorage.getItem(KEY);
    if (v === "light" || v === "dark") return v;
  } catch {
    /* storage unavailable */
  }
  return "dark";
}

export function applyTheme(t: Theme) {
  document.documentElement.dataset.theme = t;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", t === "dark" ? "#0b0e0c" : "#eef0ed");
  try {
    window.localStorage.setItem(KEY, t);
  } catch {
    /* storage unavailable */
  }
}

/** The theme currently on <html>, kept in step with changes from any toggle. */
export function useTheme(): Theme {
  const read = (): Theme => (document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light");
  const [theme, setTheme] = useState(read);
  useEffect(() => {
    const mo = new MutationObserver(() => setTheme(read()));
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => mo.disconnect();
  }, []);
  return theme;
}
