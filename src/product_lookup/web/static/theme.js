/* Light/Dark/Auto theme picker. The stored value is the MODE,
   never the resolved theme, so Auto follows the OS live. Same
   storage key as the story site. The pre-paint script in
   base.html applies the initial mode before first paint. */
(function () {
  "use strict";
  var STORAGE_KEY = "product-lookup-theme-mode";
  var LABELS = { light: "Light", dark: "Dark", auto: "Auto" };
  var media = window.matchMedia("(prefers-color-scheme: dark)");

  function normalizeMode(value) {
    return value === "light" || value === "dark" || value === "auto"
      ? value
      : "auto";
  }
  function currentMode() {
    return normalizeMode(
      document.documentElement.getAttribute("data-theme-mode")
    );
  }
  function applyMode(mode) {
    var normalized = normalizeMode(mode);
    var resolved =
      normalized === "auto" ? (media.matches ? "dark" : "light") : normalized;
    document.documentElement.setAttribute("data-theme-mode", normalized);
    document.documentElement.setAttribute("data-theme", resolved);
    document.querySelectorAll("[data-theme-picker]").forEach(function (picker) {
      var button = picker.querySelector("[data-theme-picker-button]");
      if (button) {
        button.setAttribute("aria-label", "Theme: " + LABELS[normalized]);
      }
      picker.querySelectorAll("[data-theme-option]").forEach(function (item) {
        item.setAttribute(
          "aria-checked",
          item.getAttribute("data-theme-option") === normalized ? "true" : "false"
        );
      });
    });
  }
  function pickMode(mode) {
    applyMode(mode);
    try {
      window.localStorage.setItem(STORAGE_KEY, normalizeMode(mode));
    } catch (e) { /* storage unavailable: mode applies for this page only */ }
  }

  // Auto follows the OS live; an explicit Light/Dark pick does not.
  if (typeof media.addEventListener === "function") {
    media.addEventListener("change", function () {
      if (currentMode() === "auto") applyMode("auto");
    });
  }

  document.querySelectorAll("[data-theme-picker]").forEach(function (picker) {
    var button = picker.querySelector("[data-theme-picker-button]");
    var menu = picker.querySelector("[data-theme-picker-menu]");
    if (!button || !menu) return;
    var items = Array.prototype.slice.call(
      menu.querySelectorAll("[data-theme-option]")
    );

    function openMenu(focusChecked) {
      menu.hidden = false;
      button.setAttribute("aria-expanded", "true");
      if (focusChecked) {
        var target = items.filter(function (item) {
          return item.getAttribute("aria-checked") === "true";
        })[0] || items[0];
        if (target) target.focus();
      }
    }
    function closeMenu(refocus) {
      menu.hidden = true;
      button.setAttribute("aria-expanded", "false");
      if (refocus) button.focus();
    }

    button.addEventListener("click", function () {
      if (menu.hidden) openMenu(false);
      else closeMenu(false);
    });
    button.addEventListener("keydown", function (event) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        openMenu(true);
      } else if (event.key === "Escape" && !menu.hidden) {
        closeMenu(false);
      }
    });
    items.forEach(function (item, index) {
      item.addEventListener("click", function () {
        pickMode(item.getAttribute("data-theme-option"));
        closeMenu(true);
      });
      item.addEventListener("keydown", function (event) {
        var next = null;
        if (event.key === "ArrowDown") next = items[(index + 1) % items.length];
        else if (event.key === "ArrowUp")
          next = items[(index - 1 + items.length) % items.length];
        else if (event.key === "Home") next = items[0];
        else if (event.key === "End") next = items[items.length - 1];
        else if (event.key === "Escape") {
          event.preventDefault();
          closeMenu(true);
          return;
        } else if (event.key === "Tab") {
          closeMenu(false);
          return;
        }
        if (next) {
          event.preventDefault();
          next.focus();
        }
      });
    });
    document.addEventListener("click", function (event) {
      if (!menu.hidden && !picker.contains(event.target)) closeMenu(false);
    });
  });

  applyMode(currentMode());
})();
