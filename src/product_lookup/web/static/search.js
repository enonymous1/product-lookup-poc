// Frozen-site search: filters the products.json snapshot client-side.
// The live app searches server-side instead (see templates/index.html).
(function () {
  var input = document.getElementById("frozen-search");
  var results = document.getElementById("frozen-results");
  if (!input || !results) return;
  var products = null;
  function esc(text) {
    return String(text).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function render(query) {
    var q = query.trim().toLowerCase();
    if (!q || !products) {
      results.innerHTML = "";
      return;
    }
    var hits = products.filter(function (p) {
      return [p.name, p.brand, p.barcode, p.barcode_normalized, p.gtin14]
        .join(" ")
        .toLowerCase()
        .includes(q);
    });
    if (!hits.length) {
      results.innerHTML = '<p class="muted">No sample product matches.</p>';
      return;
    }
    results.innerHTML =
      "<ul>" +
      hits
        .map(function (p) {
          return (
            '<li><a href="product-' +
            esc(p.barcode_normalized) +
            '.html">' +
            esc(p.name) +
            "</a> " +
            '<span class="muted">' +
            esc(p.brand) +
            " · <code>" +
            esc(p.barcode) +
            "</code></span></li>"
          );
        })
        .join("") +
      "</ul>";
  }
  fetch("products.json")
    .then(function (resp) {
      return resp.json();
    })
    .then(function (data) {
      products = data;
      render(input.value);
    });
  input.addEventListener("input", function () {
    render(input.value);
  });
})();
