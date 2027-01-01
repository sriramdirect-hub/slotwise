// Dark mode toggle. The saved choice is applied in <head> before the page paints.
(function () {
  var root = document.documentElement;
  var button = document.getElementById("theme-toggle");

  function currentTheme() {
    var explicit = root.getAttribute("data-theme");
    if (explicit) return explicit;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function syncButton() {
    if (!button) return;
    var isDark = currentTheme() === "dark";
    button.setAttribute("aria-pressed", isDark ? "true" : "false");
    button.textContent = isDark ? "Light mode" : "Dark mode";
  }

  function setTheme(theme) {
    root.setAttribute("data-theme", theme);
    try { localStorage.setItem("slotwise-theme", theme); } catch (e) {}
    syncButton();
  }

  if (button) {
    button.addEventListener("click", function () {
      setTheme(currentTheme() === "dark" ? "light" : "dark");
    });
  }
  syncButton();
})();

// People picker. Ticking a name adds its email to the text box next to it,
// and typing an email ticks the matching name.
(function () {
  function tokens(text) {
    return (text || "")
      .split(/[\s,;]+/)
      .map(function (t) { return t.trim().toLowerCase(); })
      .filter(Boolean);
  }

  function boxesFor(fieldId) {
    return document.querySelectorAll('input[type="checkbox"][data-target="' + fieldId + '"]');
  }

  function syncBoxes(field) {
    var present = tokens(field.value);
    boxesFor(field.id).forEach(function (box) {
      box.checked = present.indexOf(box.value.toLowerCase()) !== -1;
    });
  }

  document.querySelectorAll("textarea[data-picker], input[data-picker]").forEach(function (field) {
    syncBoxes(field);
    field.addEventListener("input", function () { syncBoxes(field); });
  });

  document.addEventListener("change", function (event) {
    var box = event.target;
    if (!box.matches || !box.matches('input[type="checkbox"][data-target]')) return;
    var field = document.getElementById(box.dataset.target);
    if (!field) return;

    var email = box.value.toLowerCase();
    var list = tokens(field.value).filter(function (t) { return t !== email; });
    if (box.checked) list.push(email);
    field.value = list.filter(function (v, i) { return list.indexOf(v) === i; }).join(", ");
  });
})();


// Installable app: offer an install button where the browser supports it,
// and register the offline service worker.
(function () {
  var installButton = document.getElementById("install-btn");
  var deferredPrompt = null;

  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();
    deferredPrompt = event;
    if (installButton) installButton.hidden = false;
  });

  if (installButton) {
    installButton.addEventListener("click", function () {
      if (!deferredPrompt) return;
      deferredPrompt.prompt();
      deferredPrompt.userChoice.finally(function () {
        deferredPrompt = null;
        installButton.hidden = true;
      });
    });
  }

  window.addEventListener("appinstalled", function () {
    if (installButton) installButton.hidden = true;
  });

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {});
    });
  }
})();