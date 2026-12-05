import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";

type Theme = "light" | "dark";
const storageKey = "neurocontour.theme";

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      const saved = localStorage.getItem(storageKey);
      if (saved === "dark" || saved === "light") return saved;
    } catch { /* Storage is optional in private browsing. */ }
    return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });
  useEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  function toggle() {
    const next = theme === "light" ? "dark" : "light";
    try { localStorage.setItem(storageKey, next); } catch { /* Keep the setting for this session. */ }
    setTheme(next);
  }
  return { theme, toggle };
}

export function ThemeToggle({ theme, toggle }: ReturnType<typeof useTheme>) {
  const label = theme === "dark" ? "Светлая тема" : "Тёмная тема";
  return <button type="button" className="icon-button theme-toggle" title={label} aria-label={label} onClick={toggle}>
    {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
  </button>;
}
