// Light, dark, or the computer's setting, decided before the first paint (see src/theme.ts).
(function () {
  var root = document.documentElement;
  var choice = root.getAttribute("data-theme-choice") || "system";
  var dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  root.setAttribute("data-theme", choice === "system" ? (dark ? "dark" : "light") : choice);
  try {
    var density = localStorage.getItem("pathfinder-density");
    if (density === "compact" || density === "comfortable") root.setAttribute("data-density", density);
  } catch (e) {}
})();
