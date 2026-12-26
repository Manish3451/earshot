// Earshot mock-ups v2: the only script. Preview states and one streamed line. Nothing is sent anywhere.
function showState(group, name) {
  group.querySelectorAll("[data-when]").forEach((p) => { p.hidden = !p.dataset.when.split(" ").includes(name); });
  document.querySelectorAll(`[data-show][data-for="${group.id}"]`).forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.show === name)));
}
document.querySelectorAll("[data-states]").forEach((g) => {
  const fromHash = (location.hash.match(/state=([\w-]+)/) || [])[1];
  showState(g, fromHash || g.dataset.states);
});
document.querySelectorAll("[data-show]").forEach((b) => b.addEventListener("click", () => {
  const g = document.getElementById(b.dataset.for);
  if (g) showState(g, b.dataset.show);
}));
// The agent's newest line types in word by word, the way it arrives on a real call.
if (!matchMedia("(prefers-reduced-motion: reduce)").matches && !/still/.test(location.hash)) {
  document.querySelectorAll("[data-stream]").forEach((el) => {
    const words = el.textContent.trim().split(/\s+/);
    el.textContent = "";
    let i = 0;
    const tick = () => { el.textContent = words.slice(0, ++i).join(" "); if (i < words.length) setTimeout(tick, 140); };
    setTimeout(tick, 600);
  });
}
