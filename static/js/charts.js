/* Chart.js wiring. Reads server-rendered JSON (real database counts) and the current theme's colours. */
(function (root) {
  "use strict";
  var doc = root.document;
  if (!root.Chart) return;
  var node = doc.getElementById("chart-data"); if (!node) return;
  var data = JSON.parse(node.textContent);
  var charts = [];
  function v(n, f) { return (getComputedStyle(doc.documentElement).getPropertyValue(n) || f).trim() || f; }

  function build() {
    charts.forEach(function (c) { c.destroy(); }); charts = [];
    var C = { none: v("--sn-clear", "#15803d"), medium: v("--sn-medium", "#a16207"), critical: v("--sn-critical", "#b91c1c"), unknown: v("--sn-unknown", "#6b7280"),
              accent: v("--sn-accent", "#4c267d"), pop: v("--sn-pop", "#d9468d"), info: v("--sn-info", "#7042a6"), text: v("--sn-muted", "#6b6275"), line: v("--sn-line", "#e7e1eb"), surface: v("--sn-surface", "#fff") };
    root.Chart.defaults.color = C.text; root.Chart.defaults.font.family = v("--sn-font", "system-ui"); root.Chart.defaults.borderColor = C.line;
    if (root.matchMedia && root.matchMedia("(prefers-reduced-motion: reduce)").matches) root.Chart.defaults.animation = false;
    var grid = { color: C.line, drawTicks: false }, intTicks = { precision: 0, padding: 8 };
    function add(id, cfg) { var el = doc.getElementById(id); if (el) charts.push(new root.Chart(el, cfg)); }

    if (data.distribution) add("chartDistribution", { type: "doughnut", data: { labels: data.distribution.labels, datasets: [{ data: data.distribution.values, backgroundColor: data.distribution.colors ? data.distribution.colors.map(function (k) { return C[k]; }) : [C.none, C.medium, C.critical], borderColor: C.surface, borderWidth: 3 }] },
      options: { cutout: "68%", maintainAspectRatio: false, plugins: { legend: { display: false } } } });
    if (data.activity && !data.activity.total) add("chartActivity", { type: "bar", data: { labels: data.activity.labels, datasets: [{ label: "Checks", data: data.activity.values, backgroundColor: C.accent, borderRadius: 5, maxBarThickness: 22 }] },
      options: { maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: intTicks, grid: grid, border: { display: false } }, x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 8 } } } } });
    if (data.activity && data.activity.total) add("chartTxActivity", { type: "bar", data: { labels: data.activity.labels, datasets: [
        { label: "All transactions", data: data.activity.total, backgroundColor: C.info, borderRadius: 4, maxBarThickness: 18 },
        { label: "Flagged", data: data.activity.flagged, backgroundColor: C.critical, borderRadius: 4, maxBarThickness: 18 }] },
      options: { maintainAspectRatio: false, plugins: { legend: { position: "bottom", labels: { usePointStyle: true, boxWidth: 8 } } }, scales: { y: { beginAtZero: true, ticks: intTicks, grid: grid, border: { display: false } }, x: { stacked: false, grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 8 } } } } });
    if (data.types) add("chartTypes", { type: "bar", data: { labels: data.types.labels, datasets: [
        { label: "Checked", data: data.types.total, backgroundColor: C.info, borderRadius: 5, maxBarThickness: 36 }, { label: "Flagged", data: data.types.flagged, backgroundColor: C.medium, borderRadius: 5, maxBarThickness: 36 }] },
      options: { maintainAspectRatio: false, plugins: { legend: { position: "bottom", labels: { boxWidth: 10, boxHeight: 10, usePointStyle: true } } }, scales: { y: { beginAtZero: true, ticks: intTicks, grid: grid, border: { display: false } }, x: { grid: { display: false } } } } });
    if (data.hourly) add("chartHourly", { type: "bar", data: { labels: data.hourly.map(function (_, h) { return String(h).padStart(2, "0"); }), datasets: [{ label: "Transactions", data: data.hourly, backgroundColor: C.accent, borderRadius: 3 }] },
      options: { maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: intTicks, grid: grid, border: { display: false } }, x: { grid: { display: false }, title: { display: true, text: "Hour of day" } } } } });
    if (data.amountBins && data.amountBins.counts.length) add("chartAmounts", { type: "bar", data: { labels: data.amountBins.labels, datasets: [{ label: "Transactions", data: data.amountBins.counts, backgroundColor: C.info, borderRadius: 4 }] },
      options: { maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: intTicks, grid: grid, border: { display: false } }, x: { grid: { display: false }, ticks: { maxRotation: 40, font: { size: 10 } } } } } });
  }
  build();
  doc.addEventListener("sn-theme", function () { setTimeout(build, 30); });  // redraw with the new theme's colours
})(window);
