// The waitlist form on / and /india (form.waitlist). Without this file the form still works as a normal post.
// 1. Copies the ad's utm_ tags from the link (?utm_source=facebook&utm_campaign=...) into hidden fields,
//    and keeps them for this visit, so a sign-up after clicking around still says which ad it came from.
// 2. Sends the form with fetch and shows the result in place, instead of loading a new page.
(function () {
  var TAGS = ["utm_source", "utm_medium", "utm_campaign", "utm_content"];
  var params = new URLSearchParams(location.search);
  TAGS.forEach(function (tag) {
    try {
      if (params.get(tag)) sessionStorage.setItem("earshot-" + tag, params.get(tag));
    } catch (e) {}
  });

  document.querySelectorAll("form.waitlist").forEach(function (form) {
    TAGS.forEach(function (tag) {
      var input = form.elements[tag];
      var value = null;
      try { value = sessionStorage.getItem("earshot-" + tag); } catch (e) {}
      if (input && value) input.value = value;
    });

    var button = form.querySelector("button[type=submit]");
    var status = form.querySelector("[data-status]");
    var label = button.textContent;

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      button.disabled = true;
      button.textContent = "Joining…";
      status.textContent = "";
      fetch(form.action, { method: "POST", body: new FormData(form), headers: { Accept: "application/json" } })
        .then(function (res) { return res.json().catch(function () { return { ok: false }; }); })
        .then(function (data) {
          if (!data.ok) throw new Error(data.error || "Something went wrong. Please try again.");
          var done = form.parentNode.querySelector("[data-done]");
          done.querySelector("[data-email]").textContent = form.elements.email.value.trim();
          form.hidden = true;
          done.hidden = false;
          done.focus();
        })
        .catch(function (err) {
          status.textContent = err.message === "Failed to fetch" ? "No connection. Please try again." : err.message;
          button.disabled = false;
          button.textContent = label;
        });
    });
  });
})();
