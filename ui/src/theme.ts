// Light, dark, or the computer's setting. The page is served already marked with your choice
// (data-theme-choice on <html>), and a tiny script in index.html sets data-theme before the first
// paint. This keeps it right afterwards: when you change it in Settings, or when the computer
// switches between light and dark while you've chosen to follow it.
export type ThemeChoice = "system" | "light" | "dark";

const media = window.matchMedia?.("(prefers-color-scheme: dark)");

function resolve(choice: ThemeChoice) {
  return choice === "system" ? (media?.matches ? "dark" : "light") : choice;
}

export function currentChoice(): ThemeChoice {
  const c = document.documentElement.getAttribute("data-theme-choice");
  return c === "light" || c === "dark" ? c : "system";
}

export function applyTheme(choice: ThemeChoice) {
  const root = document.documentElement;
  root.setAttribute("data-theme-choice", choice);
  root.setAttribute("data-theme", resolve(choice));
}

media?.addEventListener?.("change", () => {
  if (currentChoice() === "system") applyTheme("system");
});

// The theme. "screen" is Kanso itself: one paper-and-ink body, and each screen wears its own paint
// (Structural blue by default, Nori green on Applications, Sumi ink in Settings); light and dark come from
// the Light/Dark choice, not from separate themes. Sandhyā, Dhruva and Ujās are Dixant's other design languages;
// Utthāna is a community theme by Mridul Sharma. Each brings its own type, corners and motion. The page
// arrives marked with it (data-paint-choice on <html>). Structural, Tiger Eye, Infrared, Nori and Sumi were
// whole themes until Dec 2026; a saved one now opens as Kanso.
export type PaintChoice = "screen" | "sandhya" | "dhruva" | "ujas" | "utthana";
const PAINTS: PaintChoice[] = ["screen", "sandhya", "dhruva", "ujas", "utthana"];
const listeners = new Set<() => void>();

export function currentPaint(): PaintChoice {
  const p = document.documentElement.getAttribute("data-paint-choice") as PaintChoice | null;
  return p && PAINTS.includes(p) ? p : "screen";
}

export function applyPaint(choice: PaintChoice) {
  document.documentElement.setAttribute("data-paint-choice", choice);
  listeners.forEach((l) => l());
}

export function onPaintChange(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

// Desktop density. Comfortable is the default workbench; compact fits more rows.
// Kept on this computer only (the design audit's density tier, not a server setting).
export type DensityChoice = "comfortable" | "compact";
const DENSITY_KEY = "pathfinder-density";

export function currentDensity(): DensityChoice {
  const c = document.documentElement.getAttribute("data-density");
  return c === "compact" ? "compact" : "comfortable";
}

export function applyDensity(choice: DensityChoice) {
  document.documentElement.setAttribute("data-density", choice);
  try { localStorage.setItem(DENSITY_KEY, choice); } catch { /* private mode */ }
}
