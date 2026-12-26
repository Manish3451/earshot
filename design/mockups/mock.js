// Earshot mock-ups: the only script. State switcher, tabs, and one streamed line. Nothing is sent anywhere.
document.documentElement.classList.add("js");

// 1. Mock-up states: buttons [data-show="x"] pick which [data-when] panels inside [data-states] are visible.
//    The URL hash can pick one too (#state=empty), so a screenshot can show any state.
function showState(group, name) {
  group.querySelectorAll("[data-when]").forEach((p) => { p.hidden = !p.dataset.when.split(" ").includes(name); });
  document.querySelectorAll(`[data-show][data-for="${group.id}"]`).forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.show === name)));
}
document.querySelectorAll("[data-states]").forEach((group) => {
  const fromHash = (location.hash.match(/state=([\w-]+)/) || [])[1];
  showState(group, fromHash || group.dataset.states);
});
document.querySelectorAll("[data-show]").forEach((b) => b.addEventListener("click", () => {
  const g = document.getElementById(b.dataset.for);
  if (g) showState(g, b.dataset.show);
}));

// 2. Tabs (pricing currency, settings sections): arrow keys move, panels follow.
document.querySelectorAll('[role="tablist"]').forEach((list) => {
  const tabs = [...list.querySelectorAll('[role="tab"]')];
  const pick = (t) => {
    tabs.forEach((x) => {
      const on = x === t;
      x.setAttribute("aria-selected", String(on));
      x.tabIndex = on ? 0 : -1;
      document.getElementById(x.getAttribute("aria-controls")).hidden = !on;
    });
  };
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => pick(t));
    t.addEventListener("keydown", (e) => {
      const d = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
      if (!d) return;
      e.preventDefault();
      const n = tabs[(i + d + tabs.length) % tabs.length];
      n.focus(); pick(n);
    });
  });
});

// 3. One streamed line: [data-stream] types its words once, the way the agent's words arrive.
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
document.querySelectorAll("[data-stream]").forEach((el) => {
  if (still) return;
  const words = el.textContent.trim().split(/\s+/);
  el.textContent = "";
  let i = 0;
  const tick = () => { el.textContent = words.slice(0, ++i).join(" "); if (i < words.length) setTimeout(tick, 140); };
  setTimeout(tick, 900);
});

// 4. Buttons that would cost money or reach a real service in the product do nothing here.
document.querySelectorAll("[data-mock]").forEach((b) => b.addEventListener("click", (e) => {
  e.preventDefault();
  const out = document.getElementById(b.dataset.mock);
  if (out) out.textContent = "Mock-up: this button is not connected. In the product it " + b.dataset.does + ".";
}));
