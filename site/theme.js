// The sun/moon button: flips <html data-theme> and remembers the choice ("earshot-theme" in localStorage).
// The first visit follows the system setting; the inline script in each page's <head> applies it before paint.
(function () {
  var KEY = "earshot-theme";
  var root = document.documentElement;
  function saved() {
    try { return localStorage.getItem(KEY); } catch (e) { return null; }
  }
  function label(btn) {
    var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    btn.setAttribute("aria-label", "Switch to " + next + " theme");
    btn.setAttribute("title", "Switch to " + next + " theme");
  }
  var buttons = document.querySelectorAll("[data-theme-toggle]");
  buttons.forEach(function (btn) {
    label(btn);
    btn.addEventListener("click", function () {
      var t = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", t);
      try { localStorage.setItem(KEY, t); } catch (e) { /* storage blocked: lasts until the page closes */ }
      buttons.forEach(label);
    });
  });
  // No saved choice yet: keep following the system if it changes while the page is open.
  var mq = window.matchMedia && matchMedia("(prefers-color-scheme: dark)");
  if (mq && mq.addEventListener) mq.addEventListener("change", function (e) {
    if (saved()) return;
    root.setAttribute("data-theme", e.matches ? "dark" : "light");
    buttons.forEach(label);
  });
})();
