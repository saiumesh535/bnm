/* bnm site — benchmark data & interactions. Data: benchmarks/three-way.json */
(function () {
  "use strict";

  var DATA = {
    bnm: { label: "bnm", color: "var(--bnm-color)" },
    volta: { label: "Volta 2.0.2", color: "var(--volta-color)" },
    mise: { label: "mise (shims)", color: "var(--mise-color)" }
  };

  /* ---- Theme toggle ---- */
  var root = document.documentElement;
  var themeToggle = document.getElementById("theme-toggle");
  var themeMeta = document.querySelector('meta[name="theme-color"]');

  function syncThemeUi() {
    var light = root.getAttribute("data-theme") === "light";
    if (themeToggle) {
      var label = light ? "Switch to dark theme" : "Switch to light theme";
      themeToggle.setAttribute("aria-label", label);
      themeToggle.setAttribute("title", label);
      themeToggle.setAttribute("aria-pressed", light ? "true" : "false");
    }
    if (themeMeta) themeMeta.setAttribute("content", light ? "#faf9f6" : "#08090c");
  }

  function applyTheme(theme, persist) {
    root.setAttribute("data-theme", theme);
    if (persist) {
      try { localStorage.setItem("bnm-theme", theme); } catch (e) {}
    }
    syncThemeUi();
  }

  if (themeToggle) {
    themeToggle.addEventListener("click", function () {
      applyTheme(root.getAttribute("data-theme") === "light" ? "dark" : "light", true);
    });
  }
  // Follow OS preference changes only if the user has not chosen a theme.
  if (window.matchMedia) {
    var mq = window.matchMedia("(prefers-color-scheme: light)");
    var onSchemeChange = function (e) {
      var saved = null;
      try { saved = localStorage.getItem("bnm-theme"); } catch (err) {}
      if (saved !== "light" && saved !== "dark") {
        root.setAttribute("data-theme", e.matches ? "light" : "dark");
        syncThemeUi();
      }
    };
    if (mq.addEventListener) mq.addEventListener("change", onSchemeChange);
    else if (mq.addListener) mq.addListener(onSchemeChange);
  }
  syncThemeUi();

  /* ---- Chart metrics ---- */
  var METRICS = {
    overhead: {
      title: "Added shim wall overhead",
      desc: "Extra wall time per node --version through a shim, over direct Node (ms, lower is better). Direct Node baseline: 9.65 ms.",
      unit: "ms",
      fmt: function (v) { return v.toFixed(2); },
      items: [
        { key: "bnm", value: 1.677, sub: "cmds" },
        { key: "volta", value: 2.409, sub: "" },
        { key: "mise", value: 7.82, sub: "" }
      ],
      note: "bnm adds 1.68 ms over direct Node, Volta 2.41 ms, mise shims 7.82 ms. These are medians on Node 22.14.0, warm cache, 40 runs. Node's own startup dominates all shim rows."
    },
    cpu: {
      title: "Added shim CPU per invocation",
      desc: "Extra user+system CPU per node --version through a shim, over direct Node (ms, lower is better). Direct Node baseline: 7.88 ms.",
      unit: "ms",
      fmt: function (v) { return v.toFixed(2); },
      items: [
        { key: "bnm", value: 1.142, sub: "" },
        { key: "volta", value: 2.315, sub: "" },
        { key: "mise", value: 6.79, sub: "" }
      ],
      note: "Measured from getrusage(RUSAGE_CHILDREN). bnm uses 1.14 ms added CPU vs Volta's 2.32 ms and mise's 6.79 ms — about 2× lower than Volta and 6× lower than mise shims."
    },
    rss: {
      title: "Peak manager RSS — which node",
      desc: "Maximum resident set size of a manager-only command (MB, lower is better). Excludes Node itself.",
      unit: "MB",
      fmt: function (v) { return v.toFixed(1); },
      items: [
        { key: "bnm", value: 2144 / 1024, sub: "2,144 KB" },
        { key: "volta", value: 7520 / 1024, sub: "7,520 KB" },
        { key: "mise", value: 19424 / 1024, sub: "19,424 KB" }
      ],
      note: "Peak RSS for `which node`. `list` is nearly identical: bnm 2,144 KB, Volta 7,520 KB, mise 19,728 KB. mise's default hook mode adds 20,304 KB for hook-env calculations (not shown above)."
    },
    size: {
      title: "CLI footprint on disk",
      desc: "Installed manager binaries (MB, lower is better). bnm is a single binary; its shims are copies of the same binary.",
      unit: "MB",
      fmt: function (v) { return v.toFixed(2); },
      items: [
        { key: "bnm", value: 0.90, sub: "898 KB" },
        { key: "volta", value: 22.3, sub: "11.9 + 10.4 MB" },
        { key: "mise", value: 176.0, sub: "" }
      ],
      note: "Volta is shown as CLI + shim binaries combined (22.3 MB). mise's 176 MB binary embeds backends for many tools — a different scope, not a defect. Installed Node 22.14.0 directories are near-identical (~176 MB). Size uses the current 898 KB release; timing/CPU/RSS charts were measured on the 866 KB benchmark build."
    }
  };

  var LABEL_OVERRIDE = {
    size: { volta: "Volta (CLI + shim)" }
  };

  function metricLabel(metricKey, item) {
    if (metricKey === "size" && item.key === "volta") return "Volta (CLI + shim)";
    return DATA[item.key].label;
  }

  var chartEl = document.getElementById("chart");
  var titleEl = document.getElementById("chart-title");
  var descEl = document.getElementById("chart-desc");
  var noteEl = document.getElementById("chart-note");

  function renderChart(metricKey) {
    var m = METRICS[metricKey];
    if (!m || !chartEl) return;
    titleEl.textContent = m.title;
    descEl.innerHTML = m.desc;
    var max = Math.max.apply(null, m.items.map(function (i) { return i.value; }));

    chartEl.innerHTML = m.items.map(function (item) {
      var pct = Math.max(3, (item.value / max) * 100);
      var meta = DATA[item.key];
      var label = metricLabel(metricKey, item);
      var valueText = m.fmt(item.value) + " " + m.unit;
      var sub = item.sub ? " <small>(" + item.sub + ")</small>" : "";
      return (
        '<div class="bar-row">' +
          '<span class="bar-name"><span class="swatch" style="background:' + meta.color + '"></span>' + label + '</span>' +
          '<div class="bar-track-wrap">' +
            '<div class="bar-track"><div class="bar-fill" style="--c:' + meta.color + '" data-w="' + pct.toFixed(1) + '"></div></div>' +
            '<span class="bar-val">' + valueText + sub + '</span>' +
          '</div>' +
        '</div>'
      );
    }).join("");

    // animate widths on next frame
    requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        var fills = chartEl.querySelectorAll(".bar-fill");
        for (var i = 0; i < fills.length; i++) {
          fills[i].style.width = fills[i].getAttribute("data-w") + "%";
        }
      });
    });

    noteEl.innerHTML = m.note;
  }

  document.querySelectorAll("[data-metric]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      document.querySelectorAll("[data-metric]").forEach(function (b) {
        b.setAttribute("aria-selected", b === btn ? "true" : "false");
      });
      renderChart(btn.getAttribute("data-metric"));
    });
  });

  /* ---- Full measurement tables ---- */
  var WALL_ROWS = [
    ["Direct node --version (no manager)", 9.654, 10.137, null, null, null, null],
    ["Project A shim — Node 22.14.0", 11.331, 11.762, 12.063, 12.324, 17.474, 17.955],
    ["Project B shim — Node 24.22.0", 11.87, 12.424, 12.844, 13.137, 18.426, 18.877],
    ["mise hook-env, cold calculation (A)", null, null, null, null, 8.328, 8.71],
    ["Resolve path — which node (mise: which)", 1.815, 1.996, 3.484, 3.89, 8.769, 9.283],
    ["List (mise: ls)", 1.843, 1.935, 3.731, 4.189, 9.084, 9.556],
    ["Version (--version)", 1.782, 1.929, 3.374, 3.684, 6.372, 7.097]
  ];

  var CPU_ROWS = [
    ["Direct node --version (no manager)", 7.88, 8.152, null, null, null, null],
    ["Project A shim — Node 22.14.0", 9.022, 9.347, 10.195, 10.508, 14.67, 15.034],
    ["Project B shim — Node 24.22.0", 9.666, 10.081, 10.783, 11.133, 15.36, 15.752],
    ["mise hook-env, cold calculation (A)", null, null, null, null, 6.728, 7.008],
    ["Resolve path — which node (mise: which)", 1.188, 1.215, 2.282, 2.407, 7.203, 7.579],
    ["List (mise: ls)", 1.213, 1.251, 2.536, 2.669, 7.445, 7.689],
    ["Version (--version)", 1.136, 1.182, 2.219, 2.4, 5.027, 5.249]
  ];

  var RSS_ROWS = [
    ["which node", 2144, 7520, 19424],
    ["list (mise: ls)", 2144, 7520, 19728],
    ["--version", 1952, 7328, 13808],
    ["mise hook-env (cold)", null, null, 20304]
  ];

  var SIZE_ROWS = [
    ["CLI binary (current bnm / volta)", 919804 / 1024, 12469288 / 1024, 184559168 / 1024],
    ["Shim launcher", "same binary", 10892408 / 1024, "uses CLI"],
    ["CLI + shim combined", 919804 / 1024, (12469288 + 10892408) / 1024, 184559168 / 1024],
    ["Installed Node 22.14.0 dir", 180156, 180908, 180160]
  ];

  var thead = document.querySelector("#bench-table thead");
  var tbody = document.querySelector("#bench-table tbody");

  function fmtCell(v, digits) {
    if (v === null || v === undefined) return "—";
    if (typeof v === "string") return v;
    return v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }

  function renderTable(kind) {
    if (!thead || !tbody) return;

    if (kind === "wall" || kind === "cpu") {
      var rows = kind === "wall" ? WALL_ROWS : CPU_ROWS;
      var unit = kind === "wall" ? "Wall ms (median / p95)" : "CPU ms (median / p95)";
      thead.innerHTML =
        "<tr>" +
          "<th>Workload</th>" +
          '<th class="num bnm">bnm</th>' +
          '<th class="num">Volta</th>' +
          '<th class="num">mise</th>' +
        "</tr>";
      tbody.innerHTML = rows.map(function (r) {
        function pair(m, p) {
          if (m === null) return "—";
          return m.toFixed(2) + " / " + p.toFixed(2);
        }
        return "<tr>" +
          "<td>" + r[0] + "</td>" +
          '<td class="num bnm">' + pair(r[1], r[2]) + "</td>" +
          '<td class="num">' + pair(r[3], r[4]) + "</td>" +
          '<td class="num">' + pair(r[5], r[6]) + "</td>" +
        "</tr>";
      }).join("");
      // sanity: unit unused, fine
    } else if (kind === "rss") {
      thead.innerHTML =
        "<tr>" +
          "<th>Manager-only command (KB, peak RSS)</th>" +
          '<th class="num bnm">bnm</th>' +
          '<th class="num">Volta</th>' +
          '<th class="num">mise</th>' +
        "</tr>";
      tbody.innerHTML = RSS_ROWS.map(function (r) {
        return "<tr>" +
          "<td>" + r[0] + "</td>" +
          '<td class="num bnm">' + (r[1] === null ? "—" : r[1].toLocaleString("en-US")) + "</td>" +
          '<td class="num">' + (r[2] === null ? "—" : r[2].toLocaleString("en-US")) + "</td>" +
          '<td class="num">' + (r[3] === null ? "—" : r[3].toLocaleString("en-US")) + "</td>" +
        "</tr>";
      }).join("");
    } else if (kind === "size") {
      thead.innerHTML =
        "<tr>" +
          "<th>Item (KB)</th>" +
          '<th class="num bnm">bnm</th>' +
          '<th class="num">Volta</th>' +
          '<th class="num">mise</th>' +
        "</tr>";
      tbody.innerHTML = SIZE_ROWS.map(function (r) {
        function cell(v) {
          if (typeof v === "string") return v;
          return v.toLocaleString("en-US", { maximumFractionDigits: 0 });
        }
        return "<tr>" +
          "<td>" + r[0] + "</td>" +
          '<td class="num bnm">' + cell(r[1]) + "</td>" +
          '<td class="num">' + cell(r[2]) + "</td>" +
          '<td class="num">' + cell(r[3]) + "</td>" +
        "</tr>";
      }).join("");
    }
  }

  document.querySelectorAll("[data-table]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      document.querySelectorAll("[data-table]").forEach(function (b) {
        b.setAttribute("aria-selected", b === btn ? "true" : "false");
      });
      renderTable(btn.getAttribute("data-table"));
    });
  });

  /* ---- Copy buttons ---- */
  function copyText(text, btn) {
    var done = function () {
      if (!btn) return;
      var old = btn.textContent;
      btn.textContent = "Copied";
      btn.classList.add("done");
      setTimeout(function () {
        btn.textContent = old;
        btn.classList.remove("done");
      }, 1600);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(function () { fallbackCopy(text, done); });
    } else {
      fallbackCopy(text, done);
    }
  }
  function fallbackCopy(text, cb) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch (e) {}
    document.body.removeChild(ta);
    cb();
  }

  document.querySelectorAll(".cmd").forEach(function (wrapEl) {
    var btn = wrapEl.querySelector(".copy");
    var code = wrapEl.querySelector("code");
    if (btn && code) {
      btn.addEventListener("click", function () { copyText(code.textContent, btn); });
    }
  });
  var qsBtn = document.querySelector("[data-copy-btn2]");
  var qsCode = document.getElementById("quickstart-code");
  if (qsBtn && qsCode) {
    qsBtn.addEventListener("click", function () { copyText(qsCode.innerText, qsBtn); });
  }
  var dropinBtn = document.querySelector("[data-copy-btn4]");
  var dropinCode = document.getElementById("dropin-code");
  if (dropinBtn && dropinCode) {
    dropinBtn.addEventListener("click", function () { copyText(dropinCode.innerText, dropinBtn); });
  }

  /* ---- Init ---- */
  renderChart("overhead");
  renderTable("wall");
})();
