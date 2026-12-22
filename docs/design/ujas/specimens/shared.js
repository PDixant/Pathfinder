// Ujās specimens: shared helpers. Vanilla JS, no build step. Synthetic data only.
(function () {
  const root = document.documentElement;
  // Theme: a stored choice wins; otherwise follow the system (tokens/ujas.css handles that with no attribute).
  const key = "ujas-specimen-theme";
  const fromUrl = new URLSearchParams(location.search).get("theme");
  let saved = null;
  try { saved = fromUrl || localStorage.getItem(key); } catch (e) { saved = fromUrl; }
  if (saved === "light" || saved === "dark") root.dataset.theme = saved;
  if (new URLSearchParams(location.search).get("motion") === "reduce") root.classList.add("force-reduce");

  const ICONS = {
    search: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/>',
    filter: '<path d="M4 6h16M7 12h10M10 18h4"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    chevron: '<path d="m9 6 6 6-6 6"/>',
    down: '<path d="m6 9 6 6 6-6"/>',
    info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
    alert: '<path d="M12 4 3 19h18L12 4Z"/><path d="M12 10v4M12 16.5h.01"/>',
    error: '<circle cx="12" cy="12" r="8.5"/><path d="m9 9 6 6M15 9l-6 6"/>',
    ok: '<circle cx="12" cy="12" r="8.5"/><path d="m8.5 12.2 2.4 2.4 4.6-4.8"/>',
    more: '<circle cx="6" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="18" cy="12" r="1"/>',
    download: '<path d="M12 4v11M7 10l5 5 5-5M5 19h14"/>',
    trash: '<path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/>',
    moon: '<path d="M19 14.5A7.5 7.5 0 0 1 9.5 5a7.5 7.5 0 1 0 9.5 9.5Z"/>',
    arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    calendar: '<rect x="4" y="5.5" width="16" height="14" rx="2"/><path d="M4 10h16M9 3.5v4M15 3.5v4"/>',
    archive: '<rect x="4" y="5" width="16" height="4" rx="1"/><path d="M6 9v9h12V9M10 13h4"/>',
    image: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="m4 16 5-5 4 4 2-2 5 5"/><circle cx="15.5" cy="9.5" r="1.5"/>',
    layers: '<path d="m12 4 8 4-8 4-8-4 8-4Z"/><path d="m4 12 8 4 8-4M4 16l8 4 8-4"/>',
    home: '<path d="M4 11 12 4l8 7v8h-5v-5H9v5H4v-8Z"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/>',
    empty: '<rect x="4" y="6" width="16" height="13" rx="2"/><path d="M4 11h5l1.5 2h3L15 11h5"/>',
  };
  window.ujIcon = (name, cls = "uj-icon") =>
    `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${ICONS[name] || ""}</svg>`;
  document.querySelectorAll("[data-icon]").forEach((el) => {
    el.insertAdjacentHTML("afterbegin", ujIcon(el.dataset.icon, el.dataset.iconClass || "uj-icon"));
  });

  // Theme switch: any [data-theme-switch] segmented control.
  function current() {
    return root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  }
  function mark() {
    document.querySelectorAll("[data-theme-switch] [data-set]").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.set === current())));
  }
  document.querySelectorAll("[data-theme-switch] [data-set]").forEach((b) => b.addEventListener("click", () => {
    root.classList.add("is-reexposing");
    root.dataset.theme = b.dataset.set;
    try { localStorage.setItem(key, b.dataset.set); } catch (e) { /* storage may be unavailable */ }
    mark();
    setTimeout(() => root.classList.remove("is-reexposing"), 300);
  }));
  mark();

  // Toasts
  window.ujToast = (text, action) => {
    let region = document.querySelector(".uj-toast-region");
    if (!region) {
      region = document.createElement("div");
      region.className = "uj-toast-region";
      region.setAttribute("role", "status");
      region.setAttribute("aria-live", "polite");
      document.body.appendChild(region);
    }
    const t = document.createElement("div");
    t.className = "uj-toast";
    t.innerHTML = `${ujIcon("ok")}<span></span>`;
    t.querySelector("span").textContent = text;
    if (action) {
      const b = document.createElement("button");
      b.className = "uj-toast-action";
      b.textContent = action.label;
      b.addEventListener("click", () => { action.run(); t.remove(); });
      t.appendChild(b);
    }
    region.appendChild(t);
    setTimeout(() => t.remove(), 6000);
  };

  // Menus: [data-menu-button] toggles the element named in aria-controls. Escape closes; arrows move.
  document.querySelectorAll("[data-menu-button]").forEach((btn) => {
    const menu = document.getElementById(btn.getAttribute("aria-controls"));
    const items = () => [...menu.querySelectorAll('[role^="menuitem"]')];
    const close = (focus) => { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); if (focus) btn.focus(); };
    btn.addEventListener("click", () => {
      const open = menu.hidden;
      menu.hidden = !open;
      btn.setAttribute("aria-expanded", String(open));
      if (open) { menu.classList.add("uj-popover-enter"); items()[0]?.focus(); }
    });
    menu.addEventListener("keydown", (e) => {
      const list = items(), i = list.indexOf(document.activeElement);
      if (e.key === "Escape") close(true);
      if (e.key === "ArrowDown") { e.preventDefault(); list[(i + 1) % list.length].focus(); }
      if (e.key === "ArrowUp") { e.preventDefault(); list[(i - 1 + list.length) % list.length].focus(); }
    });
    menu.addEventListener("click", (e) => { if (e.target.closest('[role^="menuitem"]')) close(true); });
    document.addEventListener("click", (e) => { if (!menu.hidden && !menu.contains(e.target) && !btn.contains(e.target)) close(false); });
  });

  // Tabs: roving tabindex, arrow keys.
  document.querySelectorAll('[role="tablist"]').forEach((list) => {
    const tabs = [...list.querySelectorAll('[role="tab"]')];
    const select = (tab) => {
      tabs.forEach((t) => { const on = t === tab; t.setAttribute("aria-selected", String(on)); t.tabIndex = on ? 0 : -1;
        const panel = document.getElementById(t.getAttribute("aria-controls")); if (panel) panel.hidden = !on; });
      tab.focus();
      list.dispatchEvent(new CustomEvent("uj-tab", { detail: tab }));
    };
    tabs.forEach((t) => t.addEventListener("click", () => select(t)));
    list.addEventListener("keydown", (e) => {
      const i = tabs.indexOf(document.activeElement);
      if (e.key === "ArrowRight") select(tabs[(i + 1) % tabs.length]);
      if (e.key === "ArrowLeft") select(tabs[(i - 1 + tabs.length) % tabs.length]);
    });
  });

  // Toggle buttons (chips, segmented)
  document.querySelectorAll("[data-toggle]").forEach((b) => b.addEventListener("click", () => {
    b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true"));
    b.dispatchEvent(new CustomEvent("uj-toggle", { bubbles: true }));
  }));
  document.querySelectorAll("[data-single] button").forEach((b) => b.addEventListener("click", () => {
    b.parentElement.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    b.dispatchEvent(new CustomEvent("uj-toggle", { bubbles: true }));
  }));

  // Switch state text
  document.querySelectorAll(".uj-switch input").forEach((s) => {
    const label = s.parentElement.querySelector(".uj-switch-state");
    const sync = () => { if (label) label.textContent = s.checked ? "On" : "Off"; };
    s.addEventListener("change", sync); sync();
  });
  // Sliders show their fill
  document.querySelectorAll(".uj-slider").forEach((r) => {
    const sync = () => { r.style.setProperty("--pct", ((r.value - r.min) / (r.max - r.min)) * 100 + "%");
      const out = document.getElementById(r.dataset.output); if (out) out.textContent = r.value + (r.dataset.unit || ""); };
    r.addEventListener("input", sync); sync();
  });
  // Dialog openers
  document.querySelectorAll("[data-open-dialog]").forEach((b) => b.addEventListener("click", () =>
    document.getElementById(b.dataset.openDialog).showModal()));
  document.querySelectorAll("dialog [data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));
})();
