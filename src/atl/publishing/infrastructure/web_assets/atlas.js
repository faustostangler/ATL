/* ATL Interactive 5-Axis Blueprint Code Atlas Cockpit
 * Powered by locally inlined Cytoscape.js, ELK.js (cytoscape-elk), and D3.js.
 * 100% offline, zero external CDN requests, safe DOM construction.
 */
(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const cyLib = typeof window.cytoscape === "function" ? window.cytoscape : null;
  const d3Lib = typeof window.d3 === "object" && window.d3 !== null ? window.d3 : null;
  let elkAvailable = false;

  if (cyLib && typeof window.cytoscapeElk === "function") {
    try {
      cyLib.use(window.cytoscapeElk);
      elkAvailable = true;
    } catch (err) {
      console.warn("cytoscape-elk registration failed, using fallback layout:", err);
    }
  }

  let cyInstance = null;
  let graphRenderGen = 0;
  let activeLayout = null;
  let activeElkWorker = null;
  let activeElkWorkerUrl = null;
  let lastBlueprintTopologyKey = null;
  let isProgrammaticViewport = false;
  let lastGraphViewportKey = null;
  let lastSemanticZoomTier = null;
  let semanticZoomRafId = null;

  const DENSE_GRAPH_DOI_THRESHOLD = 200;
  const DENSE_GRAPH_EDGE_THRESHOLD = 500;
  const DOI_NEIGHBORHOOD_HOPS = 2;

  // Map continuous Cytoscape camera zoom scale to discrete label detail tiers.
  function computeSemanticZoomTier(zoom) {
    const z = Number(zoom);
    if (!Number.isFinite(z) || z <= 0 || z < 0.35) return "minimal";
    if (z < 0.75) return "compact";
    return "full";
  }

  // Project a node's full multi-line label into the active semantic zoom tier.
  function formatLabelForZoomTier(data, tier) {
    const orig = data && data.origLabel !== undefined ? String(data.origLabel) : "";
    if (!orig) return "";
    if (tier === "full") return orig;
    const lines = orig.split("\n").map((l) => l.trim()).filter(Boolean);
    if (!lines.length) return orig;
    if (tier === "minimal") return lines[0];
    return lines.slice(0, 2).join("\n");
  }

  // Apply tier-based label density strictly when camera crosses a tier boundary.
  function applySemanticLabelZoom(cy) {
    if (!cy || (typeof cy.destroyed === "function" && cy.destroyed())) return null;
    const nextTier = computeSemanticZoomTier(typeof cy.zoom === "function" ? cy.zoom() : 1);
    if (nextTier === lastSemanticZoomTier) return nextTier;
    lastSemanticZoomTier = nextTier;
    const apply = () => {
      cy.nodes("[!isGroup]").forEach((n) => {
        const d = n.data() || {};
        if (d.origLabel !== undefined) {
          n.data("label", formatLabelForZoomTier(d, nextTier));
        }
      });
    };
    if (typeof cy.batch === "function") cy.batch(apply);
    else apply();
    return nextTier;
  }

  // Compute Degree-of-Interest (DOI) undirected BFS neighborhood around a focus or top-degree hub.
  function computeDoiNeighborhood(nodes, edges, focusId, maxHops = 2) {
    const nodeList = Array.isArray(nodes) ? nodes : [];
    const edgeList = Array.isArray(edges) ? edges : [];
    const idOf = (n) => (n && n.data && n.data.id !== undefined ? String(n.data.id) : (n && n.id !== undefined ? String(n.id) : ""));
    const allIds = [];
    const idSet = new Set();
    for (const n of nodeList) {
      const id = idOf(n);
      if (!id || idSet.has(id)) continue;
      idSet.add(id);
      allIds.push(id);
    }
    const totalCount = allIds.length;
    const requestedFocus = focusId !== null && focusId !== undefined && focusId !== "" ? String(focusId) : null;
    if (totalCount <= DENSE_GRAPH_DOI_THRESHOLD) {
      return {
        visibleIds: new Set(allIds),
        focusId: requestedFocus && idSet.has(requestedFocus) ? requestedFocus : (allIds[0] || null),
        totalCount,
        visibleCount: totalCount,
        active: false,
      };
    }

    // Build undirected adjacency map and degree counts restricted to candidate nodes.
    const adj = new Map();
    for (const id of allIds) adj.set(id, new Set());
    for (const e of edgeList) {
      const src = e && e.data && e.data.source !== undefined ? String(e.data.source) : (e && e.source !== undefined ? String(e.source) : "");
      const tgt = e && e.data && e.data.target !== undefined ? String(e.data.target) : (e && e.target !== undefined ? String(e.target) : "");
      if (!src || !tgt || src === tgt || !idSet.has(src) || !idSet.has(tgt)) continue;
      adj.get(src).add(tgt);
      adj.get(tgt).add(src);
    }

    // Choose explicit focusId when present; otherwise pick highest undirected degree hub (lexicographic tie-break).
    let chosenFocus = requestedFocus && idSet.has(requestedFocus) ? requestedFocus : null;
    if (!chosenFocus) {
      let bestDeg = -1;
      for (const id of allIds) {
        const deg = adj.get(id).size;
        if (deg > bestDeg || (deg === bestDeg && (chosenFocus === null || id < chosenFocus))) {
          bestDeg = deg;
          chosenFocus = id;
        }
      }
    }

    // Run breadth-first search up to maxHops around chosenFocus.
    const visibleIds = new Set();
    const hops = Math.max(0, Number.isFinite(Number(maxHops)) ? Number(maxHops) : 2);
    if (chosenFocus !== null) {
      const queue = [[chosenFocus, 0]];
      visibleIds.add(chosenFocus);
      let head = 0;
      while (head < queue.length) {
        const [cur, depth] = queue[head++];
        if (depth >= hops) continue;
        const neighbors = adj.get(cur);
        if (!neighbors) continue;
        for (const nb of neighbors) {
          if (visibleIds.has(nb)) continue;
          visibleIds.add(nb);
          queue.push([nb, depth + 1]);
        }
      }
    }

    return {
      visibleIds,
      focusId: chosenFocus,
      totalCount,
      visibleCount: visibleIds.size,
      active: true,
    };
  }

  // Update the explicit DOI density disclosure banner without silent filtering.
  function updateDoiDensityBanner(totalCount, visibleCount, doiActive, showAll) {
    const banner = document.getElementById("doi-density-banner");
    const textEl = document.getElementById("doi-density-text");
    const btn = document.getElementById("btn-doi-show-all");
    if (!banner || !textEl || !btn) return;
    if (!doiActive) {
      banner.hidden = true;
      textEl.textContent = "";
      return;
    }
    banner.hidden = false;
    if (showAll) {
      textEl.textContent = `Showing all ${totalCount} of ${totalCount} nodes (full graph)`;
      btn.textContent = "Use DOI focus";
    } else {
      textEl.textContent = `Showing ${visibleCount} of ${totalCount} nodes (DOI 2-hop neighborhood)`;
      btn.textContent = `Show all ${totalCount}`;
    }
  }

  const SINGLE_KEY_SHORTCUTS_STORAGE_KEY = "atl_disable_single_key_shortcuts_v1";

  // Return platform-adaptive Quick Search shortcut label ("Cmd+K" on Apple, "Ctrl+K" elsewhere).
  function getQuickSearchShortcutLabel(nav) {
    const targetNav = nav || (typeof navigator !== "undefined" ? navigator : null);
    if (!targetNav) return "Ctrl+K";
    const platform = String(
      (targetNav.userAgentData && targetNav.userAgentData.platform) ||
      targetNav.platform ||
      targetNav.userAgent ||
      ""
    );
    return /mac|iphone|ipad|ipod/i.test(platform) ? "Cmd+K" : "Ctrl+K";
  }

  function applyPlatformShortcutLabels() {
    const label = getQuickSearchShortcutLabel();
    document.querySelectorAll('[data-shortcut-label="quick-search"]').forEach((node) => {
      node.textContent = label;
    });
  }

  function isSingleKeyShortcutsDisabled() {
    try {
      return window.localStorage.getItem(SINGLE_KEY_SHORTCUTS_STORAGE_KEY) === "true";
    } catch (_err) {
      return false;
    }
  }

  function setSingleKeyShortcutsDisabled(disabled) {
    try {
      window.localStorage.setItem(SINGLE_KEY_SHORTCUTS_STORAGE_KEY, disabled ? "true" : "false");
    } catch (_err) { /* ignore storage errors */ }
  }

  // Resolve global cockpit keyboard shortcut without 1..6 vs 0..3 collision.
  function resolveCockpitShortcutAction(e, activeTab, disableSingleKey) {
    if (!e || typeof e.key !== "string") return null;
    const key = e.key;
    const lower = key.toLowerCase();
    const hasCtrlOrMeta = Boolean(e.ctrlKey || e.metaKey);
    const hasAlt = Boolean(e.altKey);

    // Modifier shortcuts stay active even when single-key shortcuts are disabled (SC 2.1.4).
    if (hasCtrlOrMeta && lower === "k") {
      return { type: "search" };
    }
    if (hasAlt && !hasCtrlOrMeta && key === "ArrowLeft") {
      return { type: "history", delta: -1 };
    }
    if (hasAlt && !hasCtrlOrMeta && key === "ArrowRight") {
      return { type: "history", delta: 1 };
    }
    if (hasAlt && !hasCtrlOrMeta && /^[1-6]$/.test(key)) {
      const panelMap = ["panel-graph", "panel-treemap", "panel-dsm", "panel-tree", "panel-analytics", "panel-investigate"];
      return { type: "tab", panel: panelMap[Number(key) - 1] };
    }

    // Navigation keys that are not single-character shortcuts.
    if (!hasCtrlOrMeta && !hasAlt && key === "ArrowLeft") {
      return { type: "commit", delta: -1 };
    }
    if (!hasCtrlOrMeta && !hasAlt && key === "ArrowRight") {
      return { type: "commit", delta: 1 };
    }
    if (!hasCtrlOrMeta && !hasAlt && key === "Home") {
      return { type: "endpoint", which: "first" };
    }
    if (!hasCtrlOrMeta && !hasAlt && key === "End") {
      return { type: "endpoint", which: "last" };
    }

    // Unmodified single-key shortcuts gated by SC 2.1.4 preference.
    if (disableSingleKey || hasCtrlOrMeta || hasAlt) {
      return null;
    }
    if (key === "/") {
      return { type: "search" };
    }
    if (key === "?") {
      return { type: "help" };
    }
    if (key === " ") {
      return { type: "play" };
    }
    if (/^[0-3]$/.test(key) && activeTab === "panel-graph") {
      return { type: "zoom", level: Number(key) };
    }
    return null;
  }

  function normCtx(value) {
    return String(value || "").replace(/^ctx:/, "");
  }

  // ── Safe DOM helpers ────────────────────────────────────────────────────────
  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v === null || v === undefined || v === false) continue;
        if (k === "className") node.className = String(v);
        else if (k === "text") node.textContent = String(v);
        else if (k.startsWith("on") && typeof v === "function") {
          node.addEventListener(k.slice(2).toLowerCase(), v);
        } else if (v === true) {
          node.setAttribute(k, "");
        } else {
          node.setAttribute(k, String(v));
        }
      }
    }
    for (const c of children) {
      if (c === null || c === undefined || c === false) continue;
      if (Array.isArray(c)) {
        for (const sub of c) {
          if (sub) node.appendChild(typeof sub === "string" ? document.createTextNode(sub) : sub);
        }
      } else {
        node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
      }
    }
    return node;
  }

  function svgEl(tag, attrs, ...children) {
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v === null || v === undefined || v === false) continue;
        node.setAttribute(k, String(v));
      }
    }
    for (const c of children) {
      if (c === null || c === undefined || c === false) continue;
      node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    }
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function announce(msg) {
    const region = document.getElementById("live-status");
    if (region) region.textContent = msg;
  }

  function clamp(val, lo, hi) {
    return Math.max(lo, Math.min(hi, val));
  }

  function trunc(str, max) {
    const s = String(str || "");
    return s.length > max ? s.slice(0, max - 1) + "…" : s;
  }

  function formatHumanDate(isoDate, fileTs) {
    const iso = typeof isoDate === "string" ? isoDate.trim() : "";
    if (iso) {
      const match = iso.match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]00:?00)?/i);
      if (match) {
        return match[3] ? `${match[1]} ${match[2]} UTC` : `${match[1]} ${match[2]}`;
      }
      const parsed = Date.parse(iso);
      if (Number.isFinite(parsed)) {
        const dt = new Date(parsed);
        const pad = (n) => String(n).padStart(2, "0");
        return `${dt.getUTCFullYear()}-${pad(dt.getUTCMonth() + 1)}-${pad(dt.getUTCDate())} ${pad(dt.getUTCHours())}:${pad(dt.getUTCMinutes())} UTC`;
      }
    }
    const rawNum = typeof fileTs === "number" ? fileTs : (typeof fileTs === "string" && /^\d+(?:\.\d+)?$/.test(fileTs.trim()) ? Number(fileTs.trim()) : NaN);
    if (Number.isFinite(rawNum) && rawNum > 0) {
      const ms = rawNum < 1e12 ? rawNum * 1000 : rawNum;
      const dt = new Date(ms);
      if (Number.isFinite(dt.getTime())) {
        const pad = (n) => String(n).padStart(2, "0");
        return `${dt.getUTCFullYear()}-${pad(dt.getUTCMonth() + 1)}-${pad(dt.getUTCDate())} ${pad(dt.getUTCHours())}:${pad(dt.getUTCMinutes())} UTC`;
      }
    }
    return "";
  }

  function formatByteSize(bytes) {
    const n = Number(bytes);
    if (!Number.isFinite(n) || n <= 0) return "0 B";
    if (n < 1024) return `${Math.round(n)} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
    return `${(n / (1024 * 1024 * 1024)).toFixed(1)} GB`;
  }

  function formatCacheSize(bytes, isCached) {
    const n = Number(bytes);
    if (Number.isFinite(n) && n > 0) {
      if (n < 1024) return `${Math.round(n)} B`;
      if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
      if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
      return `${(n / (1024 * 1024 * 1024)).toFixed(1)} GB`;
    }
    return isCached ? "Metadata missing" : "Not built";
  }

  /**
   * Formats a ratio metric with explicit denominator and insufficient-mass honesty.
   *
   * Preconditions: numerator and denominator are numeric values; unitLabel and minMass are optional.
   * Postconditions: returns "No denominator (0)" when denominator <= 0,
   *   "Insufficient mass (< minMass)" when minMass is positive and denominator < minMass,
   *   or "<pct>% (<numerator>/<denominator>[ <unitLabel>])" otherwise.
   */
  function formatMetricWithDenominator(numerator, denominator, unitLabel, minMass) {
    const den = Number(denominator);
    if (!Number.isFinite(den) || den <= 0) {
      return "No denominator (0)";
    }
    const minM = Number(minMass);
    if (Number.isFinite(minM) && minM > 0 && den < minM) {
      return `Insufficient mass (< ${minM})`;
    }
    const num = Number(numerator);
    const safeNum = Number.isFinite(num) ? num : 0;
    const pct = Math.round((safeNum / den) * 100);
    const unitSuffix = unitLabel ? ` ${unitLabel}` : "";
    return `${pct}% (${safeNum}/${den}${unitSuffix})`;
  }

  function validateRepoInput(raw) {
    const text = typeof raw === "string" ? raw.trim() : "";
    if (!text) return { ok: false, error: "Please enter a local path or remote Git URL." };
    if (/[\x00-\x1f\x7f]/.test(text)) return { ok: false, error: "Repository input must not contain control characters." };
    if (/\s/.test(text) && /^(https?|ssh|git):\/\//i.test(text)) {
      return { ok: false, error: "Remote URL must not contain whitespace." };
    }
    if (text.startsWith("-")) return { ok: false, error: "Repository path or URL cannot start with '-'." };
    if (/^file:\/\//i.test(text)) return { ok: false, error: "file:// URLs are blocked. Enter a local filesystem path instead." };
    if (/^ext::/i.test(text)) return { ok: false, error: "ext:: Git transports are not allowed." };
    if (/^https?:\/\//i.test(text)) {
      const m = text.match(/^https?:\/\/([^/\s]+)\/([^/\s]+)\/([^/\s]+?)(?:\.git)?\/?$/i);
      if (!m) return { ok: false, error: "Enter a full repository URL like https://github.com/owner/repo" };
      return { ok: true, kind: "remote", value: text };
    }
    if (/^git@[^:\s]+:[^/\s]+\/[^/\s]+(?:\.git)?$/i.test(text)) {
      return { ok: true, kind: "remote", value: text };
    }
    if (/^ssh:\/\/[^/\s]+\/[^/\s]+\/[^/\s]+(?:\.git)?\/?$/i.test(text)) {
      return { ok: true, kind: "remote", value: text };
    }
    if (/^[a-z][a-z0-9+.-]*:\/\//i.test(text)) {
      return { ok: false, error: "Unsupported URL scheme. Use HTTPS, SSH, git@, or a local path." };
    }
    return { ok: true, kind: "local", value: text };
  }

  function computeNodeSizeScale(items, metric, commit, edges) {
    const metaMap = {
      uniform: { label: "Uniform", unit: "" },
      loc: { label: "LOC", unit: "LOC" },
      complexity_max: { label: "Max CC", unit: "CC" },
      churn: { label: "All-Time Churn", unit: "commits" },
      recent_churn: { label: "Recent Churn", unit: "commits" },
      symbols: { label: "Symbols", unit: "symbols" },
      fan_in: { label: "Fan-In", unit: "deps" },
      fan_out: { label: "Fan-Out", unit: "deps" },
      doc_coverage: { label: "Doc Coverage", unit: "%" },
      mapped_tests: { label: "Mapped Tests", unit: "tests" },
    };
    const key = metaMap[metric] ? metric : "uniform";
    const meta = metaMap[key];
    const valuesById = new Map();
    const list = Array.isArray(items) ? items : [];

    if (key === "uniform") {
      for (const item of list) {
        if (!item || !item.id) continue;
        valuesById.set(item.id, { value: null, unavailable: false, width: 215, height: 68 });
      }
      return { metric: key, label: meta.label, unit: meta.unit, min: 0, max: 0, available: true, valuesById };
    }

    const fanInCounts = new Map();
    const fanOutCounts = new Map();
    const edgeList = Array.isArray(edges) ? edges : [];
    for (const e of edgeList) {
      const s = e && (e.source || e[0]);
      const t = e && (e.target || e[1]);
      if (!s || !t || s === t) continue;
      fanOutCounts.set(s, (fanOutCounts.get(s) || 0) + 1);
      fanInCounts.set(t, (fanInCounts.get(t) || 0) + 1);
    }

    const rawValues = [];
    for (const item of list) {
      if (!item || !item.id) continue;
      let val = null;
      if (key === "loc") {
        if (typeof item.loc === "number" && Number.isFinite(item.loc)) val = item.loc;
      } else if (key === "complexity_max") {
        if (typeof item.complexity_max === "number" && Number.isFinite(item.complexity_max)) val = item.complexity_max;
        else if (typeof item.complexity === "number" && Number.isFinite(item.complexity)) val = item.complexity;
      } else if (key === "churn") {
        if (typeof item.churn === "number" && Number.isFinite(item.churn)) val = item.churn;
      } else if (key === "recent_churn") {
        if (typeof item.recent_churn_20 === "number" && Number.isFinite(item.recent_churn_20)) val = item.recent_churn_20;
        else if (typeof item.recent_churn === "number" && Number.isFinite(item.recent_churn)) val = item.recent_churn;
      } else if (key === "symbols") {
        if (typeof item.symbols === "number" && Number.isFinite(item.symbols)) val = item.symbols;
        else if (Array.isArray(item.classes) || Array.isArray(item.functions)) {
          const clsCount = Array.isArray(item.classes) ? item.classes.length : 0;
          const fnCount = Array.isArray(item.functions) ? item.functions.length : 0;
          const methCount = Array.isArray(item.classes)
            ? item.classes.reduce((acc, c) => acc + (Array.isArray(c.methods) ? c.methods.length : 0), 0)
            : 0;
          val = clsCount + fnCount + methCount;
        }
      } else if (key === "fan_in") {
        val = fanInCounts.get(item.id) || 0;
      } else if (key === "fan_out") {
        val = fanOutCounts.get(item.id) || 0;
      } else if (key === "doc_coverage") {
        if (typeof item.docstring_coverage === "number" && Number.isFinite(item.docstring_coverage)) {
          val = item.docstring_coverage <= 1 ? Math.round(item.docstring_coverage * 100) : Math.round(item.docstring_coverage);
        } else if (typeof item.doc_coverage === "number" && Number.isFinite(item.doc_coverage)) {
          val = item.doc_coverage <= 1 ? Math.round(item.doc_coverage * 100) : Math.round(item.doc_coverage);
        }
      } else if (key === "mapped_tests") {
        if (Array.isArray(item.mapped_tests)) val = item.mapped_tests.length;
        else if (typeof item.mapped_tests === "number" && Number.isFinite(item.mapped_tests)) val = item.mapped_tests;
      }

      if (val === null || !Number.isFinite(val)) {
        valuesById.set(item.id, { value: null, unavailable: true, width: 215, height: 68 });
      } else {
        rawValues.push({ id: item.id, value: val });
      }
    }

    if (!rawValues.length) {
      return { metric: key, label: meta.label, unit: meta.unit, min: null, max: null, available: false, valuesById };
    }

    let min = rawValues[0].value;
    let max = rawValues[0].value;
    for (const rv of rawValues) {
      if (rv.value < min) min = rv.value;
      if (rv.value > max) max = rv.value;
    }

    const span = max - min;
    for (const rv of rawValues) {
      const ratio = span > 0 ? Math.max(0, Math.min(1, (rv.value - min) / span)) : 0.5;
      const width = Math.round(195 + ratio * (310 - 195));
      const height = Math.round(62 + ratio * (112 - 62));
      valuesById.set(rv.id, { value: rv.value, unavailable: false, width, height });
    }

    return { metric: key, label: meta.label, unit: meta.unit, min, max, available: true, valuesById };
  }

  function getActiveGraphSizeScale(commit) {
    if (!commit) return computeNodeSizeScale([], state.graphSizeMetric, null, []);
    if (state.zoomLevel === 0) {
      const ctxs = getEffectiveContexts(commit).filter((c) => state.showStubs || (c.populated_files || 0) > 0);
      return computeNodeSizeScale(ctxs, state.graphSizeMetric, commit, (commit.edges && commit.edges.context_deps) || []);
    }
    if (state.zoomLevel === 1) {
      let mods = getVisibleModules(commit).filter((m) => state.showStubs || m.is_populated);
      if (state.scope.context) mods = mods.filter((m) => normCtx(m.context) === normCtx(state.scope.context));
      return computeNodeSizeScale(mods, state.graphSizeMetric, commit, (commit.edges && commit.edges.module_deps) || []);
    }
    if (state.zoomLevel === 2) {
      let mods = getVisibleModules(commit).filter((m) => state.showStubs || m.is_populated);
      if (state.scope.module) mods = mods.filter((m) => m.id === state.scope.module);
      else if (state.scope.context) mods = mods.filter((m) => normCtx(m.context) === normCtx(state.scope.context));
      const classes = [];
      for (const m of mods) for (const cls of m.classes || []) classes.push(cls);
      return computeNodeSizeScale(classes, state.graphSizeMetric, commit, (commit.edges && commit.edges.class_relations) || []);
    }
    let mods = getVisibleModules(commit).filter((m) => state.showStubs || m.is_populated);
    if (state.scope.module) mods = mods.filter((m) => m.id === state.scope.module);
    else if (state.scope.context) mods = mods.filter((m) => normCtx(m.context) === normCtx(state.scope.context));
    const callables = [];
    for (const m of mods) {
      for (const cls of m.classes || []) {
        if (state.scope.cls && cls.name !== state.scope.cls) continue;
        for (const meth of cls.methods || []) callables.push(meth);
      }
      if (!state.scope.cls) for (const fn of m.functions || []) callables.push(fn);
    }
    return computeNodeSizeScale(callables, state.graphSizeMetric, commit, (commit.edges && commit.edges.call_edges) || []);
  }

  function getCommitChurnState(commit) {
    let maxModChurn = 0;
    let maxCtxChurn = 0;
    for (const mod of (commit && commit.modules) || []) {
      const val = Number(mod.churn || 0);
      if (val > maxModChurn) maxModChurn = val;
    }
    for (const ctx of (commit && commit.contexts) || []) {
      const val = Number(ctx.churn || 0);
      if (val > maxCtxChurn) maxCtxChurn = val;
    }
    const maxChurn = Math.max(maxModChurn, maxCtxChurn);
    const available = maxChurn > 0;
    let reason = "";
    if (!available) {
      if ((commits || []).length <= 1) {
        reason = "Churn unavailable: repository snapshot has only 1 commit (no multi-commit modification history yet).";
      } else {
        reason = "Churn unavailable: commit file-change history was not indexed for this snapshot (e.g. shallow/API fallback or pre-Wave-15 cache). Click Rebuild to recompute churn.";
      }
    }
    return { available, maxChurn, reason };
  }

  // ── Load embedded payload (mutable for live workspace switching) ────────────
  const dataNode = document.getElementById("atlas-data");
  let initialPayload = { repo_name: "ATL", brand_mark: "ATL", root_pkg: "", repo_root: "", commits: [], lineage: {} };
  try {
    initialPayload = JSON.parse(dataNode ? dataNode.textContent || "{}" : "{}");
  } catch (err) {
    console.error("Failed to parse embedded atlas JSON:", err);
  }

  let payload = { repo_name: "ATL", brand_mark: "ATL", root_pkg: "", repo_root: "", commits: [], lineage: {}, documents: {} };
  let commits = [];
  let lineageMap = {};
  let documentsMap = {};
  let repoRoot = "";
  let branches = [];
  let defaultBranchObj = null;
  let defaultBranchName = "HEAD";
  let uiBound = false;
  let workspaceControlsBound = false;

  const workspaceState = {
    serverMode: false,
    projects: [],
    workspaceRoots: [],
    activeSlug: "",
    activeRepoPath: "",
    defaultRepo: "",
    loading: false,
    repertoireSort: "recent",
    repertoireSearch: "",
    renamingSlug: "",
    provisionalMetrics: false,
    payloadGeneration: 0,
    generationFetchInFlight: false,
    backfillWaitMessage: "",
    projectPollTimer: null,
    workspacePollTimer: null,
    progressPollTimer: null,
    activeAbortController: null,
    activeBuildSlug: "",
    lastLoadMeta: null,
    progressRunKey: "",
    maxProgressPct: 0,
    maxProgressCurrent: 0,
    stageMaxProgress: {},
  };

  function detectPayloadLanguages(rawPayload) {
    if (rawPayload && Array.isArray(rawPayload.languages) && rawPayload.languages.length > 0) {
      return rawPayload.languages.slice();
    }
    const extMap = {
      ".py": "Python",
      ".ts": "TypeScript",
      ".tsx": "TypeScript",
      ".js": "JavaScript",
      ".jsx": "JavaScript",
      ".go": "Go",
      ".rs": "Rust",
    };
    const counts = new Map();
    const commitList = (rawPayload && Array.isArray(rawPayload.commits)) ? rawPayload.commits : [];
    const latest = commitList.length > 0 ? commitList[commitList.length - 1] : null;
    const mods = (latest && Array.isArray(latest.modules)) ? latest.modules : [];
    for (const mod of mods) {
      const rp = String((mod && mod.repo_path) || "");
      const dotIdx = rp.lastIndexOf(".");
      if (dotIdx < 0) continue;
      const ext = rp.slice(dotIdx).toLowerCase();
      const lang = extMap[ext];
      if (lang) {
        counts.set(lang, (counts.get(lang) || 0) + 1);
      }
    }
    return Array.from(counts.entries())
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .map((entry) => entry[0]);
  }

  function isSelfViewPayload(rawPayload) {
    if (!rawPayload || typeof rawPayload !== "object") return false;
    return (
      String(rawPayload.root_pkg || "").toLowerCase() === "atl" ||
      String(rawPayload.repo_name || "").toLowerCase() === "atl"
    );
  }

  function detectCommitWave(commit) {
    if (!commit) return "";
    const subject = String(commit.subject || "");
    const waveMatch = subject.match(/\bwave[- ]?(\d+)\b/i);
    if (waveMatch) return `W${waveMatch[1]}`;
    if (/^merge\b/i.test(subject)) return "M";
    return "";
  }

  function renderTimelineMarkers() {
    const container = document.getElementById("timeline-markers");
    if (!container) return;
    clear(container);
    const indices = getActiveBranchIndices();
    if (!indices.length) return;

    const candidates = [];
    indices.forEach((globalIdx, pos) => {
      const c = commits[globalIdx];
      if (!c) return;
      const wave = detectCommitWave(c);
      const isEdge = pos === 0 || pos === indices.length - 1;
      if (wave || isEdge) {
        const shortDate = formatHumanDate(c.iso_date, c.file_ts).slice(5, 10) || String(c.iso_date || "").slice(5, 10);
        candidates.push({
          pos,
          commit: c,
          label: wave && wave !== "M" ? wave : (shortDate || `#${pos + 1}`),
        });
      }
    });

    if (!candidates.length) return;
    const maxMarkers = 7;
    let picked = candidates;
    if (candidates.length > maxMarkers) {
      picked = [];
      for (let i = 0; i < maxMarkers; i++) {
        const idx = Math.round((i * (candidates.length - 1)) / (maxMarkers - 1));
        picked.push(candidates[idx]);
      }
    }

    const seenPos = new Set();
    for (const item of picked) {
      if (seenPos.has(item.pos)) continue;
      seenPos.add(item.pos);
      const c = item.commit;
      const dateStr = formatHumanDate(c.iso_date, c.file_ts) || String(c.iso_date || "");
      const sha = c.short_sha || String(c.sha || "").slice(0, 7);
      container.appendChild(el("button", {
        type: "button",
        className: `timeline-marker-btn${item.pos === state.branchPos ? " is-active" : ""}`,
        title: `${dateStr} · ${sha} · ${c.subject || ""}`,
        text: item.label,
        onClick: () => {
          const step = item.pos - state.branchPos;
          if (step !== 0) stepCommit(step);
        },
      }));
    }
  }

  const VALID_INGESTION_STATES = new Set(["ready", "queued", "partial", "failed"]);

  function getCommitIngestionState(commit) {
    const raw = commit && typeof commit.ingestion_state === "string"
      ? commit.ingestion_state.trim().toLowerCase()
      : "ready";
    return VALID_INGESTION_STATES.has(raw) ? raw : "ready";
  }

  function formatEtaSeconds(etaSeconds) {
    if (etaSeconds === null || etaSeconds === undefined || typeof etaSeconds === "boolean") {
      return "ETA: measuring...";
    }
    const num = Number(etaSeconds);
    if (!Number.isFinite(num) || num < 0) {
      return "ETA: measuring...";
    }
    const rounded = Math.ceil(num);
    if (rounded < 60) return `ETA: ${rounded}s`;
    const mins = Math.floor(rounded / 60);
    const secs = rounded % 60;
    if (mins < 60) return secs > 0 ? `ETA: ${mins}m ${secs}s` : `ETA: ${mins}m`;
    const hours = Math.floor(mins / 60);
    const remMins = mins % 60;
    return `ETA: ${hours}h ${remMins}m`;
  }

  function formatProvisionalHistoricalSuffix(rawPayload) {
    if (!rawPayload || typeof rawPayload !== "object" || rawPayload.provisional_metrics !== true) {
      return "";
    }
    const summary = rawPayload.ingestion_summary && typeof rawPayload.ingestion_summary === "object"
      ? rawPayload.ingestion_summary
      : null;
    if (summary && Number.isFinite(Number(summary.known_commits)) && Number(summary.known_commits) > 0) {
      const ready = Number.isFinite(Number(summary.ready_commits)) ? Number(summary.ready_commits) : 0;
      const known = Number(summary.known_commits);
      return `Provisional (${ready}/${known} commits)`;
    }
    const list = Array.isArray(rawPayload.commits) ? rawPayload.commits : [];
    const total = list.length;
    const ready = list.filter((c) => {
      const st = c && typeof c.ingestion_state === "string" ? c.ingestion_state.trim().toLowerCase() : "ready";
      return !st || st === "ready";
    }).length;
    return `Provisional (${ready}/${total} commits)`;
  }

  function shouldAcceptPayloadGeneration(currentSlug, currentGen, responseSlug, responseGen) {
    const active = String(currentSlug || "").trim();
    const incoming = String(responseSlug || "").trim();
    if (!active || incoming !== active) return false;
    const curG = Number.isFinite(Number(currentGen)) ? Number(currentGen) : 0;
    const nextG = Number(responseGen);
    if (!Number.isFinite(nextG) || nextG <= 0) return false;
    return nextG > curG;
  }

  function formatDiffOptionLabel(commit, branchObj, posNumber) {
    const sha = (commit && (commit.short_sha || String(commit.sha || "").slice(0, 7))) || "unknown";
    const posPart = typeof posNumber === "number" && posNumber > 0 ? `#${posNumber}` : "";
    const branchCode = branchObj && branchObj.branch_code ? branchObj.branch_code : "";
    const branchName = branchObj && branchObj.name ? branchObj.name : "";
    const branchPart = branchCode ? `${branchCode} ${branchName}`.trim() : branchName;
    const subj = trunc((commit && commit.subject) || "", 30);
    return [sha, posPart, branchPart, subj].filter(Boolean).join(" · ");
  }

  function normalizeBranchesForPayload(rawPayload, commitList) {
    const rawList = Array.isArray(rawPayload && rawPayload.branches) && rawPayload.branches.length > 0
      ? rawPayload.branches
      : [
        {
          name: String((rawPayload && (rawPayload.default_branch || rawPayload.head_sha)) || "HEAD"),
          tip_sha: String((rawPayload && rawPayload.head_sha) || ""),
          full_tip_sha: "",
          is_default: true,
          is_current: true,
          commit_indices: commitList.map((_, i) => i),
          commit_count: commitList.length,
          unique_commit_count: 0,
        },
      ];

    const normalized = rawList.map((b) => {
      const validIndices = Array.isArray(b.commit_indices)
        ? b.commit_indices.filter((i) => typeof i === "number" && i >= 0 && i < commitList.length)
        : [];
      const tipCommit = validIndices.length > 0 ? commitList[validIndices[validIndices.length - 1]] : null;
      const fallbackTipTs = tipCommit && Number.isFinite(Number(tipCommit.file_ts))
        ? Number(tipCommit.file_ts)
        : 0;
      const tipTs = Number.isFinite(Number(b.tip_ts)) ? Number(b.tip_ts) : fallbackTipTs;
      return {
        name: String(b.name || "HEAD"),
        tip_sha: String(b.tip_sha || ""),
        full_tip_sha: String(b.full_tip_sha || ""),
        is_default: Boolean(b.is_default),
        is_current: Boolean(b.is_current),
        commit_indices: validIndices,
        commit_count: typeof b.commit_count === "number" ? b.commit_count : validIndices.length,
        unique_commit_count: typeof b.unique_commit_count === "number" ? b.unique_commit_count : 0,
        tip_ts: tipTs,
        branch_number: typeof b.branch_number === "number" && b.branch_number >= 1 ? b.branch_number : 0,
        branch_code: typeof b.branch_code === "string" && /^#b[1-9]\d*$/.test(b.branch_code) ? b.branch_code : "",
      };
    });

    const hasServerNumbers =
      normalized.every((b) => b.branch_number >= 1 && b.branch_code === `#b${b.branch_number}`) &&
      new Set(normalized.map((b) => b.branch_number)).size === normalized.length;

    if (!hasServerNumbers) {
      normalized.sort((a, b) => {
        if (b.tip_ts !== a.tip_ts) return b.tip_ts - a.tip_ts;
        const aDef = a.is_default ? 0 : 1;
        const bDef = b.is_default ? 0 : 1;
        if (aDef !== bDef) return aDef - bDef;
        return a.name.localeCompare(b.name);
      });
      normalized.forEach((b, idx) => {
        b.branch_number = idx + 1;
        b.branch_code = `#b${idx + 1}`;
      });
    } else {
      normalized.sort((a, b) => a.branch_number - b.branch_number);
    }

    return normalized;
  }

  function applyPayloadBindings(nextPayload) {
    payload = nextPayload && typeof nextPayload === "object"
      ? nextPayload
      : { repo_name: "ATL", brand_mark: "ATL", root_pkg: "", repo_root: "", commits: [], lineage: {} };
    commits = Array.isArray(payload.commits) ? payload.commits : [];
    lineageMap = payload.lineage && typeof payload.lineage === "object" ? payload.lineage : {};
    documentsMap = payload.documents && typeof payload.documents === "object" ? payload.documents : {};
    repoRoot = String(payload.repo_root || "");
    branches = normalizeBranchesForPayload(payload, commits);
    const tipIdxOf = (b) => (b && b.commit_indices && b.commit_indices.length
      ? b.commit_indices[b.commit_indices.length - 1]
      : -1);
    const readyHeadIdx = payload.head_sha
      ? commits.findIndex((c) => c && c.sha === payload.head_sha && c.ingestion_state === "ready")
      : -1;
    const isBranchTipReady = (b) => {
      const idx = tipIdxOf(b);
      return idx >= 0 && commits[idx] && commits[idx].ingestion_state === "ready";
    };
    defaultBranchObj =
      branches.find((b) => payload.default_branch && b.name === payload.default_branch) ||
      branches.find((b) => b.is_default) ||
      branches[0];

    // On partial payloads, prefer the branch owning the ready target HEAD so Blueprint Z0 is populated immediately.
    if (readyHeadIdx >= 0 && !isBranchTipReady(defaultBranchObj)) {
      const readyBranch =
        branches.find((b) => b.is_current && tipIdxOf(b) === readyHeadIdx) ||
        branches.find((b) => b.commit_indices && b.commit_indices.includes(readyHeadIdx));
      if (readyBranch) defaultBranchObj = readyBranch;
    }
    defaultBranchName = defaultBranchObj ? defaultBranchObj.name : "HEAD";
    const initialIndices = defaultBranchObj ? defaultBranchObj.commit_indices : [];
    const headPos = readyHeadIdx >= 0 ? initialIndices.indexOf(readyHeadIdx) : -1;
    const initialBranchPos = headPos >= 0 ? headPos : Math.max(0, initialIndices.length - 1);
    const initialCommitIndex = initialIndices.length ? initialIndices[initialBranchPos] : 0;
    return { initialIndices, initialBranchPos, initialCommitIndex };
  }

  const bootBounds = applyPayloadBindings(initialPayload);

  // ── Semantic Blueprint Palette ──────────────────────────────────────────────
  const PALETTE = {
    hero: { fill: "#1e293b", stroke: "#0f172a", text: "#ffffff", style: "solid" },
    amber: { fill: "#fef3c7", stroke: "#f59e0b", text: "#451a03", style: "solid" },
    purple: { fill: "#f3e8ff", stroke: "#a855f7", text: "#3b0764", style: "solid" },
    blue: { fill: "#e0f2fe", stroke: "#3b82f6", text: "#0f172a", style: "solid" },
    green: { fill: "#dcfce7", stroke: "#22c55e", text: "#14532d", style: "solid" },
    teal: { fill: "#ccfbf1", stroke: "#14b8a6", text: "#134e4a", style: "solid" },
    rose: { fill: "#ffe4e6", stroke: "#f43f5e", text: "#881337", style: "solid" },
    slate: { fill: "#f8fafc", stroke: "#94a3b8", text: "#475569", style: "dashed" },
  };

  function zoneColor(zone, kind) {
    const z = String(zone || "").toLowerCase();
    if (z.includes("kernel") || z.includes("shared") || z.includes("core")) return PALETTE.amber;
    if (z.includes("contract") || z.includes("meta") || z.includes("port") || z.includes("schema")) return PALETTE.purple;
    if (z.includes("export") || z.includes("adapter") || z.includes("output") || z.includes("infra")) return PALETTE.teal;
    if (z.includes("runtime") || z.includes("service") || z.includes("engine") || z.includes("layer")) return PALETTE.blue;
    if (z.includes("test") || z.includes("domain")) return PALETTE.green;
    if (z.includes("stub")) return PALETTE.slate;
    if (kind === "class") return PALETTE.purple;
    if (kind === "method" || kind === "function") return PALETTE.blue;
    return PALETTE.blue;
  }

  const HOTSPOT_BAND_PALETTE = {
    zero_cc_or_low_mass: { fill: "#f1f5f9", stroke: "#94a3b8", text: "#475569", style: "dashed" },
    cool: { fill: "#dbeafe", stroke: "#3b82f6", text: "#1e3a8a", style: "solid" },
    warm: { fill: "#fef3c7", stroke: "#f59e0b", text: "#451a03", style: "solid" },
    hot: { fill: "#fed7aa", stroke: "#ea580c", text: "#7c2d12", style: "solid" },
    critical: { fill: "#ffe4e6", stroke: "#e11d48", text: "#881337", style: "solid" },
  };

  function getHotspotChurnValue(entity) {
    // Prefer the explicit 20-commit window metric when available.
    if (entity && typeof entity.recent_churn_20 === "number" && Number.isFinite(entity.recent_churn_20)) {
      return {
        value: entity.recent_churn_20,
        windowLabel: "Last 20 commits",
        isFallback: false,
      };
    }

    // Fall back explicitly to all-time churn so the legend can disclose the substitution.
    return {
      value: Number((entity && entity.churn) || 0),
      windowLabel: "All-time churn fallback (recent_churn_20 unavailable)",
      isFallback: true,
    };
  }

  function getHotspotMaxCc(entity, kind) {
    if (!entity || typeof entity !== "object") return 0;

    // Contexts always use true maximum single-callable CC, never complexity_sum.
    if (kind === "context" || kind === "module") {
      const val = Number(entity.complexity_max);
      return Number.isFinite(val) && val > 0 ? val : 0;
    }

    const val = Number(entity.complexity);
    return Number.isFinite(val) && val > 0 ? val : 0;
  }

  function computeHotspotScore(entity, kind) {
    const churnInfo = getHotspotChurnValue(entity);
    const maxCc = getHotspotMaxCc(entity, kind);
    return {
      score: churnInfo.value * maxCc,
      churn: churnInfo.value,
      maxCc,
      windowLabel: churnInfo.windowLabel,
      isFallback: churnInfo.isFallback,
    };
  }

  function formatMaxCcOwner(owner) {
    if (!owner || typeof owner !== "object") return "";
    const parts = [];
    if (owner.symbol) parts.push(String(owner.symbol));
    if (owner.file) {
      const linePart = typeof owner.line === "number" && owner.line > 0 ? `:${owner.line}` : "";
      parts.push(`${owner.file}${linePart}`);
    }
    if (typeof owner.cc === "number" && Number.isFinite(owner.cc)) {
      parts.push(`CC ${owner.cc}`);
    }
    return parts.join(" · ");
  }

  // Wave 35: Format enriched Max CC owner summary for clickable Inspector row.
  function formatMaxCcOwnerDetail(owner) {
    if (!owner || typeof owner !== "object") return "";
    const parts = [];
    if (owner.symbol) parts.push(String(owner.symbol));
    if (typeof owner.max_nesting_depth === "number" && Number.isFinite(owner.max_nesting_depth)) {
      parts.push(`nesting ${owner.max_nesting_depth}`);
    }
    if (typeof owner.loc === "number" && Number.isFinite(owner.loc)) {
      parts.push(`LOC ${owner.loc}`);
    }
    if (typeof owner.churn === "number" && Number.isFinite(owner.churn)) {
      parts.push(`churn ${owner.churn}`);
    }
    if (owner.last_touch_date) {
      parts.push(String(owner.last_touch_date));
    }
    return parts.join(" · ");
  }

  // Wave 35: Format cyclomatic complexity bucket counts into compact summary.
  function formatCcBucketsSummary(buckets) {
    if (!buckets || typeof buckets !== "object") return "N/A";
    const defs = [
      ["1_5", "1–5"],
      ["6_10", "6–10"],
      ["11_20", "11–20"],
      ["21_30", "21–30"],
      ["gt_30", ">30"],
    ];
    const parts = [];
    let hasAny = false;
    for (const [key, label] of defs) {
      const raw = buckets[key];
      const count = typeof raw === "number" && Number.isFinite(raw) ? raw : 0;
      if (raw !== undefined && raw !== null) hasAny = true;
      parts.push(`${label}: ${count}`);
    }
    return hasAny ? parts.join(" · ") : "N/A";
  }

  // Wave 35: Format neutral structural instability ratio Ce / (Ca + Ce).
  function formatInstability(value) {
    if (value === null || value === undefined) return "N/A";
    const num = Number(value);
    if (!Number.isFinite(num)) return "N/A";
    return num.toFixed(2);
  }

  // Wave 35: Map Z2 class cohesion status code to neutral human label.
  function formatCohesionStatusLabel(status) {
    const key = String(status || "").trim();
    switch (key) {
      case "measured":
        return "Measured";
      case "na_dataclass":
        return "N/A · Dataclass / data container";
      case "na_protocol_or_abc":
        return "N/A · Protocol / ABC";
      case "na_enum":
        return "N/A · Enum";
      case "na_insufficient_methods":
        return "N/A · Insufficient methods (< 2)";
      case "na_stub_or_generated":
        return "N/A · Stub / generated";
      case "partial_dynamic":
        return "N/A · Dynamic attribute access";
      default:
        return "N/A";
    }
  }

  // Wave 35: Format median inter-change interval anchored to snapshot history.
  function formatTemporalInterval(medianDays, intervalCount) {
    const count = typeof intervalCount === "number" && Number.isFinite(intervalCount) ? Math.max(0, Math.floor(intervalCount)) : 0;
    if (count < 1 || medianDays === null || medianDays === undefined) {
      return "N/A (< 2 touches)";
    }
    const med = Number(medianDays);
    if (!Number.isFinite(med)) {
      return "N/A (< 2 touches)";
    }
    return `${med.toFixed(1)} d (${count} ${count === 1 ? "interval" : "intervals"})`;
  }

  // Wave 35: Format integer day counts anchored to snapshot commit timestamp.
  function formatSnapshotDays(days) {
    if (days === null || days === undefined) return "N/A";
    const num = Number(days);
    if (!Number.isFinite(num)) return "N/A";
    return `${Math.max(0, Math.round(num))} d`;
  }

  // Wave 35: Format history completeness flag for neutral Inspector display.
  function formatHistoryCompleteness(status) {
    const key = String(status || "").trim().toLowerCase();
    if (key === "complete") return "Complete";
    if (key === "partial") return "Partial";
    if (key === "unavailable") return "Unavailable";
    return "N/A";
  }

  function classifyHotspotBand(churn, maxCc, loc, isStub, maxScore) {
    const c = Number(churn || 0);
    const cc = Number(maxCc || 0);
    const lines = Number(loc || 0);
    const stub = Boolean(isStub);
    if (cc <= 0 || lines < 10 || stub) {
      return "zero_cc_or_low_mass";
    }
    const score = c * cc;
    const denom = Number(maxScore || 0);
    const ratio = denom > 0 ? clamp(score / denom, 0, 1) : 0;
    if (ratio < 0.25) return "cool";
    if (ratio < 0.55) return "warm";
    if (ratio < 0.8) return "hot";
    return "critical";
  }

  function heatColor(score, maxScore) {
    const ratio = maxScore > 0 ? clamp(score / maxScore, 0, 1) : 0;
    if (ratio < 0.25) return HOTSPOT_BAND_PALETTE.cool;
    if (ratio < 0.55) return HOTSPOT_BAND_PALETTE.warm;
    if (ratio < 0.8) return HOTSPOT_BAND_PALETTE.hot;
    return HOTSPOT_BAND_PALETTE.critical;
  }

  // ── Wave 19a: Architecture Rules, 5-State Quality/Coverage & Commits ───────
  function getRuleEvaluationSummary(commit) {
    const raw =
      (commit && (commit.architecture_rules || commit.rule_evaluation)) ||
      (payload && (payload.architecture_rules || payload.rule_evaluation)) ||
      null;
    if (!raw || typeof raw !== "object" || raw.available === false) {
      return {
        hasRules: false,
        status: "unavailable",
        sources: [],
        violations: [],
        missingExpected: [],
        undeclaredEdges: [],
        edgeStateMap: new Map(),
        pillText: "No rules declared",
        pillClass: "pill pill-slate pill-btn rules-status-pill",
      };
    }

    const sources = Array.isArray(raw.sources)
      ? raw.sources.map((s) => String(s)).filter(Boolean)
      : (raw.source ? [String(raw.source)] : []);
    const violations = Array.isArray(raw.violations) ? raw.violations : [];
    const missingExpected = Array.isArray(raw.expected_missing)
      ? raw.expected_missing
      : (Array.isArray(raw.missing_expected) ? raw.missing_expected : []);
    const rawUndeclared = Array.isArray(raw.undeclared_edges)
      ? raw.undeclared_edges
      : (Array.isArray(raw.undeclared) ? raw.undeclared : []);
    const undeclaredEdges = rawUndeclared.slice();

    const edgeStateMap = new Map();
    const rawClassifications = raw.edge_classifications || raw.classifications || null;
    if (rawClassifications && typeof rawClassifications === "object") {
      for (const [key, val] of Object.entries(rawClassifications)) {
        if (val && typeof val === "object") {
          edgeStateMap.set(key, {
            state: String(val.state || "undeclared"),
            rule_name: val.rule_name || val.rule || "",
            rule_source: val.rule_source || val.source || "",
            evidences: Array.isArray(val.evidences) ? val.evidences : [],
          });
        } else if (typeof val === "string") {
          edgeStateMap.set(key, { state: val, rule_name: "", rule_source: "", evidences: [] });
        }
      }
    }
    if (Array.isArray(raw.edges)) {
      for (const edge of raw.edges) {
        if (!edge || typeof edge !== "object") continue;
        const k = `${edge.source || ""}->${edge.target || ""}`;
        if (k === "->") continue;
        const est = String(edge.state || "undeclared");
        edgeStateMap.set(k, {
          state: est,
          rule_name: edge.rule_name || edge.rule || "",
          rule_source: edge.rule_source || edge.source_file || "",
          evidences: Array.isArray(edge.evidences) ? edge.evidences : [],
        });
        if (!rawUndeclared.length && est === "undeclared") {
          undeclaredEdges.push(edge);
        }
      }
    }
    for (const v of violations) {
      const k = `${v.source || ""}->${v.target || ""}`;
      if (k !== "->") {
        edgeStateMap.set(k, {
          state: "forbidden",
          rule_name: v.rule_name || v.rule || "",
          rule_source: v.rule_source || v.source_file || "",
          evidences: Array.isArray(v.evidences) ? v.evidences : [],
        });
      }
    }
    for (const m of missingExpected) {
      const k = `${m.source || ""}->${m.target || ""}`;
      if (k !== "->") {
        edgeStateMap.set(k, {
          state: "expected_missing",
          rule_name: m.rule_name || m.rule || "",
          rule_source: m.rule_source || m.source_file || "",
          evidences: [],
        });
      }
    }

    const status = String(raw.status || "");
    const hasRules =
      status !== "unavailable" &&
      status !== "none" &&
      (raw.available === true ||
        Number(raw.rule_count || 0) > 0 ||
        sources.length > 0 ||
        violations.length > 0 ||
        missingExpected.length > 0 ||
        edgeStateMap.size > 0 ||
        status === "ok" ||
        status === "violations");

    let pillText = "No rules declared";
    let pillClass = "pill pill-slate pill-btn rules-status-pill";
    if (hasRules) {
      if (violations.length > 0 || missingExpected.length > 0) {
        const vWord = violations.length === 1 ? "violation" : "violations";
        pillText = `⚠ ${violations.length} ${vWord} · ${missingExpected.length} missing`;
        pillClass = "pill pill-rose pill-btn rules-status-pill";
      } else {
        pillText = `Rules: 0 violations (${undeclaredEdges.length} undeclared)`;
        pillClass = "pill pill-green pill-btn rules-status-pill";
      }
    }

    return {
      hasRules,
      status: hasRules ? (violations.length > 0 || missingExpected.length > 0 ? "violations" : "ok") : "unavailable",
      sources,
      violations,
      missingExpected,
      undeclaredEdges,
      edgeStateMap,
      pillText,
      pillClass,
    };
  }

  function getRuleClassificationForEdge(edgeKey, ruleEval) {
    const entry = ruleEval && ruleEval.edgeStateMap && ruleEval.edgeStateMap.get(edgeKey);
    const st = entry ? String(entry.state || "undeclared") : "undeclared";
    if (st === "allowed") {
      return {
        state: "allowed",
        label: "Allowed",
        pillClass: "pill-green",
        ruleName: entry.rule_name || "",
        ruleSource: entry.rule_source || "",
        evidences: Array.isArray(entry.evidences) ? entry.evidences : [],
      };
    }
    if (st === "forbidden") {
      return {
        state: "forbidden",
        label: "Forbidden Violation",
        pillClass: "pill-rose",
        ruleName: entry.rule_name || "",
        ruleSource: entry.rule_source || "",
        evidences: Array.isArray(entry.evidences) ? entry.evidences : [],
      };
    }
    if (st === "expected_present") {
      return {
        state: "expected_present",
        label: "Expected Present",
        pillClass: "pill-blue",
        ruleName: entry.rule_name || "",
        ruleSource: entry.rule_source || "",
        evidences: Array.isArray(entry.evidences) ? entry.evidences : [],
      };
    }
    if (st === "expected_missing") {
      return {
        state: "expected_missing",
        label: "Missing Expected",
        pillClass: "pill-purple",
        ruleName: entry.rule_name || "",
        ruleSource: entry.rule_source || "",
        evidences: [],
      };
    }
    return {
      state: "undeclared",
      label: "No rule declared",
      pillClass: "pill-slate",
      ruleName: "",
      ruleSource: "",
      evidences: [],
    };
  }

  const DEFAULT_QUALITY_RULES = {
    docstring_threshold: 0.8,
    coverage_threshold_pct: 80.0,
    coverage_field: "coverage_pct",
    complete_rule: "mapped tests > 0 AND docstring coverage >= 80% (or coverage_pct >= 80%)",
  };

  function getQualityRules(commit) {
    const raw = (commit && commit.quality_rules) || (payload && payload.quality_rules) || null;
    if (!raw || typeof raw !== "object") {
      return Object.assign({}, DEFAULT_QUALITY_RULES);
    }

    // Read thresholds and canonical coverage field directly from commit.quality_rules.
    const docThreshold = typeof raw.docstring_threshold === "number" && Number.isFinite(raw.docstring_threshold)
      ? raw.docstring_threshold
      : DEFAULT_QUALITY_RULES.docstring_threshold;
    const covThresholdPct = typeof raw.coverage_threshold_pct === "number" && Number.isFinite(raw.coverage_threshold_pct)
      ? raw.coverage_threshold_pct
      : DEFAULT_QUALITY_RULES.coverage_threshold_pct;
    const covField = typeof raw.coverage_field === "string" && raw.coverage_field.trim()
      ? raw.coverage_field.trim()
      : DEFAULT_QUALITY_RULES.coverage_field;
    const completeRule = typeof raw.complete_rule === "string" && raw.complete_rule.trim()
      ? raw.complete_rule.trim()
      : `mapped tests > 0 AND docstring coverage >= ${Math.round(docThreshold * 100)}% (or ${covField} >= ${Math.round(covThresholdPct)}%)`;

    return {
      docstring_threshold: docThreshold,
      coverage_threshold_pct: covThresholdPct,
      coverage_field: covField,
      complete_rule: completeRule,
    };
  }

  function getModuleCoveragePct(mod, rules) {
    if (!mod || typeof mod !== "object") return null;
    const fieldName = (rules && rules.coverage_field) || DEFAULT_QUALITY_RULES.coverage_field;
    const canonical = mod[fieldName];
    if (typeof canonical === "number" && Number.isFinite(canonical)) {
      return canonical;
    }
    if (typeof mod.coverage_pct === "number" && Number.isFinite(mod.coverage_pct)) {
      return mod.coverage_pct;
    }
    if (typeof mod.coverage_percent === "number" && Number.isFinite(mod.coverage_percent)) {
      return mod.coverage_percent;
    }
    if (typeof mod.line_coverage === "number" && Number.isFinite(mod.line_coverage)) {
      return mod.line_coverage <= 1 ? mod.line_coverage * 100 : mod.line_coverage;
    }
    return null;
  }

  function getCoverageSourceLabel(covMeta) {
    if (covMeta && covMeta.available) {
      const datePart = covMeta.measuredAt ? ` ${formatHumanDate(covMeta.measuredAt)}` : "";
      return `coverage artifact ${covMeta.source}${datePart}`;
    }
    return "static test mapping";
  }

  function getCoverageMetadata(commit) {
    const cov = (commit && commit.coverage) || (payload && payload.coverage) || null;
    if (!cov || typeof cov !== "object" || cov.status !== "available") {
      return {
        available: false,
        source: "",
        measuredAt: "",
        noteText: "No coverage report — static test mapping only",
      };
    }
    const source = String(cov.source || "coverage report");
    const measuredAt = cov.measured_at ? String(cov.measured_at) : "";
    const datePart = measuredAt ? ` · ${formatHumanDate(measuredAt)}` : "";
    return {
      available: true,
      source,
      measuredAt,
      noteText: `Coverage: ${source}${datePart}`,
    };
  }

  function classifyModuleQualityState(mod) {
    if (!mod || !mod.is_populated || mod.is_generated || mod.is_stub) {
      return {
        state: "not_applicable",
        label: "N/A (Stub / Generated)",
        pillClass: "pill-slate",
        palette: { fill: "#f8fafc", stroke: "#94a3b8", text: "#475569", style: "dashed" },
      };
    }
    const commitArg = arguments.length > 1 ? arguments[1] : null;
    const rules = typeof getQualityRules === "function"
      ? getQualityRules(commitArg)
      : { docstring_threshold: 0.8, coverage_threshold_pct: 80.0, coverage_field: "coverage_pct" };
    const paletteMap = {
      complete: {
        state: "complete",
        label: "Complete",
        pillClass: "pill-green",
        palette: { fill: "#dcfce7", stroke: "#22c55e", text: "#14532d", style: "solid" },
      },
      missing_tests: {
        state: "missing_tests",
        label: "Missing tests",
        pillClass: "pill-amber",
        palette: { fill: "#fef3c7", stroke: "#f59e0b", text: "#451a03", style: "solid" },
      },
      missing_docs: {
        state: "missing_docs",
        label: "Missing docs",
        pillClass: "pill-blue",
        palette: { fill: "#e0f2fe", stroke: "#3b82f6", text: "#0f172a", style: "solid" },
      },
      missing_both: {
        state: "missing_both",
        label: "Missing both",
        pillClass: "pill-rose",
        palette: { fill: "#ffe4e6", stroke: "#f43f5e", text: "#881337", style: "solid" },
      },
      not_applicable: {
        state: "not_applicable",
        label: "N/A (Stub / Generated)",
        pillClass: "pill-slate",
        palette: { fill: "#f8fafc", stroke: "#94a3b8", text: "#475569", style: "dashed" },
      },
    };
    const explicitState = typeof mod.quality_status === "string"
      ? mod.quality_status
      : (typeof mod.quality_state === "string" ? mod.quality_state : "");
    if (explicitState && paletteMap[explicitState]) {
      return paletteMap[explicitState];
    }
    const covPct = typeof getModuleCoveragePct === "function"
      ? getModuleCoveragePct(mod, rules)
      : (typeof mod.coverage_pct === "number"
        ? mod.coverage_pct
        : (typeof mod.coverage_percent === "number"
          ? mod.coverage_percent
          : (typeof mod.line_coverage === "number" ? (mod.line_coverage <= 1 ? mod.line_coverage * 100 : mod.line_coverage) : null)));
    const hasTests =
      (Array.isArray(mod.mapped_tests) && mod.mapped_tests.length > 0) ||
      (typeof covPct === "number" && covPct > 0);
    const doc = Number(mod.docstring_coverage || 0);
    const docThreshold = rules.docstring_threshold;
    const meetsCov = typeof covPct === "number" && covPct >= rules.coverage_threshold_pct;
    if (hasTests && (doc >= docThreshold || meetsCov)) return paletteMap.complete;
    if (!hasTests && doc >= 0.4) return paletteMap.missing_tests;
    if (hasTests && doc < 0.4) return paletteMap.missing_docs;
    return paletteMap.missing_both;
  }

  function qualityColor(mod) {
    return classifyModuleQualityState(mod).palette;
  }

  function getCommitChangedFiles(commit) {
    const raw =
      (commit && (commit.changed_files || commit.files_changed || commit.diff_files)) || [];
    if (!Array.isArray(raw)) return [];
    return raw
      .map((entry) => {
        if (typeof entry === "string") {
          return { path: entry, status: "M", isSource: /\.(py|js|ts|tsx|jsx|go|rs|java|c|cpp|h|rb)$/i.test(entry) };
        }
        if (!entry || typeof entry !== "object") return null;
        const path = String(entry.path || entry.file_path || entry.repo_path || "");
        if (!path) return null;
        const rawStatus = String(entry.status || entry.change_type || "M").toUpperCase();
        const status = ["A", "M", "D", "R"].includes(rawStatus[0]) ? rawStatus[0] : "M";
        const isSource = /\.(py|js|ts|tsx|jsx|go|rs|java|c|cpp|h|rb)$/i.test(path);
        return { path, status, isSource };
      })
      .filter(Boolean);
  }

  function filterCommitsList(commitRows, query, author) {
    const q = String(query || "").trim().toLowerCase();
    const authorFilter = String(author || "all");
    return (Array.isArray(commitRows) ? commitRows : []).filter((c) => {
      if (!c) return false;
      const cAuthor = String(c.author || c.author_name || "Unknown");
      if (authorFilter !== "all" && cAuthor !== authorFilter) return false;
      if (!q) return true;
      const refs = Array.isArray(c.refs) ? c.refs.join(" ") : "";
      const files = getCommitChangedFiles(c).map((f) => f.path).join(" ");
      const haystack = `${cAuthor} ${c.sha || ""} ${c.short_sha || ""} ${c.subject || ""} ${refs} ${files}`.toLowerCase();
      return haystack.includes(q);
    });
  }

  function getCommitDeltaCounts(commit) {
    const d = (commit && (commit.symbol_delta || commit.delta)) || null;
    if (d && typeof d === "object") {
      return {
        added: Number(d.added || d.symbols_added || 0),
        modified: Number(d.modified || d.symbols_modified || 0),
        removed: Number(d.removed || d.symbols_removed || 0),
      };
    }
    const m = (commit && commit.metrics) || {};
    return {
      added: Number(m.symbols_added || m.added_symbols || 0),
      modified: Number(m.symbols_modified || m.modified_symbols || 0),
      removed: Number(m.symbols_removed || m.removed_symbols || 0),
    };
  }

  // ── Global 5-Axis State ─────────────────────────────────────────────────────
  const state = {
    activeBranch: defaultBranchName,
    branchPos: bootBounds.initialBranchPos,
    commitIndex: bootBounds.initialCommitIndex,
    mode: "snapshot", // "snapshot" | "diff"
    baseIndex: bootBounds.initialIndices.length > 1
      ? bootBounds.initialIndices[bootBounds.initialIndices.length - 2]
      : bootBounds.initialCommitIndex,
    targetIndex: bootBounds.initialCommitIndex,
    playing: false,
    playTimer: null,
    playSpeed: 1,
    timelineZoom: 1,
    timelineWaitMessage: "",
    payloadGeneration: 0,

    activeTab: "panel-graph",

    // Axis Z (Semantic Zoom)
    zoomLevel: 0, // 0: Contexts, 1: Modules, 2: Classes, 3: Call Graph
    graphSizeMetric: "uniform",
    showStubs: true,
    showExternalBoundary: false,
    includeGenerated: false,
    scope: { context: null, module: null, cls: null },
    viewportMemory: {},

    // Axis L (Analytical Lens)
    lens: "architecture", // architecture | diff | hotspots | quality | adr
    adrRef: "",

    // Axis F (Focus, Blast Radius & Document Reader)
    selected: null,
    selectedIds: [],
    selectedEdge: null,
    blastRadius: false,
    blastMode: "all", // "all" | "direct" | "upstream" | "downstream"
    blastScope: null, // { entityId: string, zoomLevel: number }
    z1DepFilter: "all", // "all" | "internal" | "cross" | "cycles"
    legendCategoryFilter: "",
    graphExpanded: false,
    doiShowAll: false,
    lastInspectorEntityId: null,
    collapsedZ1Contexts: new Set(),
    expandedDenseGroups: new Set(),
    showCyclesInInspector: false,
    showRulesInInspector: false,
    inspectorOpen: true,
    activeDocId: null,
    activeProjectDocKey: null,
    configStripCollapsed: false,
    docReturnState: null,
    diffDrawerOpen: true,

    // Tab-specific state
    treemapMetric: "loc",
    treemapScope: { context: null, module: null },
    dsmScope: "contexts",
    dsmContextFilter: "all",
    dsmSort: "context_layer",
    dsmSearch: "",
    dsmCyclesOnly: false,
    dsmViolationsOnly: false,
    selectedDsmCellKey: null,
    treeFilter: "",
    treeKindFilter: "all",
    treeSort: "name",
    treeExpanded: new Set(),
    attentionFilter: "all",
    hotspotWindow: "commits:20",
    hotspotCategoryFilter: "all",
    hotspotHideFrozen: false,
    lineageFilter: "",
    lineageState: "all",
    lineageSortCol: "last",
    lineageSortDir: "desc",
    lineageLimit: 100,
    commitsFilter: "",
    commitsAuthorFilter: "all",
    investigateMode: "query",
    persistenceFilter: "all",
    persistenceSearchQuery: "",
    eventsFilter: "all",
    eventsSearchQuery: "",
    errorsFilter: "all",
    errorsSearchQuery: "",
    concurrencyKinds: {
      async: true,
      thread: true,
      process: true,
      lock: true,
      shared: true,
    },
    concurrencySearchQuery: "",
    ownershipPeriod: "all",
    ownershipFilter: "all",
    ownershipSearchQuery: "",
    duplicationKindFilter: "all",
    duplicationHideGenerated: false,
    duplicationHideTest: false,
    duplicationHideAdapter: false,
    duplicationSelectedGroupId: "",
    duplicationOccIdxA: 0,
    duplicationOccIdxB: 1,
    uploadedRuntimeArtifact: null,
    runtimeStatusFilter: "all",
    runtimeSearchQuery: "",
    runtimeUploadError: "",
    querySpec: {
      entityKind: "module",
      combinator: "AND",
      clauses: [],
    },
    querySortCol: "name",
    querySortDir: "asc",
    queryLastResult: null,
    compareEntityAId: "",
    compareEntityBId: "",
    pathScope: "contexts",
    pathMode: "shortest",
    pathDirection: "forward",
    pathSourceId: "",
    pathTargetId: "",
    pathMaxDepth: 8,
    pathResult: null,
    pathSelectedIdx: 0,
    simScope: "contexts",
    simOp: "remove_node",
    simNodeId: "",
    simEdgeSource: "",
    simEdgeTarget: "",
    simReplacementTarget: "",
    simLastResult: null,
    notebookPins: [],
    notebookDrift: null,
    activeNotebookId: "",
    searchActiveIdx: 0,
    diffCache: null,
    diffCacheKey: "",
  };

  function getActiveBranch() {
    return branches.find((b) => b.name === state.activeBranch) || defaultBranchObj || branches[0];
  }

  function getActiveBranchIndices() {
    const branch = getActiveBranch();
    return branch && Array.isArray(branch.commit_indices) ? branch.commit_indices : [];
  }

  function getBranchTipIndex(branch) {
    if (!branch || !Array.isArray(branch.commit_indices) || !branch.commit_indices.length) {
      return Math.max(0, commits.length - 1);
    }
    return branch.commit_indices[branch.commit_indices.length - 1];
  }

  function getActiveCommit() {
    if (!commits.length) return null;
    const idx = state.mode === "diff" ? state.targetIndex : state.commitIndex;
    return commits[clamp(idx, 0, commits.length - 1)] || null;
  }

  function getBaseCommit() {
    if (!commits.length) return null;
    if (state.mode === "diff") return commits[clamp(state.baseIndex, 0, commits.length - 1)] || null;
    const indices = getActiveBranchIndices();
    if (state.branchPos > 0 && state.branchPos < indices.length) {
      return commits[indices[state.branchPos - 1]] || null;
    }
    return null;
  }

  // ── Client-Side Live Diff Engine (A <-> B) ──────────────────────────────────
  function computeDiff(base, target) {
    const key = `${base ? base.index : "none"}::${target ? target.index : "none"}`;
    if (state.diffCacheKey === key && state.diffCache) return state.diffCache;

    const moduleStatus = new Map();
    const symbolStatus = new Map();
    const addedModuleEdges = new Set();
    const addedContextEdges = new Set();
    const contextStatus = new Map();

    const baseMods = new Map(((base && base.modules) || []).map((m) => [m.id, m]));
    const targetMods = new Map(((target && target.modules) || []).map((m) => [m.id, m]));

    let added = 0;
    let modified = 0;
    let removed = 0;
    let symAdded = 0;
    let symModified = 0;
    let symRemoved = 0;
    const items = { added: [], modified: [], removed: [] };

    const collectModuleSymbolEntries = (mod) => {
      const entries = new Map();
      if (!mod) return entries;
      for (const cls of mod.classes || []) {
        entries.set(cls.id, { id: cls.id, name: cls.name, kind: "class", module: mod.id, context: mod.context, data: cls });
        for (const meth of cls.methods || []) {
          entries.set(meth.id, { id: meth.id, name: `${cls.name}.${meth.name}`, kind: "method", module: mod.id, context: mod.context, data: meth });
        }
      }
      for (const fn of mod.functions || []) {
        entries.set(fn.id, { id: fn.id, name: fn.name, kind: "function", module: mod.id, context: mod.context, data: fn });
      }
      return entries;
    };

    for (const [id, tm] of targetMods.entries()) {
      const bm = baseMods.get(id);
      if (!bm) {
        moduleStatus.set(id, "added");
        added += 1;
        items.added.push({ kind: "module", id: tm.id, name: tm.short_name || tm.module_name || tm.id, module: tm.id, context: tm.context, data: tm });
      } else if (
        bm.loc !== tm.loc ||
        bm.complexity_sum !== tm.complexity_sum ||
        (bm.classes || []).length !== (tm.classes || []).length ||
        (bm.functions || []).length !== (tm.functions || []).length
      ) {
        moduleStatus.set(id, "modified");
        modified += 1;
        items.modified.push({ kind: "module", id: tm.id, name: tm.short_name || tm.module_name || tm.id, module: tm.id, context: tm.context, data: tm });
      } else {
        moduleStatus.set(id, "unchanged");
      }

      const bSyms = collectModuleSymbols(bm);
      const tSyms = collectModuleSymbols(tm);
      const bSymEntries = collectModuleSymbolEntries(bm);
      const tSymEntries = collectModuleSymbolEntries(tm);
      for (const [sid, tsig] of tSyms.entries()) {
        if (!bSyms.has(sid)) {
          symbolStatus.set(sid, "added");
          symAdded += 1;
          const entry = tSymEntries.get(sid);
          if (entry) items.added.push(entry);
        } else if (bSyms.get(sid) !== tsig) {
          symbolStatus.set(sid, "modified");
          symModified += 1;
          const entry = tSymEntries.get(sid);
          if (entry) items.modified.push(entry);
        }
      }
      for (const sid of bSyms.keys()) {
        if (!tSyms.has(sid)) {
          symbolStatus.set(sid, "removed");
          symRemoved += 1;
          const entry = bSymEntries.get(sid);
          if (entry) items.removed.push(entry);
        }
      }
    }

    for (const [id, bm] of baseMods.entries()) {
      if (!targetMods.has(id)) {
        moduleStatus.set(id, "removed");
        removed += 1;
        items.removed.push({ kind: "module", id: bm.id, name: bm.short_name || bm.module_name || bm.id, module: bm.id, context: bm.context, data: bm });
        const bSymEntries = collectModuleSymbolEntries(bm);
        for (const [sid, entry] of bSymEntries.entries()) {
          symbolStatus.set(sid, "removed");
          symRemoved += 1;
          items.removed.push(entry);
        }
      }
    }

    for (const tm of (target && target.modules) || []) {
      const st = moduleStatus.get(tm.id);
      const ck = normCtx(tm.context);
      const prev = contextStatus.get(ck) || "unchanged";
      if (st === "added" && prev === "unchanged") contextStatus.set(ck, "added");
      else if (st === "modified" || (st === "added" && prev === "modified")) contextStatus.set(ck, "modified");
      else if (!contextStatus.has(ck)) contextStatus.set(ck, "unchanged");
    }

    const edgeKey = (e) => `${e.source || e[0]}->${e.target || e[1]}`;
    const bModEdges = new Set((((base && base.edges) || {}).module_deps || []).map(edgeKey));
    for (const e of (((target && target.edges) || {}).module_deps || [])) {
      const k = edgeKey(e);
      if (!bModEdges.has(k)) addedModuleEdges.add(k);
    }
    const bCtxEdges = new Set((((base && base.edges) || {}).context_deps || []).map(edgeKey));
    for (const e of (((target && target.edges) || {}).context_deps || [])) {
      const k = edgeKey(e);
      if (!bCtxEdges.has(k)) addedContextEdges.add(k);
    }

    const sameCommit = Boolean(base && target && base.index === target.index);
    const totalChanges = added + modified + removed + symAdded + symModified + symRemoved;
    const identicalTree = totalChanges === 0 && addedModuleEdges.size === 0 && addedContextEdges.size === 0;

    const result = {
      moduleStatus,
      contextStatus,
      symbolStatus,
      addedModuleEdges,
      addedContextEdges,
      counts: { added, modified, removed },
      symbolCounts: { added: symAdded, modified: symModified, removed: symRemoved },
      items,
      sameCommit,
      identicalTree,
    };
    state.diffCacheKey = key;
    state.diffCache = result;
    return result;
  }

  function collectModuleSymbols(mod) {
    const map = new Map();
    if (!mod) return map;
    for (const cls of mod.classes || []) {
      map.set(cls.id, `${cls.name}:${(cls.fields || []).length}:${(cls.methods || []).length}:${(cls.bases || []).join(",")}`);
      for (const m of cls.methods || []) {
        map.set(m.id, `${m.signature || ""}|${m.snippet || ""}`);
      }
    }
    for (const fn of mod.functions || []) {
      map.set(fn.id, `${fn.signature || ""}|${fn.snippet || ""}`);
    }
    return map;
  }

  function viewportKey() {
    return (
      "graph:z" +
      state.zoomLevel +
      ":" +
      (state.scope.context || "*") +
      ":" +
      (state.scope.module || "*") +
      ":" +
      (state.scope.cls || "*")
    );
  }

  function clearBlastRadiusIfOutOfScope(nextEntityId) {
    if (!state.blastRadius) return false;
    const mismatchZoom = !state.blastScope || state.blastScope.zoomLevel !== state.zoomLevel;
    const mismatchEntity =
      nextEntityId !== undefined && (!state.blastScope || state.blastScope.entityId !== nextEntityId);
    if (mismatchZoom || mismatchEntity) {
      state.blastRadius = false;
      state.blastScope = null;
      announce("Reach outlines cleared after changing zoom level or selection.");
      return true;
    }
    return false;
  }

  /**
   * Clears single selection, multi-selection, edge selection, and Blast Radius.
   *
   * Postconditions: restores Permanent Inspector to Project Home, strips Cytoscape
   *   selection/blast classes, syncs URL hash, and refreshes legend and scope controls.
   */
  function clearSelectionAndBlastRadius() {
    // Synchronize URL hash and refresh controls, legend, and Inspector (restoring Project Home).
    const hadSelection = Boolean(state.selected || (state.selectedIds && state.selectedIds.length) || state.selectedEdge || state.activeDocId);
    state.selected = null;
    state.selectedIds = [];
    state.selectedEdge = null;
    state.activeDocId = null;
    state.showCyclesInInspector = false;
    state.blastRadius = false;
    state.blastMode = "all";
    state.blastScope = null;

    // Remove selection and blast highlight classes from Cytoscape canvas when mounted.
    if (typeof cyInstance !== "undefined" && cyInstance && !cyInstance.destroyed()) {
      cyInstance.batch(() => {
        cyInstance.elements().removeClass(
          "is-selected blast-up-direct blast-up-trans blast-down-direct blast-down-trans blast-both blast-edge-up blast-edge-down dimmed"
        );
        cyInstance.nodes("[!isGroup]").forEach((n) => {
          const orig = n.data("origLabel");
          if (orig !== undefined) n.data("label", orig);
        });
        cyInstance.nodes("[?isGroup]").forEach((g) => {
          const orig = g.data("origLabel");
          if (orig !== undefined) g.data("label", orig);
        });
      });
    }

    // Synchronize URL hash and refresh controls, legend, and Inspector (restoring Project Home).
    if (typeof syncAtlasHashState === "function") syncAtlasHashState();
    if (typeof renderScopeControls === "function") renderScopeControls();
    if (typeof renderUniversalLegend === "function") {
      renderUniversalLegend(document.getElementById("universal-legend-bar"), state.activeTab, getActiveCommit());
    }
    if (typeof renderInspector === "function") renderInspector();
    if (hadSelection && typeof announce === "function") announce("Selection cleared.");
  }

  function isModuleGenerated(mod) {
    return Boolean(
      mod &&
        (mod.is_generated === true ||
          /(?:^|\/)(?:web_assets|vendor|dist|build|generated|__generated__)(?:\/|$)/i.test(
            String(mod.repo_path || "")
          ) ||
          /\.(?:min|bundle)\.(?:js|css)$/i.test(String(mod.repo_path || "")))
    );
  }

  function getVisibleModules(commit) {
    return ((commit && commit.modules) || []).filter(
      (m) => state.includeGenerated || !isModuleGenerated(m)
    );
  }

  function getExcludedAssetSummary(commit) {
    let count = 0;
    let loc = 0;
    for (const m of (commit && commit.modules) || []) {
      if (isModuleGenerated(m)) {
        count += 1;
        loc += Number(m.loc || 0);
      }
    }
    return { count, loc };
  }

  function pickMaxCcOwnerCandidate(current, candidate) {
    if (!candidate || typeof candidate !== "object") return current;
    const candCc = Number(candidate.cc || 0);
    if (!Number.isFinite(candCc) || candCc <= 0) return current;
    if (!current) return candidate;
    const currCc = Number(current.cc || 0);
    if (candCc !== currCc) return candCc > currCc ? candidate : current;
    const currKey = `${current.module || ""}|${current.symbol || ""}|${String(current.line || 0).padStart(8, "0")}`;
    const candKey = `${candidate.module || ""}|${candidate.symbol || ""}|${String(candidate.line || 0).padStart(8, "0")}`;
    return candKey < currKey ? candidate : current;
  }

  function getEffectiveContexts(commit) {
    const rawContexts = (commit && commit.contexts) || [];
    if (state.includeGenerated) return rawContexts;
    const visibleMods = getVisibleModules(commit);
    const byCtx = new Map();
    for (const m of visibleMods) {
      const key = normCtx(m.context);
      let agg = byCtx.get(key);
      if (!agg) {
        agg = {
          loc: 0,
          files: 0,
          populated_files: 0,
          complexity_sum: 0,
          complexity_max: 0,
          max_cc_owner: null,
        };
        byCtx.set(key, agg);
      }

      // Recompute context aggregates from visible modules only so hidden assets cannot leak into Max CC.
      agg.loc += Number(m.loc || 0);
      agg.files += 1;
      if (m.is_populated) agg.populated_files += 1;
      agg.complexity_sum += Number(m.complexity_sum || 0);
      const modMax = Number(m.complexity_max || 0);
      if (Number.isFinite(modMax) && modMax > agg.complexity_max) {
        agg.complexity_max = modMax;
      }
      agg.max_cc_owner = pickMaxCcOwnerCandidate(agg.max_cc_owner, m.max_cc_owner);
    }
    return rawContexts.map((c) => {
      const agg = byCtx.get(normCtx(c.id));
      if (!agg) {
        return Object.assign({}, c, {
          loc: 0,
          files: 0,
          populated_files: 0,
          complexity_sum: 0,
          complexity_max: 0,
          max_cc_owner: null,
        });
      }
      return Object.assign({}, c, agg);
    });
  }

  function formatModuleCC(mod) {
    const hasDeclaredCallables = Boolean(
      mod &&
        ((Array.isArray(mod.classes) && mod.classes.some((c) => (c.methods || []).length > 0)) ||
          (Array.isArray(mod.functions) && mod.functions.length > 0))
    );
    const rawSum = Number((mod && mod.complexity_sum) || 0);
    if (!mod || mod.has_callables === false || (!hasDeclaredCallables && rawSum === 0)) {
      return { sumText: "CC N/A", maxText: "CC N/A", value: 0, maxValue: 0, available: false };
    }
    const max = Number(mod.complexity_max || 0);
    return {
      sumText: "CC sum " + rawSum,
      maxText: "Max CC " + max,
      value: rawSum,
      maxValue: max,
      available: true,
    };
  }

  function isEntityPresentInCurrentView(entity, commit) {
    if (!entity || !commit) return false;
    if (state.activeTab === "panel-graph") {
      if (cyInstance && !cyInstance.destroyed() && cyInstance.elements().length > 0) {
        return cyInstance.getElementById(entity.id).length > 0;
      }
      if (state.zoomLevel === 0) return entity.kind === "context";
      if (state.zoomLevel === 1) {
        if (entity.kind !== "module") return false;
        return !state.scope.context || normCtx(entity.context) === normCtx(state.scope.context);
      }
      if (state.zoomLevel === 2) {
        if (entity.kind !== "class") return false;
        if (state.scope.module) return entity.module === state.scope.module;
        return !state.scope.context || normCtx(entity.context) === normCtx(state.scope.context);
      }
      return entity.kind === "method" || entity.kind === "function";
    }
    if (state.activeTab === "panel-treemap") {
      if (!state.treemapScope.context) {
        return entity.kind === "context" || entity.kind === "module";
      }
      if (!state.treemapScope.module) {
        if (entity.kind === "context") {
          return normCtx(entity.id) === normCtx(state.treemapScope.context);
        }
        return (
          (entity.kind === "module" || entity.kind === "class" || entity.kind === "function") &&
          normCtx(entity.context) === normCtx(state.treemapScope.context)
        );
      }
      if (entity.kind === "module") return entity.id === state.treemapScope.module;
      return (
        (entity.kind === "class" || entity.kind === "method" || entity.kind === "function") &&
        entity.module === state.treemapScope.module
      );
    }
    if (state.activeTab === "panel-dsm") {
      return (
        (state.dsmScope === "contexts" && entity.kind === "context") ||
        (state.dsmScope === "modules" && entity.kind === "module")
      );
    }
    if (state.activeTab === "panel-tree") {
      if (entity.kind === "context") {
        return (commit.contexts || []).some((c) => c.id === entity.id);
      }
      const mods = getVisibleModules(commit);
      if (entity.kind === "module") return mods.some((m) => m.id === entity.id);
      for (const m of mods) {
        for (const cls of m.classes || []) {
          if (entity.kind === "class" && cls.id === entity.id) return true;
          for (const meth of cls.methods || []) {
            if (entity.kind === "method" && meth.id === entity.id) return true;
          }
        }
        for (const fn of m.functions || []) {
          if (entity.kind === "function" && fn.id === entity.id) return true;
        }
      }
      return false;
    }
    if (state.activeTab === "panel-analytics") {
      return (
        entity.kind === "context" ||
        entity.kind === "module" ||
        entity.kind === "class" ||
        entity.kind === "method" ||
        entity.kind === "function"
      );
    }
    return true;
  }

  function renderIncludeGeneratedToggle() {
    const wrap = document.getElementById("include-generated-wrap");
    const chk = document.getElementById("chk-include-generated");
    const label = document.getElementById("include-generated-label");
    if (!wrap || !chk || !label) return;
    const commit = getActiveCommit();
    const excluded = getExcludedAssetSummary(commit);
    if (!excluded.count) {
      wrap.hidden = true;
      return;
    }
    wrap.hidden = false;
    chk.checked = Boolean(state.includeGenerated);
    const fileWord = excluded.count === 1 ? "file" : "files";
    const locStr = excluded.loc.toLocaleString("en-US");
    const stateWord = state.includeGenerated ? "shown" : "hidden";
    label.textContent = `Include assets/generated (${excluded.count} ${fileWord} · ${locStr} LOC ${stateWord})`;
  }

  const EFFECT_CATEGORY_META = {
    read: { icon: "📖", label: "READ", shortLabel: "READ", fill: "#e0f2fe", stroke: "#0284c7", text: "#0c4a6e" },
    write: { icon: "✎", label: "WRITE", shortLabel: "WRITE", fill: "#fef3c7", stroke: "#d97706", text: "#78350f" },
    network: { icon: "🌐", label: "NET", shortLabel: "NET", fill: "#ede9fe", stroke: "#7c3aed", text: "#4c1d95" },
    process: { icon: "⚙", label: "PROC", shortLabel: "PROC", fill: "#ffe4e6", stroke: "#e11d48", text: "#881337" },
    time: { icon: "⏱", label: "TIME", shortLabel: "TIME", fill: "#f1f5f9", stroke: "#475569", text: "#1e293b" },
    random: { icon: "🎲", label: "RAND", shortLabel: "RAND", fill: "#fae8ff", stroke: "#a21caf", text: "#701a75" },
    env: { icon: "🔧", label: "ENV", shortLabel: "ENV", fill: "#ffedd5", stroke: "#ea580c", text: "#7c2d12" },
    ui: { icon: "🖥", label: "UI", shortLabel: "UI", fill: "#ccfbf1", stroke: "#0d9488", text: "#134e4a" },
    db: { icon: "🗄", label: "DB", shortLabel: "DB", fill: "#dbeafe", stroke: "#1d4ed8", text: "#1e3a8a" },
    queue: { icon: "📨", label: "QUEUE", shortLabel: "QUEUE", fill: "#dcfce7", stroke: "#15803d", text: "#14532d" },
  };

  const PURITY_STATE_META = {
    declared_pure: {
      icon: "✓",
      label: "Declared Pure",
      shortLabel: "Declared Pure",
      cssClass: "purity-declared-pure",
      fill: "#dcfce7",
      stroke: "#059669",
      text: "#065f46",
      borderStyle: "solid",
      borderWidth: 2.2,
    },
    no_known_effect_collected: {
      icon: "○",
      label: "No known effect collected",
      shortLabel: "No known effect",
      cssClass: "purity-no-known-effect",
      fill: "#f8fafc",
      stroke: "#64748b",
      text: "#334155",
      borderStyle: "solid",
      borderWidth: 1.5,
    },
    has_known_effects: {
      icon: "●",
      label: "Has known effects",
      shortLabel: "Known effects",
      cssClass: "purity-has-known-effects",
      fill: "#dbeafe",
      stroke: "#1d4ed8",
      text: "#1e3a8a",
      borderStyle: "solid",
      borderWidth: 2.0,
    },
    unknown_dynamic_effect: {
      icon: "?",
      label: "Unknown dynamic effect",
      shortLabel: "Unknown dynamic",
      cssClass: "purity-unknown-dynamic",
      fill: "#f5f3ff",
      stroke: "#7c3aed",
      text: "#5b21b6",
      borderStyle: "dashed",
      borderWidth: 2.2,
    },
    declared_pure_conflict: {
      icon: "⚠",
      label: "Purity conflict",
      shortLabel: "Purity conflict",
      cssClass: "purity-conflict",
      fill: "#ffe4e6",
      stroke: "#be123c",
      text: "#881337",
      borderStyle: "solid",
      borderWidth: 3.4,
    },
  };

  function getEffectsTableVersion(commit) {
    if (commit && commit.effects_summary && commit.effects_summary.table_version) {
      return String(commit.effects_summary.table_version);
    }
    if (commit && commit.effects_table_version) {
      return String(commit.effects_table_version);
    }
    const mods = commit && Array.isArray(commit.modules) ? commit.modules : [];
    for (const m of mods) {
      if (m && m.effects && m.effects.table_version) return String(m.effects.table_version);
    }
    return "1.0.0";
  }

  function classifyEntityEffectsVisual(entity, kind) {
    const obj = entity && typeof entity === "object" ? entity : {};
    const effBlock = obj.effects && typeof obj.effects === "object" && !Array.isArray(obj.effects)
      ? obj.effects
      : null;
    const catSet = new Set();
    const catOrder = Object.keys(EFFECT_CATEGORY_META);
    let tableVersion = effBlock && effBlock.table_version ? String(effBlock.table_version) : "1.0.0";
    let stateKey = "no_known_effect_collected";
    let hasUnknown = false;
    let hasKnownEffects = false;
    let hasConflict = false;

    const addCat = (raw) => {
      const c = String(raw || "").trim().toLowerCase();
      if (Object.prototype.hasOwnProperty.call(EFFECT_CATEGORY_META, c)) catSet.add(c);
    };

    if (kind === "context" || kind === "module") {
      const counts = (effBlock && effBlock.category_counts) || obj.effect_category_counts || {};
      if (counts && typeof counts === "object") {
        for (const [k, v] of Object.entries(counts)) {
          if (Number(v) > 0) {
            addCat(k);
            hasKnownEffects = true;
          }
        }
      }
      if (effBlock && Array.isArray(effBlock.module_effects)) {
        for (const ev of effBlock.module_effects) {
          if (ev && ev.category) {
            addCat(ev.category);
            hasKnownEffects = true;
          }
        }
      }
      const summary = (effBlock && (effBlock.purity_summary || effBlock.purity_counts)) || {};
      if (Number(summary.declared_pure_conflict || 0) > 0) hasConflict = true;
      if (Number(summary.unknown_dynamic_effect || 0) > 0) hasUnknown = true;
      if (Number(summary.has_known_effects || 0) > 0) hasKnownEffects = true;
      const hasDeclaredPure = Number(summary.declared_pure || 0) > 0;

      if (hasConflict) stateKey = "declared_pure_conflict";
      else if (hasUnknown) stateKey = "unknown_dynamic_effect";
      else if (hasKnownEffects) stateKey = "has_known_effects";
      else if (hasDeclaredPure) stateKey = "declared_pure";
      else stateKey = "no_known_effect_collected";
    } else {
      const effList = Array.isArray(obj.effects) ? obj.effects : [];
      const unkList = Array.isArray(obj.unknown_calls) ? obj.unknown_calls : [];
      for (const ev of effList) {
        if (ev && ev.category) {
          addCat(ev.category);
          hasKnownEffects = true;
        }
        if (ev && ev.resolution === "unknown_dynamic") hasUnknown = true;
      }
      if (unkList.length > 0) hasUnknown = true;
      const rawState = String(obj.purity_state || "").trim();
      if (Object.prototype.hasOwnProperty.call(PURITY_STATE_META, rawState)) {
        stateKey = rawState;
        if (rawState === "declared_pure_conflict") hasConflict = true;
        if (rawState === "unknown_dynamic_effect") hasUnknown = true;
        if (rawState === "has_known_effects") hasKnownEffects = true;
      } else if (hasUnknown) {
        stateKey = "unknown_dynamic_effect";
      } else if (hasKnownEffects) {
        stateKey = "has_known_effects";
      } else {
        stateKey = "no_known_effect_collected";
      }
    }

    const categories = catOrder.filter((c) => catSet.has(c));
    const categoryIconsText = categories.map((c) => EFFECT_CATEGORY_META[c].icon).join(" ");
    const meta = PURITY_STATE_META[stateKey] || PURITY_STATE_META.no_known_effect_collected;
    return {
      state: stateKey,
      icon: meta.icon,
      label: meta.label,
      shortLabel: meta.shortLabel,
      cssClass: meta.cssClass,
      fill: meta.fill,
      stroke: meta.stroke,
      text: meta.text,
      style: meta.borderStyle,
      borderStyle: meta.borderStyle,
      borderWidth: meta.borderWidth,
      categories,
      categoryIconsText,
      tableVersion,
      hasConflict,
      hasUnknown,
      hasKnownEffects,
    };
  }

  const CONFIG_ROLE_META = {
    definition: {
      icon: "⚙",
      label: "Config Definition",
      shortLabel: "Config Definition",
      cssClass: "config-role-definition",
      fill: "#e0e7ff",
      stroke: "#4338ca",
      text: "#312e81",
      borderStyle: "solid",
      borderWidth: 2.0,
      priority: 3,
    },
    definition_stub: {
      icon: "◇",
      label: "Config Stub (0 fields)",
      shortLabel: "Config Stub",
      cssClass: "config-role-definition-stub",
      fill: "#f1f5f9",
      stroke: "#94a3b8",
      text: "#475569",
      borderStyle: "dashed",
      borderWidth: 1.8,
      priority: 2.5,
    },
    secret_reader: {
      icon: "🔑",
      label: "Secret Reference",
      shortLabel: "Secret Ref",
      cssClass: "config-role-secret-reader",
      fill: "#ffe4e6",
      stroke: "#be123c",
      text: "#881337",
      borderStyle: "solid",
      borderWidth: 2.8,
      priority: 4,
    },
    reader: {
      icon: "📥",
      label: "Config Reader",
      shortLabel: "Config Reader",
      cssClass: "config-role-reader",
      fill: "#ccfbf1",
      stroke: "#0d9488",
      text: "#134e4a",
      borderStyle: "solid",
      borderWidth: 1.8,
      priority: 2,
    },
    receiver: {
      icon: "↗",
      label: "Value Receiver",
      shortLabel: "Value Receiver",
      cssClass: "config-role-receiver",
      fill: "#e0f2fe",
      stroke: "#475569",
      text: "#1e293b",
      borderStyle: "solid",
      borderWidth: 1.6,
      priority: 1,
    },
    none: {
      icon: "·",
      label: "No direct config read",
      shortLabel: "No config read",
      cssClass: "config-role-none",
      fill: "#f8fafc",
      stroke: "#cbd5e1",
      text: "#475569",
      borderStyle: "solid",
      borderWidth: 1.2,
      priority: 0,
    },
  };

  function classifyEntityConfigVisual(entity, kind, commit) {
    const obj = entity && typeof entity === "object" ? entity : {};
    let role = "none";
    const refsSet = new Set();

    const addRefs = (arr) => {
      if (!Array.isArray(arr)) return;
      for (const r of arr) {
        if (r !== null && r !== undefined && String(r).trim()) refsSet.add(String(r).trim());
      }
    };

    if (kind === "context" && commit && Array.isArray(commit.modules)) {
      const ctxId = String(obj.id || obj.context || "").trim();
      let bestPriority = -1;
      for (const m of commit.modules) {
        if (!m || String(m.context || "").trim() !== ctxId) continue;
        const mRole = Object.prototype.hasOwnProperty.call(CONFIG_ROLE_META, m.config_role)
          ? m.config_role
          : "none";
        const pri = CONFIG_ROLE_META[mRole].priority;
        if (pri > bestPriority) {
          bestPriority = pri;
          role = mRole;
        }
        addRefs(m.config_refs);
      }
    } else {
      const rawRole = String(obj.config_role || "").trim();
      if (Object.prototype.hasOwnProperty.call(CONFIG_ROLE_META, rawRole)) {
        role = rawRole;
      }
      addRefs(obj.config_refs);
    }

    const meta = CONFIG_ROLE_META[role] || CONFIG_ROLE_META.none;
    return {
      role,
      icon: meta.icon,
      label: meta.label,
      shortLabel: meta.shortLabel,
      cssClass: meta.cssClass,
      fill: meta.fill,
      stroke: meta.stroke,
      text: meta.text,
      style: meta.borderStyle,
      borderStyle: meta.borderStyle,
      borderWidth: meta.borderWidth,
      refCount: refsSet.size,
      refs: Array.from(refsSet),
    };
  }

  function collectConfigMapSummary(commit) {
    const cfg = commit && commit.config_map && typeof commit.config_map === "object"
      ? commit.config_map
      : null;
    const entries = cfg && Array.isArray(cfg.entries) ? cfg.entries : [];
    const unresolvedDynamic = cfg && Array.isArray(cfg.unresolved_dynamic) ? cfg.unresolved_dynamic : [];
    const versionedFiles = cfg && Array.isArray(cfg.versioned_config_files) ? cfg.versioned_config_files : [];
    const settingsClasses = cfg && Array.isArray(cfg.settings_classes) ? cfg.settings_classes : [];
    const markersSearched = cfg && Array.isArray(cfg.markers_searched) ? cfg.markers_searched.map(String) : [];
    const rawSum = cfg && cfg.summary && typeof cfg.summary === "object" ? cfg.summary : {};

    return {
      available: Boolean(cfg),
      entries,
      unresolvedDynamic,
      versionedFiles,
      settingsClasses,
      markersSearched,
      analyzed_modules: Number((cfg && cfg.analyzed_modules) ?? 0),
      analyzed_classes: Number((cfg && cfg.analyzed_classes) ?? 0),
      securityNotice: cfg && cfg.security_notice
        ? String(cfg.security_notice)
        : "Secret References show logical names and code locations only. No secret values or local .env files are ever collected.",
      summary: {
        total_entries: Number(rawSum.total_entries ?? entries.length),
        required_count: Number(rawSum.required_count ?? entries.filter((e) => Boolean(e && e.required)).length),
        doc_gap_count: Number(rawSum.doc_gap_count ?? entries.filter((e) => Boolean(e && e.doc_gap)).length),
        secret_ref_count: Number(rawSum.secret_ref_count ?? entries.filter((e) => Boolean(e && e.is_secret_ref)).length),
        unresolved_dynamic_count: Number(rawSum.unresolved_dynamic_count ?? unresolvedDynamic.length),
        settings_class_count: Number(rawSum.settings_class_count ?? settingsClasses.length),
      },
    };
  }

  const PERSISTENCE_ROLE_META = {
    read_write: {
      icon: "⇄",
      label: "Read+Write",
      shortLabel: "Read+Write",
      cssClass: "persistence-role-read-write",
      fill: "#e0e7ff",
      stroke: "#4338ca",
      text: "#312e81",
      borderStyle: "solid",
      borderWidth: 2.4,
      priority: 3,
    },
    writer: {
      icon: "✎",
      label: "Writer",
      shortLabel: "Writer",
      cssClass: "persistence-role-writer",
      fill: "#fef3c7",
      stroke: "#d97706",
      text: "#78350f",
      borderStyle: "solid",
      borderWidth: 2.0,
      priority: 2,
    },
    reader: {
      icon: "📖",
      label: "Reader",
      shortLabel: "Reader",
      cssClass: "persistence-role-reader",
      fill: "#ccfbf1",
      stroke: "#0d9488",
      text: "#134e4a",
      borderStyle: "solid",
      borderWidth: 2.0,
      priority: 1,
    },
    none: {
      icon: "·",
      label: "None",
      shortLabel: "None",
      cssClass: "persistence-role-none",
      fill: "#f8fafc",
      stroke: "#cbd5e1",
      text: "#475569",
      borderStyle: "solid",
      borderWidth: 1.2,
      priority: 0,
    },
  };

  function classifyEntityPersistenceVisual(entity, kind, commit) {
    const obj = entity && typeof entity === "object" ? entity : {};
    let role = "none";

    // Roll up module persistence roles inside contexts: reader + writer becomes read_write.
    if (kind === "context" && commit && Array.isArray(commit.modules)) {
      const ctxId = String(obj.id || obj.context || "").trim();
      let hasReader = false;
      let hasWriter = false;
      for (const m of commit.modules) {
        if (!m || String(m.context || "").trim() !== ctxId) continue;
        const mRole = String(m.persistence_role || "none").trim();
        if (mRole === "read_write") {
          hasReader = true;
          hasWriter = true;
        } else if (mRole === "reader") {
          hasReader = true;
        } else if (mRole === "writer") {
          hasWriter = true;
        }
      }
      if (hasReader && hasWriter) role = "read_write";
      else if (hasWriter) role = "writer";
      else if (hasReader) role = "reader";
    } else {
      const rawRole = String(obj.persistence_role || "").trim();
      if (Object.prototype.hasOwnProperty.call(PERSISTENCE_ROLE_META, rawRole)) {
        role = rawRole;
      }
    }

    const meta = PERSISTENCE_ROLE_META[role] || PERSISTENCE_ROLE_META.none;
    return {
      role,
      icon: meta.icon,
      label: meta.label,
      shortLabel: meta.shortLabel,
      cssClass: meta.cssClass,
      fill: meta.fill,
      stroke: meta.stroke,
      text: meta.text,
      style: meta.borderStyle,
      borderStyle: meta.borderStyle,
      borderWidth: meta.borderWidth,
    };
  }

  function normalizeAnalysisScope(rawScope, fallbackLevel, commit) {
    const s = rawScope && typeof rawScope === "object" ? rawScope : null;
    const totalMods = (commit && Array.isArray(commit.modules)) ? commit.modules.length : 0;
    return {
      available: Boolean(s),
      natural_level: (s && s.natural_level) ? String(s.natural_level) : String(fallbackLevel || "Z1"),
      analyzed_modules: Number((s && s.analyzed_modules) ?? totalMods),
      total_modules: Number((s && s.total_modules) ?? totalMods),
      analyzed_classes: Number((s && s.analyzed_classes) ?? 0),
      analyzed_functions: Number((s && s.analyzed_functions) ?? 0),
      markers_searched: (s && Array.isArray(s.markers_searched)) ? s.markers_searched.map(String) : [],
    };
  }

  function formatAnalysisScopeText(scope) {
    const s = scope || {};
    const markers = Array.isArray(s.markers_searched) && s.markers_searched.length
      ? ` · Markers: ${s.markers_searched.join(", ")}`
      : "";
    return `Natural level: ${s.natural_level || "Z1"} · ${s.analyzed_modules ?? 0}/${s.total_modules ?? 0} modules analyzed · ${s.analyzed_functions ?? 0} functions${markers}`;
  }

  function collectPersistenceMapSummary(commit) {
    const pm = commit && commit.persistence_map && typeof commit.persistence_map === "object"
      ? commit.persistence_map
      : null;
    const stores = pm && Array.isArray(pm.stores) ? pm.stores : [];
    const unresolvedDynamic = pm && Array.isArray(pm.unresolved_dynamic) ? pm.unresolved_dynamic : [];
    const schemaDiffs = pm && Array.isArray(pm.schema_diffs) ? pm.schema_diffs : [];
    const rawSum = pm && pm.summary && typeof pm.summary === "object" ? pm.summary : {};

    return {
      available: Boolean(pm),
      stores,
      unresolvedDynamic,
      schemaDiffs,
      analysisScope: normalizeAnalysisScope(pm && pm.analysis_scope, "Z1/Z3", commit),
      securityNotice: pm && pm.security_notice
        ? String(pm.security_notice)
        : "Static AST and schema metadata only. Zero persisted user data or live database records are read.",
      summary: {
        total_stores: Number(rawSum.total_stores ?? stores.length),
        balanced_count: Number(rawSum.balanced_count ?? stores.filter((s) => s && s.asymmetry === "balanced").length),
        write_only_count: Number(rawSum.write_only_count ?? stores.filter((s) => s && s.asymmetry === "write_only").length),
        read_only_count: Number(rawSum.read_only_count ?? stores.filter((s) => s && s.asymmetry === "read_only").length),
        schema_mismatch_count: Number(rawSum.schema_mismatch_count ?? stores.filter((s) => s && s.asymmetry === "schema_mismatch").length),
        caches_without_invalidation: Number(
          rawSum.caches_without_invalidation
          ?? stores.filter((s) => s && s.kind === "cache" && !s.cache_invalidation_declared).length
        ),
        unresolved_dynamic_count: Number(rawSum.unresolved_dynamic_count ?? unresolvedDynamic.length),
        schema_diff_count: Number(rawSum.schema_diff_count ?? schemaDiffs.length),
      },
    };
  }

  function collectEventsMapSummary(commit) {
    const em = commit && commit.events_map && typeof commit.events_map === "object"
      ? commit.events_map
      : null;
    const events = em && Array.isArray(em.events) ? em.events : [];
    const unresolvedDynamic = em && Array.isArray(em.unresolved_dynamic) ? em.unresolved_dynamic : [];
    const rawSum = em && em.summary && typeof em.summary === "object" ? em.summary : {};

    return {
      available: Boolean(em),
      events,
      unresolvedDynamic,
      deliveryNotice: em && em.delivery_notice
        ? String(em.delivery_notice)
        : "Delivery guarantees are reported as \"undeclared\" unless explicitly declared in repository code or configuration. Producer-only or handler-only events may connect to external repositories.",
      summary: {
        total_events: Number(rawSum.total_events ?? events.length),
        paired_count: Number(
          rawSum.matched_count
          ?? rawSum.paired_count
          ?? events.filter((e) => e && (e.orphan_state === "matched" || e.orphan_state === "paired")).length
        ),
        producer_only_count: Number(
          rawSum.orphan_published_count
          ?? rawSum.producer_only_count
          ?? events.filter((e) => e && (e.orphan_state === "orphan_published" || e.orphan_state === "producer_only")).length
        ),
        handler_only_count: Number(
          rawSum.orphan_handled_count
          ?? rawSum.handler_only_count
          ?? events.filter((e) => e && (e.orphan_state === "orphan_handled" || e.orphan_state === "handler_only")).length
        ),
        undeclared_delivery_count: Number(
          rawSum.undeclared_delivery_count
          ?? events.filter((e) => !e || !e.delivery_guarantee || e.delivery_guarantee === "undeclared").length
        ),
        unresolved_dynamic_count: Number(rawSum.unresolved_dynamic_count ?? unresolvedDynamic.length),
      },
    };
  }

  const ERROR_VISUAL_META = {
    broad_catch: {
      icon: "⚠",
      label: "Broad Catch",
      shortLabel: "Broad Catch",
      fill: "#fee2e2",
      stroke: "#dc2626",
      text: "#7f1d1d",
      borderStyle: "solid",
      borderWidth: 2.4,
      priority: 4,
    },
    raises_and_catches: {
      icon: "⇅",
      label: "Raises & Catches",
      shortLabel: "Raises+Catches",
      fill: "#fef3c7",
      stroke: "#d97706",
      text: "#78350f",
      borderStyle: "solid",
      borderWidth: 2.0,
      priority: 3,
    },
    raises: {
      icon: "↑",
      label: "Raises",
      shortLabel: "Raises",
      fill: "#e0e7ff",
      stroke: "#4338ca",
      text: "#312e81",
      borderStyle: "solid",
      borderWidth: 1.8,
      priority: 2,
    },
    catches: {
      icon: "↓",
      label: "Catches",
      shortLabel: "Catches",
      fill: "#ccfbf1",
      stroke: "#0d9488",
      text: "#134e4a",
      borderStyle: "solid",
      borderWidth: 1.8,
      priority: 1,
    },
    none: {
      icon: "·",
      label: "No Error Markers",
      shortLabel: "None",
      fill: "#f8fafc",
      stroke: "#cbd5e1",
      text: "#475569",
      borderStyle: "solid",
      borderWidth: 1.2,
      priority: 0,
    },
  };

  const CONCURRENCY_VISUAL_META = {
    shared_state: {
      icon: "◈",
      label: "Shared Mutable State",
      shortLabel: "Shared State",
      fill: "#fee2e2",
      stroke: "#dc2626",
      text: "#7f1d1d",
      borderStyle: "solid",
      borderWidth: 2.4,
      priority: 4,
    },
    parallel: {
      icon: "⇶",
      label: "Threads / Processes",
      shortLabel: "Parallel",
      fill: "#fef3c7",
      stroke: "#d97706",
      text: "#78350f",
      borderStyle: "solid",
      borderWidth: 2.0,
      priority: 3,
    },
    async: {
      icon: "⚡",
      label: "Async",
      shortLabel: "Async",
      fill: "#e0e7ff",
      stroke: "#4338ca",
      text: "#312e81",
      borderStyle: "solid",
      borderWidth: 1.8,
      priority: 2,
    },
    locks: {
      icon: "🔒",
      label: "Locks",
      shortLabel: "Locks",
      fill: "#ccfbf1",
      stroke: "#0d9488",
      text: "#134e4a",
      borderStyle: "solid",
      borderWidth: 1.8,
      priority: 1,
    },
    none: {
      icon: "·",
      label: "No Concurrency Markers",
      shortLabel: "None",
      fill: "#f8fafc",
      stroke: "#cbd5e1",
      text: "#475569",
      borderStyle: "solid",
      borderWidth: 1.2,
      priority: 0,
    },
  };

  const OWNERSHIP_VISUAL_META = {
    declared: {
      icon: "[OWNED]",
      label: "Declared Owner",
      shortLabel: "Owned",
      fill: "#ccfbf1",
      stroke: "#0d9488",
      text: "#134e4a",
      borderStyle: "solid",
      borderWidth: 2.0,
    },
    undeclared: {
      icon: "[UNDECLARED]",
      label: "Undeclared Owner",
      shortLabel: "Undeclared",
      fill: "#fef3c7",
      stroke: "#d97706",
      text: "#78350f",
      borderStyle: "dashed",
      borderWidth: 1.8,
    },
  };

  function classifyEntityErrorVisual(entity, kind, commit) {
    const obj = entity && typeof entity === "object" ? entity : {};
    let raiseCount = 0;
    let catchCount = 0;
    let broadCatchCount = 0;

    // Roll up module error_summary across Z0 contexts, Z1 modules, and Z2/Z3 symbols.
    if (kind === "context" && commit && Array.isArray(commit.modules)) {
      const ctxId = String(obj.id || obj.context || "").trim();
      for (const m of commit.modules) {
        if (!m || String(m.context || "").trim() !== ctxId) continue;
        const es = m.error_summary && typeof m.error_summary === "object" ? m.error_summary : {};
        raiseCount += Number(es.raise_count || 0) + Number(es.docstring_raise_count || 0);
        catchCount += Number(es.catches_count ?? es.catch_count ?? 0);
        broadCatchCount += Number(es.broad_catch_count || 0);
      }
    } else if (kind === "module") {
      const es = obj.error_summary && typeof obj.error_summary === "object" ? obj.error_summary : {};
      raiseCount = Number(es.raises_count ?? es.raise_count ?? 0) + Number(es.docstring_raise_count || 0);
      catchCount = Number(es.catches_count ?? es.catch_count ?? 0);
      broadCatchCount = Number(es.broad_catch_count || 0);
    } else if (commit && commit.errors_map && commit.errors_map.by_function) {
      const byFn = commit.errors_map.by_function;
      const qual = String(obj.qualname || obj.id || obj.name || "");
      const match = byFn[qual] || Object.entries(byFn).find(([k]) => k === qual || k.endsWith(`.${qual}`))?.[1];
      if (match && typeof match === "object") {
        const astR = Array.isArray(match.ast_raises) ? match.ast_raises.length : 0;
        const docR = Array.isArray(match.docstring_raises) ? match.docstring_raises.length : 0;
        const cats = Array.isArray(match.catches) ? match.catches : [];
        raiseCount = astR + docR;
        catchCount = cats.length;
        broadCatchCount = cats.filter((c) => c && c.is_broad).length;
      }
    }

    let category = "none";
    if (broadCatchCount > 0) category = "broad_catch";
    else if (raiseCount > 0 && catchCount > 0) category = "raises_and_catches";
    else if (raiseCount > 0) category = "raises";
    else if (catchCount > 0) category = "catches";

    const meta = ERROR_VISUAL_META[category] || ERROR_VISUAL_META.none;
    return {
      category,
      icon: meta.icon,
      label: meta.label,
      shortLabel: meta.shortLabel,
      fill: meta.fill,
      stroke: meta.stroke,
      text: meta.text,
      style: meta.borderStyle,
      borderStyle: meta.borderStyle,
      borderWidth: meta.borderWidth,
    };
  }

  function classifyEntityConcurrencyVisual(entity, kind, commit) {
    const obj = entity && typeof entity === "object" ? entity : {};
    let hasAsync = false;
    let hasThreads = false;
    let hasProcesses = false;
    let hasLocks = false;
    let hasShared = false;

    // Aggregate concurrency flags across Z0 contexts, Z1 modules, and Z2/Z3 symbols.
    if (kind === "context" && commit && Array.isArray(commit.modules)) {
      const ctxId = String(obj.id || obj.context || "").trim();
      for (const m of commit.modules) {
        if (!m || String(m.context || "").trim() !== ctxId) continue;
        const cs = m.concurrency_summary && typeof m.concurrency_summary === "object" ? m.concurrency_summary : {};
        if (cs.has_async) hasAsync = true;
        if (cs.has_threads) hasThreads = true;
        if (cs.has_processes) hasProcesses = true;
        if (cs.has_locks) hasLocks = true;
        if (cs.has_shared_mutable_state) hasShared = true;
      }
    } else {
      let cs = obj.concurrency_summary && typeof obj.concurrency_summary === "object" ? obj.concurrency_summary : null;
      if (!cs && commit && Array.isArray(commit.modules) && obj.module) {
        const ownerMod = commit.modules.find((m) => m && (m.id === obj.module || m.module_name === obj.module));
        cs = ownerMod && ownerMod.concurrency_summary ? ownerMod.concurrency_summary : {};
      }
      cs = cs || {};
      hasAsync = Boolean(cs.has_async);
      hasThreads = Boolean(cs.has_threads);
      hasProcesses = Boolean(cs.has_processes);
      hasLocks = Boolean(cs.has_locks);
      hasShared = Boolean(cs.has_shared_mutable_state);
    }

    let category = "none";
    if (hasShared) category = "shared_state";
    else if (hasThreads || hasProcesses) category = "parallel";
    else if (hasAsync) category = "async";
    else if (hasLocks) category = "locks";

    const meta = CONCURRENCY_VISUAL_META[category] || CONCURRENCY_VISUAL_META.none;
    return {
      category,
      icon: meta.icon,
      label: meta.label,
      shortLabel: meta.shortLabel,
      fill: meta.fill,
      stroke: meta.stroke,
      text: meta.text,
      style: meta.borderStyle,
      borderStyle: meta.borderStyle,
      borderWidth: meta.borderWidth,
    };
  }

  function collectErrorsMapSummary(commit) {
    const em = commit && commit.errors_map && typeof commit.errors_map === "object"
      ? commit.errors_map
      : null;
    const byFunction = em && em.by_function && typeof em.by_function === "object" ? em.by_function : {};
    const rawHier = em && em.exception_hierarchy ? em.exception_hierarchy : {};
    let exceptionHierarchy = {};
    if (Array.isArray(rawHier)) {
      for (const item of rawHier) {
        if (!item || typeof item !== "object") continue;
        const bases = Array.isArray(item.bases) && item.bases.length ? item.bases : ["Exception"];
        const label = item.path && item.lineno ? `${item.name} (${item.path}:${item.lineno})` : String(item.name || "");
        for (const base of bases) {
          const baseKey = String(base || "Exception");
          if (!exceptionHierarchy[baseKey]) exceptionHierarchy[baseKey] = [];
          if (label && !exceptionHierarchy[baseKey].includes(label)) exceptionHierarchy[baseKey].push(label);
        }
      }
    } else if (rawHier && typeof rawHier === "object") {
      exceptionHierarchy = rawHier;
    }
    const broadCatches = em && Array.isArray(em.broad_catches) ? em.broad_catches : [];
    const unresolvedExternal = em && Array.isArray(em.unresolved_external) ? em.unresolved_external : [];
    const rawSum = em && em.summary && typeof em.summary === "object" ? em.summary : {};

    return {
      available: Boolean(em),
      byFunction,
      exceptionHierarchy,
      broadCatches,
      unresolvedExternal,
      analysisScope: normalizeAnalysisScope(em && em.analysis_scope, "Z3", commit),
      caveat: em && em.caveat
        ? String(em.caveat)
        : "Static analysis observes only explicit raises, structured docstrings, and resolvable internal calls. External libraries and dynamic dispatch may raise additional undeclared exceptions.",
      summary: {
        functions_with_raises: Number(rawSum.total_raises ?? rawSum.functions_with_raises ?? 0),
        functions_with_catches: Number(rawSum.total_catches ?? rawSum.functions_with_catches ?? 0),
        broad_catch_count: Number(rawSum.broad_catch_count ?? broadCatches.length),
        exception_classes: Number(
          rawSum.exception_class_count
          ?? rawSum.exception_classes
          ?? (Array.isArray(rawHier) ? rawHier.length : Object.keys(exceptionHierarchy).length)
        ),
        unresolved_external_count: Number(rawSum.unresolved_external_count ?? unresolvedExternal.length),
      },
    };
  }

  function collectConcurrencyMapSummary(commit) {
    const cm = commit && commit.concurrency_map && typeof commit.concurrency_map === "object"
      ? commit.concurrency_map
      : null;
    const byModule = cm && cm.by_module && typeof cm.by_module === "object" ? cm.by_module : {};
    const rawSum = cm && cm.summary && typeof cm.summary === "object" ? cm.summary : {};
    const entries = Object.values(byModule).filter((v) => v && typeof v === "object");

    return {
      available: Boolean(cm),
      byModule,
      analysisScope: normalizeAnalysisScope(cm && cm.analysis_scope, "Z1/Z3", commit),
      caveat: cm && cm.caveat
        ? String(cm.caveat)
        : "Static concurrency markers are observational only. The presence of locks does not guarantee race-freedom, and the absence of markers never proves code is race-free.",
      summary: {
        total_modules: Number(rawSum.total_modules ?? entries.length),
        async_modules: Number(rawSum.async_modules ?? entries.filter((e) => e.has_async).length),
        thread_modules: Number(rawSum.thread_modules ?? entries.filter((e) => e.has_threads).length),
        process_modules: Number(rawSum.process_modules ?? entries.filter((e) => e.has_processes).length),
        lock_modules: Number(rawSum.lock_modules ?? entries.filter((e) => e.has_locks).length),
        shared_mutable_state_modules: Number(
          rawSum.shared_mutable_state_modules ?? entries.filter((e) => e.has_shared_mutable_state).length
        ),
        total_shared_states: Number(
          rawSum.total_shared_states ?? entries.reduce((acc, e) => acc + (Array.isArray(e.shared_states) ? e.shared_states.length : 0), 0)
        ),
      },
    };
  }

  function classifyEntityOwnershipVisual(entity, kind, commit) {
    const obj = entity && typeof entity === "object" ? entity : {};
    let own = obj.ownership && typeof obj.ownership === "object" ? obj.ownership : null;

    // Fallback to commit.ownership_map lookup when entity lacks inline ownership metadata.
    if (!own && commit && commit.ownership_map && typeof commit.ownership_map === "object") {
      const omap = commit.ownership_map;
      if (kind === "context" && omap.by_context && typeof omap.by_context === "object") {
        const key = String(obj.id || obj.context || "");
        own = omap.by_context[key] || null;
      } else if (omap.by_module && typeof omap.by_module === "object") {
        const key = String(obj.module_name || obj.id || obj.module || "");
        own = omap.by_module[key] || null;
      }
    }

    const declaredOwners = own && Array.isArray(own.declared_owners) ? own.declared_owners : [];
    const hasDeclared = Boolean((own && own.has_declared_owner) || declaredOwners.length > 0);
    const meta = hasDeclared ? OWNERSHIP_VISUAL_META.declared : OWNERSHIP_VISUAL_META.undeclared;
    return {
      category: hasDeclared ? "declared" : "undeclared",
      icon: meta.icon,
      label: meta.label,
      shortLabel: meta.shortLabel,
      fill: meta.fill,
      stroke: meta.stroke,
      text: meta.text,
      style: meta.borderStyle,
      borderStyle: meta.borderStyle,
      borderWidth: meta.borderWidth,
    };
  }

  function formatAuthorshipWindowSummary(win) {
    if (!win || typeof win !== "object") {
      return {
        label: "unknown period",
        denominator: 0,
        text: "No authorship data",
        topText: "—",
        authors: [],
      };
    }
    const label = String(win.period_label || "all");
    const denom = Number(win.denominator || 0);
    const authors = Array.isArray(win.authors) ? win.authors : [];
    if (denom <= 0 || !authors.length) {
      return {
        label,
        denominator: denom,
        text: `0 / ${denom} commits (${label})`,
        topText: "—",
        authors,
      };
    }
    const top = authors[0];
    const topAuthor = String(win.top_author || (top && top.author) || "unknown");
    const topCommits = Number((top && top.commits) || 0);
    const topPct = typeof win.top_share_pct === "number"
      ? win.top_share_pct
      : (top && typeof top.share_pct === "number" ? top.share_pct : Math.round((topCommits / denom) * 100));
    return {
      label,
      denominator: denom,
      text: `${topAuthor}: ${topCommits}/${denom} (${topPct}%) · ${label}`,
      topText: `${topAuthor}: ${topCommits}/${denom} (${topPct}%)`,
      authors,
    };
  }

  function collectOwnershipMapSummary(commit) {
    const om = commit && commit.ownership_map && typeof commit.ownership_map === "object"
      ? commit.ownership_map
      : null;
    const byContext = om && om.by_context && typeof om.by_context === "object" ? om.by_context : {};
    const byModule = om && om.by_module && typeof om.by_module === "object" ? om.by_module : {};
    const packageMaintainers = om && Array.isArray(om.package_maintainers) ? om.package_maintainers : [];
    const rawSum = om && om.summary && typeof om.summary === "object" ? om.summary : {};
    const caveats = om && Array.isArray(om.caveats) ? om.caveats.map((c) => String(c)) : [];
    const defaultCaveat = "Commit authorship is NOT declared ownership. Zero inference is made regarding competence, availability, or intent.";

    return {
      available: Boolean(om),
      rulesVersion: om && om.rules_version ? String(om.rules_version) : "1.0.0",
      codeownersFile: om && om.codeowners_file ? String(om.codeowners_file) : null,
      codeownersRuleCount: Number((om && om.codeowners_rule_count) || 0),
      packageMaintainers,
      byContext,
      byModule,
      caveats: caveats.length ? caveats : [defaultCaveat],
      caveat: caveats.length ? caveats[0] : defaultCaveat,
      summary: {
        total_contexts: Number(rawSum.total_contexts ?? Object.keys(byContext).length),
        declared_contexts: Number(rawSum.declared_contexts ?? Object.values(byContext).filter((e) => e && e.has_declared_owner).length),
        undeclared_contexts: Number(rawSum.undeclared_contexts ?? Object.values(byContext).filter((e) => !e || !e.has_declared_owner).length),
        total_modules: Number(rawSum.total_modules ?? Object.keys(byModule).length),
        declared_modules: Number(rawSum.declared_modules ?? Object.values(byModule).filter((e) => e && e.has_declared_owner).length),
        undeclared_modules: Number(rawSum.undeclared_modules ?? Object.values(byModule).filter((e) => !e || !e.has_declared_owner).length),
        distinct_commit_authors: Number(rawSum.distinct_commit_authors ?? 0),
        bot_commit_count: Number(rawSum.bot_commit_count ?? 0),
        squash_or_import_commit_count: Number(rawSum.squash_or_import_commit_count ?? 0),
      },
    };
  }

  function collectDuplicationMapSummary(commit) {
    const dm = commit && commit.duplication_map && typeof commit.duplication_map === "object"
      ? commit.duplication_map
      : null;
    const rawThresholds = dm && dm.thresholds && typeof dm.thresholds === "object" ? dm.thresholds : {};
    const groups = dm && Array.isArray(dm.groups) ? dm.groups : [];
    const normalizationRules = dm && Array.isArray(dm.normalization_rules) ? dm.normalization_rules : [];
    const rawSum = dm && dm.summary && typeof dm.summary === "object" ? dm.summary : {};
    const rawExcl = rawSum.excluded_tag_counts && typeof rawSum.excluded_tag_counts === "object"
      ? rawSum.excluded_tag_counts
      : {};
    const caveats = dm && Array.isArray(dm.caveats) ? dm.caveats.map((c) => String(c)) : [];
    const defaultCaveat = "Structural duplication is an AST fact, NOT an automatic defect. Intentional adapters, generated code, and test fixtures may share structure deliberately.";

    return {
      available: Boolean(dm),
      rulesVersion: dm && dm.rules_version ? String(dm.rules_version) : "1.0.0",
      thresholds: {
        min_lines: Number(rawThresholds.min_lines ?? 6),
        min_ast_nodes: Number(rawThresholds.min_ast_nodes ?? 25),
        approx_similarity_threshold: Number(rawThresholds.approx_similarity_threshold ?? 0.85),
      },
      normalizationRules,
      groups,
      caveats: caveats.length ? caveats : [defaultCaveat],
      caveat: caveats.length ? caveats[0] : defaultCaveat,
      summary: {
        analyzed_modules: Number(rawSum.analyzed_modules ?? 0),
        unsupported_language_modules: Number(rawSum.unsupported_language_modules ?? 0),
        candidate_units: Number(rawSum.candidate_units ?? 0),
        total_groups: Number(rawSum.total_groups ?? groups.length),
        exact_groups: Number(rawSum.exact_groups ?? groups.filter((g) => g && g.clone_kind === "exact").length),
        renamed_groups: Number(rawSum.renamed_groups ?? groups.filter((g) => g && g.clone_kind === "renamed_identifiers").length),
        approx_groups: Number(rawSum.approx_groups ?? groups.filter((g) => g && g.clone_kind === "structural_approx").length),
        excluded_tag_counts: {
          generated: Number(rawExcl.generated ?? 0),
          test: Number(rawExcl.test ?? 0),
          adapter: Number(rawExcl.adapter ?? 0),
        },
        total_occurrences: Number(
          rawSum.total_occurrences ?? groups.reduce((acc, g) => acc + (Array.isArray(g && g.occurrences) ? g.occurrences.length : 0), 0)
        ),
      },
    };
  }

  const RUNTIME_VISUAL_META = {
    static_and_observed: {
      icon: "[OBS]",
      label: "Static & Observed",
      fill: "#d1fae5",
      stroke: "#059669",
      text: "#065f46",
      borderStyle: "solid",
      borderWidth: 2,
    },
    static_only_unobserved: {
      icon: "[UNOBS]",
      label: "Static Only (Unobserved)",
      fill: "#f1f5f9",
      stroke: "#64748b",
      text: "#334155",
      borderStyle: "dashed",
      borderWidth: 1.6,
    },
    observed_only_unmatched: {
      icon: "[DYN-OBS]",
      label: "Observed Only (Unmatched)",
      fill: "#fef3c7",
      stroke: "#d97706",
      text: "#92400e",
      borderStyle: "solid",
      borderWidth: 2,
    },
  };

  function getRepoRootPath() {
    return (payload && payload.repo_root) ? String(payload.repo_root) : "";
  }

  const DEFAULT_RUNTIME_CAVEAT = "Unobserved in a runtime artifact does not mean dead, unused, or safe to remove.";

  function reconcileRuntimeArtifactJs(rawJson, commit) {
    if (!rawJson || typeof rawJson !== "object" || Array.isArray(rawJson)) {
      throw new Error("Runtime artifact must be a JSON object.");
    }

    const rawProv = rawJson.provenance && typeof rawJson.provenance === "object" ? rawJson.provenance : {};
    const provenance = {
      source: String(rawProv.source || rawJson.source || "local-upload"),
      commit_sha: String(rawProv.commit_sha || rawJson.commit_sha || ""),
      collected_at: String(rawProv.collected_at || rawJson.collected_at || ""),
      command_or_env: String(rawProv.command_or_env || rawJson.command_or_env || ""),
    };

    const commitSha = String((commit && (commit.sha || commit.commit_sha)) || "").trim().toLowerCase();
    const artSha = provenance.commit_sha.trim().toLowerCase();
    let commitMatch = "undeclared";
    if (artSha && commitSha) {
      if (artSha === commitSha || (artSha.length >= 7 && commitSha.startsWith(artSha)) || (commitSha.length >= 7 && artSha.startsWith(commitSha))) {
        commitMatch = "exact";
      } else {
        commitMatch = "mismatch";
      }
    }

    const staticMods = new Set();
    const modAliasToId = new Map();
    for (const m of (commit && Array.isArray(commit.modules) ? commit.modules : [])) {
      const mid = String(m.id || m.module_name || "");
      if (!mid) continue;
      staticMods.add(mid);
      modAliasToId.set(mid, mid);
      if (m.module_name) modAliasToId.set(String(m.module_name), mid);
      if (m.repo_path) modAliasToId.set(String(m.repo_path), mid);
    }

    const normalizeMod = (name) => {
      const key = String(name || "").trim();
      if (modAliasToId.has(key)) return modAliasToId.get(key);
      if (key.startsWith("mod:") && modAliasToId.has(key.slice(4))) {
        return modAliasToId.get(key.slice(4));
      }
      return key;
    };

    const staticEdgesMap = new Map();
    const rawModEdges = commit && commit.edges && Array.isArray(commit.edges.module_deps)
      ? commit.edges.module_deps
      : (commit && commit.edges && Array.isArray(commit.edges.module_edges)
        ? commit.edges.module_edges
        : []);
    for (const e of rawModEdges) {
      const s = normalizeMod(e && (e.source || e[0]));
      const t = normalizeMod(e && (e.target || e[1]));
      if (!s || !t) continue;
      const key = `${s}->${t}`;
      if (!staticEdgesMap.has(key)) {
        staticEdgesMap.set(key, {
          source: s,
          target: t,
          kind: String((e && e.kind) || "import"),
        });
      }
    }

    const rawObsEdges = Array.isArray(rawJson.edges)
      ? rawJson.edges
      : (Array.isArray(rawJson.observed_edges) ? rawJson.observed_edges : []);
    const obsEdgesCount = new Map();
    const obsEdgesMeta = new Map();
    for (const e of rawObsEdges) {
      if (!e || typeof e !== "object") continue;
      const s = normalizeMod(e.source || e.from || "");
      const t = normalizeMod(e.target || e.to || "");
      if (!s || !t) continue;
      const key = `${s}->${t}`;
      const cnt = Number(e.observed_count ?? e.count ?? 1);
      obsEdgesCount.set(key, (obsEdgesCount.get(key) || 0) + (Number.isFinite(cnt) && cnt > 0 ? cnt : 1));
      if (!obsEdgesMeta.has(key)) {
        obsEdgesMeta.set(key, { source: s, target: t, kind: String(e.kind || "runtime") });
      }
    }

    const rawObsMods = Array.isArray(rawJson.modules)
      ? rawJson.modules
      : (Array.isArray(rawJson.observed_modules) ? rawJson.observed_modules : []);
    const obsModsCount = new Map();
    for (const item of rawObsMods) {
      if (typeof item === "string") {
        const key = normalizeMod(item);
        if (key) obsModsCount.set(key, (obsModsCount.get(key) || 0) + 1);
      } else if (item && typeof item === "object") {
        const key = normalizeMod(item.module || item.name || item.id || "");
        if (!key) continue;
        const cnt = Number(item.observed_count ?? item.call_count ?? item.count ?? 1);
        obsModsCount.set(key, (obsModsCount.get(key) || 0) + (Number.isFinite(cnt) && cnt > 0 ? cnt : 1));
      }
    }
    // Derive observed modules from observed edges when edges carry endpoints not listed separately.
    for (const meta of obsEdgesMeta.values()) {
      if (!obsModsCount.has(meta.source)) obsModsCount.set(meta.source, 1);
      if (!obsModsCount.has(meta.target)) obsModsCount.set(meta.target, 1);
    }

    const reconciledEdges = [];
    let staticAndObservedCount = 0;
    let staticOnlyCount = 0;
    for (const [key, se] of staticEdgesMap.entries()) {
      if (obsEdgesCount.has(key)) {
        staticAndObservedCount += 1;
        reconciledEdges.push({
          source: se.source,
          target: se.target,
          kind: se.kind,
          status: "static_and_observed",
          observed_count: obsEdgesCount.get(key),
        });
      } else {
        staticOnlyCount += 1;
        reconciledEdges.push({
          source: se.source,
          target: se.target,
          kind: se.kind,
          status: "static_only_unobserved",
          observed_count: 0,
        });
      }
    }

    let observedOnlyCount = 0;
    for (const [key, meta] of obsEdgesMeta.entries()) {
      if (!staticEdgesMap.has(key)) {
        observedOnlyCount += 1;
        reconciledEdges.push({
          source: meta.source,
          target: meta.target,
          kind: meta.kind,
          status: "observed_only_unmatched",
          observed_count: obsEdgesCount.get(key) || 1,
        });
      }
    }

    const reconciledModules = [];
    for (const modId of staticMods) {
      if (obsModsCount.has(modId)) {
        reconciledModules.push({
          module: modId,
          status: "static_and_observed",
          observed_count: obsModsCount.get(modId),
        });
      } else {
        reconciledModules.push({
          module: modId,
          status: "static_only_unobserved",
          observed_count: 0,
        });
      }
    }
    for (const [modId, cnt] of obsModsCount.entries()) {
      if (!staticMods.has(modId)) {
        reconciledModules.push({
          module: modId,
          status: "observed_only_unmatched",
          observed_count: cnt,
        });
      }
    }

    const rawCaveats = Array.isArray(rawJson.caveats) ? rawJson.caveats.map((c) => String(c)) : [];
    const caveats = rawCaveats.length ? rawCaveats : [DEFAULT_RUNTIME_CAVEAT];

    return {
      available: true,
      schema_version: String(rawJson.schema_version || "1.0"),
      reason: "Reconciled client-side from uploaded runtime artifact JSON.",
      provenance,
      commit_match: commitMatch,
      edges: reconciledEdges,
      modules: reconciledModules,
      summary: {
        static_edge_count: staticEdgesMap.size,
        static_and_observed_count: staticAndObservedCount,
        static_only_unobserved_count: staticOnlyCount,
        observed_only_count: observedOnlyCount,
        observed_module_count: obsModsCount.size,
      },
      caveats,
    };
  }

  function getActiveRuntimeOverlay(commit) {
    if (state.uploadedRuntimeArtifact) {
      try {
        return reconcileRuntimeArtifactJs(state.uploadedRuntimeArtifact, commit);
      } catch (_err) {
        // Fall through to snapshot runtime_overlay when uploaded artifact cannot reconcile.
      }
    }
    const ro = commit && commit.runtime_overlay && typeof commit.runtime_overlay === "object"
      ? commit.runtime_overlay
      : null;
    if (ro) {
      const rawSum = ro.summary && typeof ro.summary === "object" ? ro.summary : {};
      const caveats = Array.isArray(ro.caveats) && ro.caveats.length ? ro.caveats.map((c) => String(c)) : [DEFAULT_RUNTIME_CAVEAT];
      return {
        available: Boolean(ro.available),
        schema_version: String(ro.schema_version || "1.0"),
        reason: String(ro.reason || (ro.available ? "Runtime artifact loaded." : "No runtime artifact loaded.")),
        provenance: ro.provenance && typeof ro.provenance === "object" ? ro.provenance : null,
        commit_match: String(ro.commit_match || (ro.available ? "undeclared" : "none")),
        edges: Array.isArray(ro.edges) ? ro.edges : [],
        modules: Array.isArray(ro.modules) ? ro.modules : [],
        summary: {
          static_edge_count: Number(rawSum.static_edge_count ?? 0),
          static_and_observed_count: Number(rawSum.static_and_observed_count ?? 0),
          static_only_unobserved_count: Number(rawSum.static_only_unobserved_count ?? 0),
          observed_only_count: Number(rawSum.observed_only_count ?? 0),
          observed_module_count: Number(rawSum.observed_module_count ?? 0),
        },
        caveats,
      };
    }
    return {
      available: false,
      schema_version: "1.0",
      reason: "No runtime artifact loaded for this snapshot. Load a .json artifact in Investigate -> Runtime.",
      provenance: null,
      commit_match: "none",
      edges: [],
      modules: [],
      summary: {
        static_edge_count: 0,
        static_and_observed_count: 0,
        static_only_unobserved_count: 0,
        observed_only_count: 0,
        observed_module_count: 0,
      },
      caveats: [DEFAULT_RUNTIME_CAVEAT],
    };
  }

  function classifyEntityRuntimeVisual(entity, kind, commit) {
    const overlay = getActiveRuntimeOverlay(commit);
    if (!overlay.available) return PALETTE.slate;
    if (kind === "module") {
      const mid = String((entity && (entity.id || entity.module_name)) || "");
      const mname = String((entity && entity.module_name) || "");
      const match = overlay.modules.find((m) => m && (m.module === mid || m.module === mname));
      const status = match ? match.status : "static_only_unobserved";
      return RUNTIME_VISUAL_META[status] || RUNTIME_VISUAL_META.static_only_unobserved;
    }
    if (kind === "context") {
      const cid = String((entity && entity.id) || "");
      const ctxMods = getVisibleModules(commit).filter((m) => m.context === cid);
      const anyObs = ctxMods.some((m) => overlay.modules.some((rm) => rm && rm.status === "static_and_observed" && (rm.module === m.id || rm.module === m.module_name)));
      return anyObs ? RUNTIME_VISUAL_META.static_and_observed : RUNTIME_VISUAL_META.static_only_unobserved;
    }
    return PALETTE.slate;
  }

  function collectDeliveryMapSummary(commit) {
    const dm = commit && commit.delivery_map && typeof commit.delivery_map === "object"
      ? commit.delivery_map
      : null;
    const defaultStages = ["setup", "install", "verify", "test", "build", "package", "publish"];
    const defaultCaveat = "Static workflow reading only: no commands are executed, workflow presence does not imply passing runs, and only logical CI secret names are shown (zero values).";
    const rawSum = dm && dm.summary && typeof dm.summary === "object" ? dm.summary : {};
    const rawExec = dm && dm.execution_results && typeof dm.execution_results === "object"
      ? dm.execution_results
      : null;
    const workflows = dm && Array.isArray(dm.workflows) ? dm.workflows : [];
    const stages = dm && Array.isArray(dm.stages) ? dm.stages : [];
    const artifacts = dm && Array.isArray(dm.artifacts) ? dm.artifacts : [];
    const manifestTargets = dm && Array.isArray(dm.manifest_targets) ? dm.manifest_targets : [];
    const ciSecretRefs = dm && Array.isArray(dm.ci_secret_refs) ? dm.ci_secret_refs : [];
    const caveats = dm && Array.isArray(dm.caveats) && dm.caveats.length ? dm.caveats.map((c) => String(c)) : [defaultCaveat];

    return {
      available: Boolean(dm),
      rulesVersion: dm && dm.rules_version ? String(dm.rules_version) : "1.0.0",
      stageOrder: dm && Array.isArray(dm.stage_order) && dm.stage_order.length ? dm.stage_order.map((s) => String(s)) : defaultStages,
      workflows,
      stages,
      artifacts,
      manifestTargets,
      ciSecretRefs,
      executionResults: rawExec
        ? {
            available: Boolean(rawExec.available),
            source: rawExec.source || null,
            commit_sha: rawExec.commit_sha || null,
            collected_at: rawExec.collected_at || null,
            reason: String(rawExec.reason || (rawExec.available ? "Execution results available." : "No CI execution results collected.")),
            runs: Array.isArray(rawExec.runs) ? rawExec.runs : [],
          }
        : {
            available: false,
            source: null,
            commit_sha: null,
            collected_at: null,
            reason: "No CI execution results collected for this snapshot.",
            runs: [],
          },
      summary: {
        workflow_count: Number(rawSum.workflow_count ?? workflows.length),
        job_count: Number(rawSum.job_count ?? workflows.reduce((acc, w) => acc + (Array.isArray(w && w.jobs) ? w.jobs.length : 0), 0)),
        step_count: Number(rawSum.step_count ?? stages.reduce((acc, s) => acc + (Array.isArray(s && s.steps) ? s.steps.length : 0), 0)),
        command_count: Number(rawSum.command_count ?? 0),
        artifact_count: Number(rawSum.artifact_count ?? artifacts.length),
        secret_ref_count: Number(rawSum.secret_ref_count ?? ciSecretRefs.length),
        manifest_target_count: Number(rawSum.manifest_target_count ?? manifestTargets.length),
      },
      caveats,
      caveat: caveats[0],
    };
  }

  function lensStyle(entity, kind, commit, diff, overrideLens) {
    const lens = overrideLens || state.lens;
    if (lens === "effects") {
      return classifyEntityEffectsVisual(entity, kind);
    }
    if (lens === "config") {
      return classifyEntityConfigVisual(entity, kind, commit);
    }
    if (lens === "persistence") {
      return classifyEntityPersistenceVisual(entity, kind, commit);
    }
    if (lens === "errors") {
      return classifyEntityErrorVisual(entity, kind, commit);
    }
    if (lens === "concurrency") {
      return classifyEntityConcurrencyVisual(entity, kind, commit);
    }
    if (lens === "ownership") {
      return classifyEntityOwnershipVisual(entity, kind, commit);
    }
    if (lens === "runtime") {
      return classifyEntityRuntimeVisual(entity, kind, commit);
    }
    if (lens === "diff") {
      if (state.mode !== "diff" && (!commit || !Array.isArray(commit.parents) || !commit.parents.length)) {
        return PALETTE.slate;
      }
      let st = "unchanged";
      if (kind === "context") st = diff.contextStatus.get(normCtx(entity.id)) || "unchanged";
      else if (kind === "module") st = diff.moduleStatus.get(entity.id) || "unchanged";
      else st = diff.symbolStatus.get(entity.id) || "unchanged";
      if (st === "added") return PALETTE.green;
      if (st === "modified") return PALETTE.amber;
      if (st === "removed") return PALETTE.rose;
      return PALETTE.slate;
    }
    if (lens === "hotspots") {
      const churnState = getCommitChurnState(commit);
      if (!churnState.available) return PALETTE.slate;
      const mods = getVisibleModules(commit);
      let maxHeat = 1;
      for (const m of mods) {
        const hs = computeHotspotScore(m, "module");
        const mLoc = Number(m.loc || 0);
        if (hs.maxCc > 0 && mLoc >= 10 && !m.is_stub && m.is_populated) {
          maxHeat = Math.max(maxHeat, hs.score);
        }
      }
      if (kind === "context") {
        const popFiles = Number(entity.populated_files || 0);
        const hs = computeHotspotScore(entity, "context");
        const loc = Number(entity.loc || 0);
        const band = classifyHotspotBand(hs.churn, hs.maxCc, loc, popFiles === 0, maxHeat);
        return HOTSPOT_BAND_PALETTE[band] || PALETTE.slate;
      }
      if (kind === "module") {
        const isStub = Boolean(entity.is_stub) || !entity.is_populated;
        const hs = computeHotspotScore(entity, "module");
        const band = classifyHotspotBand(hs.churn, hs.maxCc, entity.loc || 0, isStub, maxHeat);
        return HOTSPOT_BAND_PALETTE[band] || PALETTE.slate;
      }
      const symHs = computeHotspotScore(entity, "symbol");
      const symBand = classifyHotspotBand(symHs.churn, symHs.maxCc, entity.loc || 10, false, 15);
      return HOTSPOT_BAND_PALETTE[symBand] || PALETTE.slate;
    }
    if (lens === "quality") {
      if (kind === "module") return qualityColor(entity);
      if (kind === "context") {
        const popFiles = Number(entity.populated_files || 0);
        if (popFiles < 2) {
          return { fill: "#f1f5f9", stroke: "#94a3b8", text: "#475569", style: "dashed" };
        }
        const ratio = entity.files ? popFiles / entity.files : 0;
        if ((entity.test_count || 0) > 0 && ratio >= 0.6) return PALETTE.green;
        if ((entity.test_count || 0) > 0 || ratio >= 0.3) return PALETTE.amber;
        return PALETTE.rose;
      }
      return entity.doc_summary ? PALETTE.green : PALETTE.amber;
    }
    if (lens === "adr" && state.adrRef) {
      const targetDocId = normalizeDocId(state.adrRef);
      const refs = Array.isArray(entity.refs) ? entity.refs : [];
      if (refs.some((r) => normalizeDocId(r) === targetDocId)) return PALETTE.hero;
      return { fill: "#f8fafc", stroke: "#cbd5e1", text: "#94a3b8", style: "dashed" };
    }
    if (kind === "module" && !entity.is_populated) return PALETTE.slate;
    return zoneColor(entity.zone || entity.layer || "", kind);
  }

  // ── Initialization & Controls ───────────────────────────────────────────────
  function formatBranchOptionLabel(b) {
    const codePrefix = b.branch_code ? `${b.branch_code} ` : "";
    if (b.is_default || b.name === defaultBranchName) {
      return `${codePrefix}${b.name} (${b.commit_count}) ★`;
    }
    const deltaPart = b.unique_commit_count > 0 ? `, +${b.unique_commit_count} vs ${defaultBranchName}` : "";
    return `${codePrefix}${b.name} (${b.commit_count}${deltaPart})`;
  }

  function renderBranchBadge() {
    const badge = document.getElementById("branch-delta-badge");
    if (!badge) return;
    const active = getActiveBranch();
    if (active && active.name !== defaultBranchName && !active.is_default && active.unique_commit_count > 0) {
      badge.textContent = `+${active.unique_commit_count} vs ${defaultBranchName}`;
      badge.hidden = false;
    } else {
      badge.textContent = "";
      badge.hidden = true;
    }
  }

  function populateBranchSelect() {
    const branchSel = document.getElementById("branch-select");
    if (!branchSel) return;
    clear(branchSel);
    for (const b of branches) {
      branchSel.appendChild(el("option", { value: b.name, text: formatBranchOptionLabel(b) }));
    }
    branchSel.value = state.activeBranch;
    renderBranchBadge();
  }

  function syncTimelineBounds() {
    const indices = getActiveBranchIndices();
    state.branchPos = clamp(state.branchPos, 0, Math.max(0, indices.length - 1));
    state.commitIndex = indices.length ? indices[state.branchPos] : 0;
    renderGitGraphTimeline();
    syncWave26Chrome();
  }

  function populateCommitSelectWithGroups(sel, activeBranchName, activeSet) {
    clear(sel);
    if (!commits.length) return;

    const branchByName = new Map(branches.map((b) => [b.name, b]));
    const activeBranchObj = branchByName.get(activeBranchName) || getActiveBranch();

    // Group 1: Branch tips for one-click cross-branch comparison.
    const tipsGroup = el("optgroup", { label: "Branch Tips" });
    for (const b of branches) {
      const tipIdx = getBranchTipIndex(b);
      const c = commits[tipIdx];
      if (!c) continue;
      const optLabel = formatDiffOptionLabel(c, b, b.commit_indices.length || tipIdx + 1);
      tipsGroup.appendChild(el("option", {
        value: String(tipIdx),
        text: optLabel,
        title: optLabel,
      }));
    }
    sel.appendChild(tipsGroup);

    // Group 2: Commits belonging to the active branch.
    const activeIndices = getActiveBranchIndices();
    const activeLabel = activeBranchObj && activeBranchObj.branch_code
      ? `${activeBranchObj.branch_code} ${activeBranchName}`
      : activeBranchName;
    const activeGroup = el("optgroup", { label: `Active Branch (${activeLabel})` });
    activeIndices.forEach((globalIdx, pos) => {
      const c = commits[globalIdx];
      if (!c) return;
      const optLabel = formatDiffOptionLabel(c, activeBranchObj, pos + 1);
      activeGroup.appendChild(el("option", {
        value: String(globalIdx),
        text: optLabel,
        title: optLabel,
      }));
    });
    sel.appendChild(activeGroup);

    // Group 3: Commits residing solely on other branches.
    const otherCommits = commits.filter((c) => !activeSet.has(c.index));
    if (otherCommits.length > 0) {
      const otherGroup = el("optgroup", { label: "Other Branches" });
      for (const c of otherCommits) {
        const tag = Array.isArray(c.branches) && c.branches.length > 0 ? c.branches[0] : "other";
        const otherBranch = branchByName.get(tag) || { name: tag, branch_code: "" };
        const optLabel = formatDiffOptionLabel(c, otherBranch, c.index + 1);
        otherGroup.appendChild(el("option", {
          value: String(c.index),
          text: optLabel,
          title: optLabel,
        }));
      }
      sel.appendChild(otherGroup);
    }
  }

  function populateDiffPickers() {
    const baseSel = document.getElementById("diff-base-select");
    const targetSel = document.getElementById("diff-target-select");
    if (!baseSel || !targetSel) return;

    const activeIndices = getActiveBranchIndices();
    const activeSet = new Set(activeIndices);
    populateCommitSelectWithGroups(baseSel, state.activeBranch, activeSet);
    populateCommitSelectWithGroups(targetSel, state.activeBranch, activeSet);

    state.baseIndex = clamp(state.baseIndex, 0, Math.max(0, commits.length - 1));
    state.targetIndex = clamp(state.targetIndex, 0, Math.max(0, commits.length - 1));
    baseSel.value = String(state.baseIndex);
    targetSel.value = String(state.targetIndex);
    const baseOpt = baseSel.options[baseSel.selectedIndex];
    const targetOpt = targetSel.options[targetSel.selectedIndex];
    baseSel.title = baseOpt ? baseOpt.textContent || "" : "";
    targetSel.title = targetOpt ? targetOpt.textContent || "" : "";
  }

  function switchBranch(newBranchName) {
    if (state.playing) togglePlay();
    const nextBranch = branches.find((b) => b.name === newBranchName);
    if (!nextBranch) return;

    // Reset branch-local navigation and selection state to avoid stale symbols.
    state.activeBranch = nextBranch.name;
    const indices = nextBranch.commit_indices;
    state.branchPos = Math.max(0, indices.length - 1);
    state.commitIndex = indices.length ? indices[state.branchPos] : 0;
    state.scope = { context: null, module: null, cls: null };
    state.viewportMemory = {};
    lastGraphViewportKey = null;
    state.treemapScope = { context: null, module: null };
    state.blastRadius = false;
    state.blastMode = "all";
    state.blastScope = null;
    state.selected = null;
    state.selectedIds = [];
    state.selectedEdge = null;
    state.z1DepFilter = "all";
    state.collapsedZ1Contexts = new Set();
    state.expandedDenseGroups = new Set();
    state.showCyclesInInspector = false;
    state.diffCache = null;

    if (state.mode === "diff") {
      state.baseIndex = clamp(state.baseIndex, 0, Math.max(0, commits.length - 1));
      state.targetIndex = clamp(state.targetIndex, 0, Math.max(0, commits.length - 1));
    } else {
      state.baseIndex = indices.length > 1 ? indices[indices.length - 2] : state.commitIndex;
      state.targetIndex = state.commitIndex;
    }

    renderBranchBadge();
    syncTimelineBounds();
    populateDiffPickers();
    renderAll();
    announce(`Switched to branch ${nextBranch.name} (${indices.length} commits)`);
  }

  function stopPlayIfRunning() {
    if (state.playing) {
      state.playing = false;
      if (state.playTimer !== null) {
        clearInterval(state.playTimer);
        state.playTimer = null;
      }
      const btn = document.getElementById("btn-play-toggle");
      if (btn) {
        btn.textContent = "▶";
        btn.setAttribute("aria-pressed", "false");
        btn.setAttribute("aria-label", "Play commit evolution");
      }
    }
  }

  function hydratePayload(newPayload) {
    // Stop active playback and tear down prior Cytoscape graph cleanly.
    stopPlayIfRunning();
    if (activeLayout) {
      try { activeLayout.stop(); } catch (_err) { /* ignore stale stop errors */ }
      activeLayout = null;
    }
    graphRenderGen += 1;
    if (cyInstance && !cyInstance.destroyed()) {
      try { cyInstance.destroy(); } catch (_err) { /* ignore destroy errors */ }
    }
    cyInstance = null;

    // Rebuild immutable-ish module bindings for branches, commits, and lineage.
    const bounds = applyPayloadBindings(newPayload);

    // Reset state across all 5 axes: Branch, Time, Zoom, Projections, Lenses, Diff, Search, Inspector.
    state.activeBranch = defaultBranchName;
    state.branchPos = bounds.initialBranchPos;
    state.commitIndex = bounds.initialCommitIndex;
    state.mode = "snapshot";
    state.baseIndex = bounds.initialIndices.length > 1
      ? bounds.initialIndices[bounds.initialIndices.length - 2]
      : bounds.initialCommitIndex;
    state.targetIndex = bounds.initialCommitIndex;
    state.activeTab = "panel-graph";
    state.zoomLevel = 0;
    state.showStubs = true;
    state.includeGenerated = false;
    state.scope = { context: null, module: null, cls: null };
    state.viewportMemory = {};
    lastGraphViewportKey = null;
    state.lens = "architecture";
    state.adrRef = "";
    state.selected = null;
    state.selectedIds = [];
    state.selectedEdge = null;
    state.blastRadius = false;
    state.blastMode = "all";
    state.blastScope = null;
    state.z1DepFilter = "all";
    state.collapsedZ1Contexts = new Set();
    state.expandedDenseGroups = new Set();
    state.showCyclesInInspector = false;
    state.showRulesInInspector = false;
    state.activeDocId = null;
    state.docReturnState = null;
    state.diffDrawerOpen = true;
    state.treemapMetric = "loc";
    state.treemapScope = { context: null, module: null };
    state.dsmScope = "contexts";
    state.dsmContextFilter = "all";
    state.effectsKindFilter = "all";
    state.effectsCategoryFilter = "all";
    state.effectsPurityFilter = "all";
    state.effectsSearchQuery = "";
    state.effectsSortKey = "purity";
    state.effectsSortDir = "desc";
    state.configFilter = "all";
    state.configSearchQuery = "";
    state.configSortKey = "name";
    state.configSortDir = "asc";
    state.surfaceBaseIndex = null;
    state.surfaceTargetIndex = null;
    state.surfaceFilter = "all";
    state.surfaceSearchQuery = "";
    state.surfaceSortKey = "symbol";
    state.surfaceSortDir = "asc";
    state.depsBaseIndex = null;
    state.depsFilter = "all";
    state.depsSearchQuery = "";
    state.depsSortKey = "name";
    state.depsSortDir = "asc";
    state.showExternalBoundary = false;
    state.dsmSort = "context_layer";
    state.dsmSearch = "";
    state.dsmCyclesOnly = false;
    state.dsmViolationsOnly = false;
    state.selectedDsmCellKey = null;
    state.commitsFilter = "";
    state.commitsAuthorFilter = "all";
    state.treeFilter = "";
    state.treeExpanded = new Set();
    state.lineageFilter = "";
    state.lineageState = "all";
    state.searchActiveIdx = 0;
    state.diffCache = null;
    state.diffCacheKey = "";
    searchItems = [];
    const genVal = Number(newPayload && newPayload.payload_generation);
    const nextGen = Number.isFinite(genVal) && genVal >= 1 ? genVal : 1;
    state.payloadGeneration = nextGen;
    workspaceState.payloadGeneration = nextGen;
    workspaceState.backfillWaitMessage = "";
    updateProvisionalMetricsBadge(newPayload && newPayload.provisional_metrics);
    renderBackfillStatusStrip(null, newPayload);
    renderTimelineStateLegend();

    // Update target repository identity strip while keeping fixed viewer identity (ATL / Code Atlas).
    const repoLabel = String(payload.repo_name || "ATL");
    const selfView = isSelfViewPayload(payload);
    const detectedLangs = detectPayloadLanguages(payload);
    const brandNode = document.getElementById("brand-mark");
    if (brandNode && !brandNode.textContent.trim()) brandNode.textContent = "ATL";
    const titleNode = document.getElementById("atlas-title");
    if (titleNode) titleNode.textContent = repoLabel;
    const langPill = document.getElementById("identity-languages-pill");
    if (langPill) langPill.textContent = detectedLangs.join(" · ") || "Unknown";
    document.title = `${repoLabel} | Code Atlas`;

    // Sync controls to reset state without duplicating listeners.
    const diffToggleBtn = document.getElementById("btn-diff-toggle");
    const diffPickers = document.getElementById("diff-pickers");
    if (diffToggleBtn) diffToggleBtn.setAttribute("aria-pressed", "false");
    if (diffPickers) diffPickers.hidden = true;
    state.timelineWaitMessage = "";
    state.timelineZoom = 1;

    const lensSel = document.getElementById("lens-select");
    const adrSel = document.getElementById("adr-select");
    const adrLabel = document.getElementById("adr-select-label");
    const adrReaderBtn = document.getElementById("btn-open-adr-reader");
    if (lensSel) lensSel.value = "architecture";
    if (adrSel) adrSel.hidden = true;
    if (adrLabel) adrLabel.hidden = true;
    if (adrReaderBtn) adrReaderBtn.hidden = true;

    document.querySelectorAll(".zoom-btn").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(Number(btn.dataset.zoom) === 0));
    });
    const stubChk = document.getElementById("chk-show-stubs");
    if (stubChk) stubChk.checked = true;

    document.querySelectorAll('[role="tab"]').forEach((tab, idx) => {
      const isGraph = tab.dataset.panel === "panel-graph";
      tab.setAttribute("aria-selected", String(isGraph));
      tab.setAttribute("tabindex", isGraph ? "0" : "-1");
      const panel = document.getElementById(tab.dataset.panel);
      if (panel) panel.hidden = !isGraph;
      if (idx === 0 && !isGraph) tab.setAttribute("tabindex", "-1");
    });

    const treeFilterInput = document.getElementById("tree-filter");
    if (treeFilterInput) treeFilterInput.value = "";
    const linFilterInput = document.getElementById("lineage-filter");
    if (linFilterInput) linFilterInput.value = "";
    const linStateSel = document.getElementById("lineage-state-filter");
    if (linStateSel) linStateSel.value = "all";
    const zoomPct = document.getElementById("graph-zoom-pct");
    if (zoomPct) zoomPct.textContent = "100%";

    populateBranchSelect();
    syncTimelineBounds();
    populateDiffPickers();
    renderSnapshotAgeBadge(workspaceState.lastLoadMeta, payload);
    renderAll();
  }

  function initUI() {
    if (uiBound) return;
    uiBound = true;

    const branchSel = document.getElementById("branch-select");
    const baseSel = document.getElementById("diff-base-select");
    const targetSel = document.getElementById("diff-target-select");
    const swapBtn = document.getElementById("btn-diff-swap");

    if (branchSel) {
      branchSel.addEventListener("change", () => switchBranch(branchSel.value));
    }

    const firstBtn = document.getElementById("btn-timeline-first");
    const lastBtn = document.getElementById("btn-timeline-last");
    if (firstBtn) {
      firstBtn.addEventListener("click", () => jumpToBranchEndpoint("first"));
    }
    if (lastBtn) {
      lastBtn.addEventListener("click", () => jumpToBranchEndpoint("last"));
    }

    const zoomOutBtn = document.getElementById("btn-timeline-zoom-out");
    const zoomInBtn = document.getElementById("btn-timeline-zoom-in");
    const zoomResetBtn = document.getElementById("btn-timeline-zoom-reset");
    if (zoomOutBtn) zoomOutBtn.addEventListener("click", () => setTimelineZoom(state.timelineZoom / 1.25));
    if (zoomInBtn) zoomInBtn.addEventListener("click", () => setTimelineZoom(state.timelineZoom * 1.25));
    if (zoomResetBtn) zoomResetBtn.addEventListener("click", () => setTimelineZoom(1));

    initTimelineViewportInteractions();
    initCommitHashPopover();

    document.getElementById("btn-prev-commit").addEventListener("click", () => stepCommit(-1));
    document.getElementById("btn-next-commit").addEventListener("click", () => stepCommit(1));
    document.getElementById("btn-play-toggle").addEventListener("click", togglePlay);
    const playSpeedSel = document.getElementById("play-speed-select");
    if (playSpeedSel) {
      playSpeedSel.addEventListener("change", () => {
        const nextSpeed = Number(playSpeedSel.value);
        state.playSpeed = Number.isFinite(nextSpeed) && nextSpeed > 0 ? nextSpeed : 1;
        if (state.playing) {
          clearInterval(state.playTimer);
          state.playTimer = null;
          state.playing = false;
          togglePlay();
        }
      });
    }
    const sizeMetricSel = document.getElementById("graph-size-metric");
    if (sizeMetricSel) {
      sizeMetricSel.value = state.graphSizeMetric;
      sizeMetricSel.addEventListener("change", () => {
        state.graphSizeMetric = sizeMetricSel.value || "uniform";
        renderUniversalLegend(document.getElementById("universal-legend-bar"), state.activeTab, getActiveCommit());
        renderBlueprintGraph();
        renderInspector();
      });
    }
    const diffToggleBtn = document.getElementById("btn-diff-toggle");
    if (diffToggleBtn) {
      diffToggleBtn.addEventListener("click", () => {
        setMode(state.mode === "diff" ? "snapshot" : "diff");
      });
    }

    baseSel.addEventListener("change", () => {
      state.baseIndex = Number(baseSel.value);
      const opt = baseSel.options[baseSel.selectedIndex];
      baseSel.title = opt ? opt.textContent || "" : "";
      state.diffCache = null;
      renderAll();
    });
    targetSel.addEventListener("change", () => {
      state.targetIndex = Number(targetSel.value);
      const opt = targetSel.options[targetSel.selectedIndex];
      targetSel.title = opt ? opt.textContent || "" : "";
      const posInBranch = getActiveBranchIndices().indexOf(state.targetIndex);
      if (posInBranch >= 0) {
        state.branchPos = posInBranch;
        state.commitIndex = state.targetIndex;
      }
      state.diffCache = null;
      renderAll();
    });

    if (swapBtn) {
      swapBtn.addEventListener("click", () => {
        const tmp = state.baseIndex;
        state.baseIndex = state.targetIndex;
        state.targetIndex = tmp;
        baseSel.value = String(state.baseIndex);
        targetSel.value = String(state.targetIndex);
        state.diffCache = null;
        renderAll();
        announce("Swapped Base A and Target B commits.");
      });
    }

    const diffDrawerToggle = document.getElementById("btn-toggle-diff-drawer");
    if (diffDrawerToggle) {
      diffDrawerToggle.addEventListener("click", () => {
        state.diffDrawerOpen = !state.diffDrawerOpen;
        renderDiffDrawer();
      });
    }

    const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
    tabs.forEach((tab, idx) => {
      tab.addEventListener("click", () => activateTab(tab));
      tab.addEventListener("keydown", (e) => {
        let next = -1;
        if (e.key === "ArrowRight") next = (idx + 1) % tabs.length;
        else if (e.key === "ArrowLeft") next = (idx - 1 + tabs.length) % tabs.length;
        else if (e.key === "Home") next = 0;
        else if (e.key === "End") next = tabs.length - 1;
        if (next >= 0) {
          e.preventDefault();
          tabs[next].focus();
          activateTab(tabs[next]);
        }
      });
    });

    const lensSel = document.getElementById("lens-select");
    const adrSel = document.getElementById("adr-select");
    const adrReaderBtn = document.getElementById("btn-open-adr-reader");
    lensSel.addEventListener("change", () => {
      const prevLens = state.lens;
      state.lens = lensSel.value;
      const showAdr = state.lens === "adr";
      adrSel.hidden = !showAdr;
      document.getElementById("adr-select-label").hidden = !showAdr;
      if (showAdr) populateAdrSelect();
      if (adrReaderBtn) adrReaderBtn.hidden = !showAdr || !state.adrRef;

      // Pure lens restyle avoids element removal and ELK relayout when topology is unchanged (AP-17).
      const commit = getActiveCommit();
      const canRestyleInPlace = (
        state.activeTab === "panel-graph" &&
        prevLens !== "diff" &&
        state.lens !== "diff" &&
        commit &&
        cyInstance &&
        !cyInstance.destroyed() &&
        cyInstance.elements().length > 0 &&
        getBlueprintTopologyKey(commit) === lastBlueprintTopologyKey
      );
      if (canRestyleInPlace) {
        restyleBlueprintForLens();
        renderLensNoticeBanner();
        renderInspector();
        syncWave26Chrome();
        syncAtlasHashState();
        pushNavHistory(false);
        return;
      }
      renderAll();
    });
    adrSel.addEventListener("change", () => {
      state.adrRef = adrSel.value;
      if (adrReaderBtn) adrReaderBtn.hidden = state.lens !== "adr" || !state.adrRef;
      renderAll();
    });
    if (adrReaderBtn) {
      adrReaderBtn.addEventListener("click", () => {
        if (state.adrRef) openDocumentReader(state.adrRef);
      });
    }

    document.querySelectorAll(".zoom-btn").forEach((btn) => {
      btn.addEventListener("click", () => setSemanticZoom(Number(btn.dataset.zoom)));
    });
    const stubChk = document.getElementById("chk-show-stubs");
    stubChk.checked = state.zoomLevel === 0;
    state.showStubs = stubChk.checked;
    stubChk.addEventListener("change", () => {
      state.showStubs = stubChk.checked;
      renderBlueprintGraph();
    });

    const extBoundaryChk = document.getElementById("chk-show-external-boundary");
    if (extBoundaryChk) {
      extBoundaryChk.checked = Boolean(state.showExternalBoundary);
      extBoundaryChk.addEventListener("change", () => {
        state.showExternalBoundary = extBoundaryChk.checked;
        syncAtlasHashState();
        updateGraphFilterCounts(getActiveCommit());
        renderBlueprintGraph();
      });
    }

    const genChk = document.getElementById("chk-include-generated");
    if (genChk) {
      genChk.checked = Boolean(state.includeGenerated);
      genChk.addEventListener("change", () => {
        state.includeGenerated = genChk.checked;
        renderAll();
      });
    }

    document.getElementById("btn-zoom-in").addEventListener("click", () => zoomGraphBy(1.2));
    document.getElementById("btn-zoom-out").addEventListener("click", () => zoomGraphBy(1 / 1.2));
    document.getElementById("btn-zoom-fit").addEventListener("click", fitGraph);

    document.querySelectorAll(".tm-metric-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.treemapMetric = btn.dataset.metric;
        document.querySelectorAll(".tm-metric-btn").forEach((b) => {
          b.setAttribute("aria-pressed", String(b === btn));
        });
        renderTreemap();
      });
    });

    document.querySelectorAll(".dsm-scope-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.dsmScope = btn.dataset.scope;
        state.selectedDsmCellKey = null;
        document.querySelectorAll(".dsm-scope-btn").forEach((b) => {
          b.setAttribute("aria-pressed", String(b === btn));
        });
        renderDSM();
      });
    });

    const dsmCtxFilter = document.getElementById("dsm-context-filter");
    if (dsmCtxFilter) {
      dsmCtxFilter.addEventListener("change", (e) => {
        state.dsmContextFilter = e.target.value || "all";
        state.selectedDsmCellKey = null;
        renderDSM();
      });
    }
    const dsmSortSelect = document.getElementById("dsm-sort-select");
    if (dsmSortSelect) {
      dsmSortSelect.addEventListener("change", (e) => {
        state.dsmSort = e.target.value || "context_layer";
        renderDSM();
      });
    }
    const dsmSearchInput = document.getElementById("dsm-search");
    if (dsmSearchInput) {
      dsmSearchInput.addEventListener("input", (e) => {
        state.dsmSearch = e.target.value.trim().toLowerCase();
        renderDSM();
      });
    }
    const dsmCyclesChk = document.getElementById("chk-dsm-cycles-only");
    if (dsmCyclesChk) {
      dsmCyclesChk.addEventListener("change", (e) => {
        state.dsmCyclesOnly = e.target.checked;
        state.selectedDsmCellKey = null;
        renderDSM();
      });
    }
    const dsmViolChk = document.getElementById("chk-dsm-violations-only");
    if (dsmViolChk) {
      dsmViolChk.addEventListener("change", (e) => {
        state.dsmViolationsOnly = e.target.checked;
        state.selectedDsmCellKey = null;
        renderDSM();
      });
    }
    const commitsJumpBtn = document.getElementById("btn-commits-list");
    if (commitsJumpBtn) {
      commitsJumpBtn.addEventListener("click", () => {
        const analyticsTab = document.getElementById("tab-analytics");
        if (analyticsTab) activateTab(analyticsTab);
        const panel = document.getElementById("commits-panel");
        const scroller = panel && panel.closest(".analytics-scroll");
        if (panel && scroller) {
          scroller.scrollTo({ top: Math.max(0, panel.offsetTop - 12), behavior: "smooth" });
        }
      });
    }
    const commitsFilterInput = document.getElementById("commits-filter");
    if (commitsFilterInput) {
      commitsFilterInput.addEventListener("input", (e) => {
        state.commitsFilter = e.target.value || "";
        renderCommitsList();
      });
    }
    const commitsAuthorSelect = document.getElementById("commits-author-filter");
    if (commitsAuthorSelect) {
      commitsAuthorSelect.addEventListener("change", (e) => {
        state.commitsAuthorFilter = e.target.value || "all";
        renderCommitsList();
      });
    }

    document.getElementById("tree-filter").addEventListener("input", (e) => {
      state.treeFilter = e.target.value.trim().toLowerCase();
      renderTree();
    });
    document.querySelectorAll(".tree-kind-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.treeKindFilter = btn.dataset.kind || "all";
        document.querySelectorAll(".tree-kind-btn").forEach((b) => {
          b.setAttribute("aria-pressed", String(b === btn));
        });
        renderTree();
      });
    });
    const treeSortSel = document.getElementById("tree-sort-select");
    if (treeSortSel) {
      treeSortSel.addEventListener("change", (e) => {
        state.treeSort = e.target.value || "name";
        renderTree();
      });
    }
    const attentionSel = document.getElementById("attention-filter-select");
    if (attentionSel) {
      attentionSel.addEventListener("change", (e) => {
        state.attentionFilter = e.target.value || "all";
        if (state.activeTab === "panel-graph") renderBlueprintGraph();
        else if (state.activeTab === "panel-treemap") renderTreemap();
        else if (state.activeTab === "panel-tree") renderTree();
      });
    }
    const hotspotWindowSel = document.getElementById("hotspot-window-select");
    if (hotspotWindowSel) {
      hotspotWindowSel.addEventListener("change", (e) => {
        state.hotspotWindow = e.target.value || "commits:20";
        renderHotspotScatter();
      });
    }
    document.querySelectorAll(".hotspot-cat-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.hotspotCategoryFilter = btn.dataset.category || "all";
        document.querySelectorAll(".hotspot-cat-btn").forEach((b) => {
          b.setAttribute("aria-pressed", String(b === btn));
        });
        renderHotspotScatter();
      });
    });
    const hideFrozenChk = document.getElementById("chk-hotspot-hide-frozen");
    if (hideFrozenChk) {
      hideFrozenChk.addEventListener("change", (e) => {
        state.hotspotHideFrozen = e.target.checked;
        renderHotspotScatter();
      });
    }
    document.getElementById("btn-tree-expand").addEventListener("click", () => {
      const c = getActiveCommit();
      if (!c) return;
      for (const ctx of c.contexts || []) state.treeExpanded.add(`ctx:${ctx.id}`);
      for (const mod of c.modules || []) state.treeExpanded.add(`mod:${mod.id}`);
      renderTree();
    });
    document.getElementById("btn-tree-collapse").addEventListener("click", () => {
      state.treeExpanded.clear();
      renderTree();
    });

    document.getElementById("lineage-filter").addEventListener("input", (e) => {
      state.lineageFilter = e.target.value.trim().toLowerCase();
      state.lineageLimit = 100;
      renderLineageTable();
    });
    document.getElementById("lineage-state-filter").addEventListener("change", (e) => {
      state.lineageState = e.target.value;
      state.lineageLimit = 100;
      renderLineageTable();
    });
    document.querySelectorAll(".lineage-sort-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const col = btn.dataset.sort;
        if (!col) return;
        if (state.lineageSortCol === col) {
          state.lineageSortDir = state.lineageSortDir === "asc" ? "desc" : "asc";
        } else {
          state.lineageSortCol = col;
          state.lineageSortDir = col === "created" || col === "last" ? "desc" : "asc";
        }
        renderLineageTable();
      });
    });
    const lineageMoreBtn = document.getElementById("btn-lineage-show-more");
    if (lineageMoreBtn) {
      lineageMoreBtn.addEventListener("click", () => {
        state.lineageLimit += 100;
        renderLineageTable();
      });
    }

    const toggleInspBtn = document.getElementById("btn-toggle-inspector");
    if (toggleInspBtn) toggleInspBtn.addEventListener("click", () => toggleInspector(true));
    const closeInspBtn = document.getElementById("btn-close-inspector");
    if (closeInspBtn) closeInspBtn.addEventListener("click", () => toggleInspector(true));

    const scopeCtxSel = document.getElementById("scope-context-select");
    const scopeModSel = document.getElementById("scope-module-select");
    const scopeClsSel = document.getElementById("scope-class-select");
    if (scopeCtxSel) {
      scopeCtxSel.addEventListener("change", () => {
        const nextCtx = scopeCtxSel.value || null;
        state.scope = { context: nextCtx, module: null, cls: null };
        if (nextCtx && state.zoomLevel === 0) {
          setSemanticZoom(1);
        } else {
          renderBlueprintGraph();
          renderInspector();
        }
      });
    }
    if (scopeModSel) {
      scopeModSel.addEventListener("change", () => {
        const nextMod = scopeModSel.value || null;
        state.scope.module = nextMod;
        state.scope.cls = null;
        if (nextMod && state.zoomLevel < 2) {
          setSemanticZoom(2);
        } else {
          renderBlueprintGraph();
          renderInspector();
        }
      });
    }
    if (scopeClsSel) {
      scopeClsSel.addEventListener("change", () => {
        state.scope.cls = scopeClsSel.value || null;
        renderBlueprintGraph();
        renderInspector();
      });
    }

    const z1DepSel = document.getElementById("z1-dep-filter");
    if (z1DepSel) {
      z1DepSel.addEventListener("change", () => {
        state.z1DepFilter = z1DepSel.value || "all";
        syncAtlasHashState();
        updateGraphFilterCounts(getActiveCommit());
        renderBlueprintGraph();
      });
    }
    const z1CollapseBtn = document.getElementById("btn-z1-collapse-all");
    if (z1CollapseBtn) {
      z1CollapseBtn.addEventListener("click", () => {
        const c = getActiveCommit();
        if (!c) return;
        for (const ctx of getEffectiveContexts(c)) {
          state.collapsedZ1Contexts.add(normCtx(ctx.id));
        }
        renderBlueprintGraph();
      });
    }
    const z1ExpandBtn = document.getElementById("btn-z1-expand-all");
    if (z1ExpandBtn) {
      z1ExpandBtn.addEventListener("click", () => {
        state.collapsedZ1Contexts.clear();
        renderBlueprintGraph();
      });
    }
    const cyclePill = document.getElementById("cycle-status-pill");
    if (cyclePill) {
      cyclePill.addEventListener("click", () => {
        state.selectedEdge = null;
        state.activeDocId = null;
        state.showRulesInInspector = false;
        state.showCyclesInInspector = true;
        if (!state.inspectorOpen) toggleInspector(true);
        renderInspector();
      });
    }
    ["rules-status-pill", "dsm-rules-status-pill"].forEach((pillId) => {
      const rulesPill = document.getElementById(pillId);
      if (rulesPill) {
        rulesPill.addEventListener("click", () => {
          state.selectedEdge = null;
          state.activeDocId = null;
          state.showCyclesInInspector = false;
          state.showRulesInInspector = true;
          if (!state.inspectorOpen) toggleInspector(true);
          renderInspector();
        });
      }
    });
    const minimapEl = document.getElementById("graph-minimap");
    if (minimapEl) {
      minimapEl.addEventListener("click", (ev) => {
        if (!cyInstance || cyInstance.destroyed()) return;
        const boundsData = minimapEl._mapBounds;
        if (!boundsData) return;
        const rect = minimapEl.getBoundingClientRect();
        const clickX = clamp(ev.clientX - rect.left, 0, rect.width);
        const clickY = clamp(ev.clientY - rect.top, 0, rect.height);
        const modelX = boundsData.x1 + (clickX / rect.width) * boundsData.w;
        const modelY = boundsData.y1 + (clickY / rect.height) * boundsData.h;
        const z = cyInstance.zoom();
        cyInstance.animate({
          pan: {
            x: cyInstance.width() / 2 - modelX * z,
            y: cyInstance.height() / 2 - modelY * z,
          },
        }, { duration: 160 });
      });
    }

    initExportsMenu();

    const cancelLoadingBtn = document.getElementById("btn-cancel-loading");
    if (cancelLoadingBtn) cancelLoadingBtn.addEventListener("click", () => { void cancelActiveAnalysis(); });
    const cancelBannerBtn = document.getElementById("btn-cancel-banner");
    if (cancelBannerBtn) cancelBannerBtn.addEventListener("click", () => { void cancelActiveAnalysis(); });

    const navBackBtn = document.getElementById("btn-nav-back");
    if (navBackBtn) navBackBtn.addEventListener("click", () => stepNavHistory(-1));
    const navFwdBtn = document.getElementById("btn-nav-fwd");
    if (navFwdBtn) navFwdBtn.addEventListener("click", () => stepNavHistory(1));

    const dismissUrlNoticeBtn = document.getElementById("btn-dismiss-url-notice");
    if (dismissUrlNoticeBtn) {
      dismissUrlNoticeBtn.addEventListener("click", () => {
        const notice = document.getElementById("url-restore-notice");
        if (notice) notice.hidden = true;
      });
    }

    initSearchDialog();
    initInspectorResizer();
    initGlossaryDialog();
    initHelpDialog();
    initSavedViewsMenu();
    initWave26Chrome();
    initInvestigateWorkbench();

    // Bind click and keyboard toggle on #commit-subject to expand truncated commit titles.
    const commitSubjectEl = document.getElementById("commit-subject");
    if (commitSubjectEl) {
      const toggleCommitSubject = () => {
        const expanded = commitSubjectEl.classList.toggle("is-expanded");
        commitSubjectEl.setAttribute("aria-expanded", String(expanded));
      };
      commitSubjectEl.addEventListener("click", toggleCommitSubject);
      commitSubjectEl.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          toggleCommitSubject();
        }
      });
    }

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        // Wave 31 (WCAG 2.2 SC 1.4.13): dismiss ephemeral hover/preview surfaces first
        // without clearing committed entity selection.
        if (typeof dismissTopHoverSurface === "function" && dismissTopHoverSurface()) {
          e.preventDefault();
          return;
        }
        // Leave Escape to topmost open modal dialog or popover when one is active.
        const hasOpenDialog = Boolean(document.querySelector("dialog[open]"));
        let hasOpenPopover = false;
        try {
          hasOpenPopover = Boolean(document.querySelector("[popover]:popover-open"));
        } catch (_err) {
          hasOpenPopover = Boolean(document.querySelector("[popover].is-open"));
        }
        if (!hasOpenDialog && !hasOpenPopover) {
          clearSelectionAndBlastRadius();
        }
        return;
      }
      const tag = (e.target && e.target.tagName) || "";
      const inInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || Boolean(e.target && e.target.isContentEditable);
      const isCtrlOrMetaK = (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k";
      if (!isCtrlOrMetaK && inInput) return;

      const action = resolveCockpitShortcutAction(e, state.activeTab, isSingleKeyShortcutsDisabled());
      if (!action) return;

      if (action.type === "search") {
        e.preventDefault();
        openSearchDialog();
      } else if (action.type === "help") {
        e.preventDefault();
        openHelpDialog();
      } else if (action.type === "history") {
        e.preventDefault();
        stepNavHistory(action.delta);
      } else if (action.type === "commit") {
        if (document.activeElement && document.activeElement.getAttribute("role") === "tab") return;
        stepCommit(action.delta);
      } else if (action.type === "endpoint") {
        e.preventDefault();
        jumpToBranchEndpoint(action.which);
      } else if (action.type === "play") {
        if (tag === "BUTTON" || tag === "A") return;
        e.preventDefault();
        togglePlay();
      } else if (action.type === "tab") {
        const tabBtn = document.querySelector(`[role="tab"][data-panel="${action.panel}"]`);
        if (tabBtn) {
          e.preventDefault();
          activateTab(tabBtn);
        }
      } else if (action.type === "zoom") {
        e.preventDefault();
        setSemanticZoom(action.level);
      }
    });

    window.addEventListener("hashchange", () => {
      if (isSyncingHash) return;
      if (window.location.hash && window.location.hash.startsWith("#v=1")) {
        restoreAtlasHashState(window.location.hash);
      }
    });

    hydratePayload(initialPayload);
    if (window.location.hash && window.location.hash.startsWith("#v=1")) {
      restoreAtlasHashState(window.location.hash);
    } else {
      pushNavHistory(true);
    }
    initWorkspaceServerMode();
  }

  const TIMELINE_LANE_COLORS = [
    "#1d4ed8", // lane 0 (#b1)
    "#0f766e", // lane 1 (#b2)
    "#7c3aed", // lane 2 (#b3)
    "#b45309", // lane 3 (#b4)
    "#be123c", // lane 4 (#b5)
    "#0369a1", // lane 5 (#b6)
  ];

  function computeGitGraphLayout(commitList, branchList, zoomScale) {
    const safeCommits = Array.isArray(commitList) ? commitList : [];
    const safeBranches = Array.isArray(branchList) ? branchList : [];
    const zoom = clamp(Number.isFinite(Number(zoomScale)) ? Number(zoomScale) : 1, 0.5, 4);
    const stepX = clamp(Math.round(92 * zoom), 42, 260);
    const laneHeight = 30;
    const leftPad = 44;
    const topPad = 28;
    const bottomPad = 36;
    const rightPad = 152;

    const branchLaneMap = new Map();
    const sortedBranches = safeBranches.slice().sort((a, b) => (a.branch_number || 9999) - (b.branch_number || 9999));
    sortedBranches.forEach((b, laneIdx) => {
      branchLaneMap.set(b.name, laneIdx);
    });

    const commitLaneMap = new Map();
    for (const b of sortedBranches) {
      const laneIdx = branchLaneMap.get(b.name) || 0;
      const bIndices = Array.isArray(b.commit_indices) ? b.commit_indices : [];
      for (const idx of bIndices) {
        if (!commitLaneMap.has(idx)) commitLaneMap.set(idx, laneIdx);
      }
    }

    const shaToNode = new Map();
    const nodes = safeCommits.map((c, arrPos) => {
      const cIdx = typeof c.index === "number" ? c.index : arrPos;
      let lane = commitLaneMap.has(cIdx) ? commitLaneMap.get(cIdx) : 0;
      if (!commitLaneMap.has(cIdx) && Array.isArray(c.branches) && c.branches.length > 0) {
        const matchLane = branchLaneMap.get(c.branches[0]);
        if (typeof matchLane === "number") lane = matchLane;
      }
      const x = leftPad + arrPos * stepX;
      const y = topPad + lane * laneHeight;
      const node = {
        commit: c,
        commitIndex: cIdx,
        arrPos,
        lane,
        color: TIMELINE_LANE_COLORS[lane % TIMELINE_LANE_COLORS.length],
        x,
        y,
        ingestionState: getCommitIngestionState(c),
        parents: Array.isArray(c.parents) ? c.parents.map((p) => String(p || "")) : [],
      };
      const fullSha = String(c.sha || "");
      const shortSha = String(c.short_sha || fullSha.slice(0, 7));
      if (fullSha) shaToNode.set(fullSha, node);
      if (shortSha && !shaToNode.has(shortSha)) shaToNode.set(shortSha, node);
      return node;
    });

    const edges = [];
    const byIndex = new Map(nodes.map((n) => [n.commitIndex, n]));
    for (let i = 0; i < nodes.length; i++) {
      const child = nodes[i];
      if (child.parents.length > 0) {
        const isMerge = child.parents.length >= 2;
        child.parents.forEach((pSha, pOrder) => {
          const parentNode = shaToNode.get(pSha) || shaToNode.get(pSha.slice(0, 7));
          if (parentNode && parentNode.commitIndex !== child.commitIndex) {
            edges.push({
              from: parentNode,
              to: child,
              isMerge: isMerge || pOrder > 0 || parentNode.lane !== child.lane,
              color: parentNode.lane === child.lane ? child.color : parentNode.color,
            });
          }
        });
      }
    }

    // Fallback linear connectors for legacy payloads without explicit parents arrays.
    if (edges.length === 0 && nodes.length > 1) {
      for (const b of sortedBranches) {
        const bIndices = Array.isArray(b.commit_indices) ? b.commit_indices : [];
        for (let k = 1; k < bIndices.length; k++) {
          const fromNode = byIndex.get(bIndices[k - 1]);
          const toNode = byIndex.get(bIndices[k]);
          if (fromNode && toNode) {
            edges.push({
              from: fromNode,
              to: toNode,
              isMerge: fromNode.lane !== toNode.lane,
              color: TIMELINE_LANE_COLORS[(branchLaneMap.get(b.name) || 0) % TIMELINE_LANE_COLORS.length],
            });
          }
        }
      }
    }

    const maxLane = nodes.reduce((acc, n) => Math.max(acc, n.lane), Math.max(0, sortedBranches.length - 1));
    const width = Math.max(360, leftPad + Math.max(0, nodes.length - 1) * stepX + rightPad);
    const height = Math.max(82, topPad + maxLane * laneHeight + bottomPad);

    const tipFlags = sortedBranches
      .map((b) => {
        const tipIdx = Array.isArray(b.commit_indices) && b.commit_indices.length > 0
          ? b.commit_indices[b.commit_indices.length - 1]
          : -1;
        const tipNode = byIndex.get(tipIdx);
        if (!tipNode) return null;
        return {
          branch: b,
          node: tipNode,
          lane: branchLaneMap.get(b.name) || 0,
          label: `${b.branch_code || ""} ${b.name}`.trim(),
          color: TIMELINE_LANE_COLORS[(branchLaneMap.get(b.name) || 0) % TIMELINE_LANE_COLORS.length],
        };
      })
      .filter(Boolean);

    return { nodes, edges, tipFlags, laneCount: maxLane + 1, stepX, laneHeight, leftPad, topPad, width, height, zoom };
  }

  function positionTimelinePopover(anchorRect, popoverEl) {
    if (!anchorRect || !popoverEl) return;
    const pad = 8;
    const popW = popoverEl.offsetWidth || 280;
    const popH = popoverEl.offsetHeight || 110;
    const winW = window.innerWidth || 1280;
    const winH = window.innerHeight || 720;
    const left = clamp(Math.round(anchorRect.left + anchorRect.width / 2 - popW / 2), pad, Math.max(pad, winW - popW - pad));
    let top = Math.round(anchorRect.bottom + 8);
    if (top + popH > winH - pad) {
      top = Math.max(pad, Math.round(anchorRect.top - popH - 8));
    }
    popoverEl.style.left = `${left}px`;
    popoverEl.style.top = `${top}px`;
  }

  function showTimelineNodeTooltip(anchorEl, nodeData) {
    const tip = document.getElementById("timeline-node-tooltip");
    if (!tip || !nodeData || !nodeData.commit) return;
    const c = nodeData.commit;
    clear(tip);

    tip.appendChild(el("div", {
      className: "timeline-tooltip-subject",
      text: c.subject || "(no commit message)",
    }));

    const meta = el("div", { className: "timeline-tooltip-meta" });
    const sha = c.short_sha || String(c.sha || "").slice(0, 7);
    const dateStr = formatHumanDate(c.iso_date, c.file_ts) || String(c.iso_date || "");
    const branchCodes = (Array.isArray(c.branches) ? c.branches : [])
      .map((name) => {
        const b = branches.find((br) => br.name === name);
        return b ? `${b.branch_code} ${b.name}` : name;
      });
    meta.appendChild(el("span", { text: `SHA: ${sha} · ${dateStr}` }));
    if (c.author) meta.appendChild(el("span", { text: `Author: ${c.author}` }));
    if (branchCodes.length > 0) meta.appendChild(el("span", { text: `Branches: ${branchCodes.slice(0, 3).join(", ")}` }));
    const refs = Array.isArray(c.refs) ? c.refs : [];
    const waveTag = detectCommitWave(c);
    if (waveTag || refs.length > 0) {
      meta.appendChild(el("span", { text: `Refs: ${[waveTag, ...refs.slice(0, 3)].filter(Boolean).join(" · ")}` }));
    }
    if (nodeData.parents.length > 0) {
      meta.appendChild(el("span", { text: `Parents: ${nodeData.parents.map((p) => p.slice(0, 7)).join(", ")}` }));
    }
    const m = c.metrics || {};
    meta.appendChild(el("span", { text: `Snapshot: ${m.total_symbols || 0} symbols · ${m.total_tests || 0} tests` }));
    if (nodeData.ingestionState !== "ready") {
      const etaText = c.eta ? ` (${c.eta})` : "";
      meta.appendChild(el("span", { text: `Ingestion: ${nodeData.ingestionState.toUpperCase()}${etaText}` }));
    } else {
      meta.appendChild(el("span", { text: "Ingestion: ready" }));
    }
    tip.appendChild(meta);
    tip.hidden = false;

    const rect = anchorEl && anchorEl.getBoundingClientRect ? anchorEl.getBoundingClientRect() : null;
    positionTimelinePopover(rect, tip);
  }

  function hideTimelineNodeTooltip() {
    const tip = document.getElementById("timeline-node-tooltip");
    if (tip) tip.hidden = true;
  }

  function showCommitHashPopover() {
    const shaEl = document.getElementById("commit-sha");
    const pop = document.getElementById("commit-hash-popover");
    const c = getActiveCommit();
    if (!shaEl || !pop || !c) return;
    clear(pop);
    const m = c.metrics || {};
    const parents = Array.isArray(c.parents) && c.parents.length > 0
      ? c.parents.map((p) => String(p).slice(0, 7)).join(", ")
      : "none (root)";
    pop.appendChild(el("div", { text: `Parent: ${parents}` }));
    pop.appendChild(el("div", { text: `Snapshot: ${m.total_symbols || 0} symbols · ${m.total_tests || 0} tests` }));
    pop.appendChild(el("div", { text: `Symbols vs parent: +${m.added || 0} / ~${m.modified || 0} / -${m.removed || 0}` }));
    pop.hidden = false;
    positionTimelinePopover(shaEl.getBoundingClientRect(), pop);
  }

  function hideCommitHashPopover() {
    const pop = document.getElementById("commit-hash-popover");
    if (pop) pop.hidden = true;
  }

  function initCommitHashPopover() {
    const shaEl = document.getElementById("commit-sha");
    if (!shaEl) return;
    shaEl.addEventListener("mouseenter", showCommitHashPopover);
    shaEl.addEventListener("mouseleave", hideCommitHashPopover);
    shaEl.addEventListener("focus", showCommitHashPopover);
    shaEl.addEventListener("blur", hideCommitHashPopover);
  }

  function setTimelineZoom(nextZoom) {
    state.timelineZoom = clamp(Number.isFinite(Number(nextZoom)) ? Number(nextZoom) : 1, 0.5, 4);
    renderGitGraphTimeline();
    const resetBtn = document.getElementById("btn-timeline-zoom-reset");
    if (resetBtn) {
      resetBtn.textContent = Math.abs(state.timelineZoom - 1) < 0.05 ? "1:1" : `${state.timelineZoom.toFixed(1)}x`;
    }
  }

  function initTimelineViewportInteractions() {
    const viewport = document.getElementById("timeline-graph-viewport");
    if (!viewport) return;

    let dragging = false;
    let startX = 0;
    let startScroll = 0;

    viewport.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      if (e.target && e.target.closest && e.target.closest("[data-commit-index]")) return;
      dragging = true;
      startX = e.clientX;
      startScroll = viewport.scrollLeft;
      viewport.classList.add("is-panning");
    });

    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      viewport.scrollLeft = startScroll - (e.clientX - startX);
    });

    window.addEventListener("mouseup", () => {
      if (!dragging) return;
      dragging = false;
      viewport.classList.remove("is-panning");
    });

    viewport.addEventListener("wheel", (e) => {
      if (e.ctrlKey || e.metaKey || Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
        e.preventDefault();
        const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
        setTimelineZoom(state.timelineZoom * factor);
      }
    }, { passive: false });
  }

  function scrollActiveCommitIntoView(activeNode) {
    const viewport = document.getElementById("timeline-graph-viewport");
    if (!viewport || !activeNode) return;
    const viewLeft = viewport.scrollLeft;
    const viewWidth = viewport.clientWidth || 600;
    const margin = 72;
    if (activeNode.x < viewLeft + margin || activeNode.x > viewLeft + viewWidth - margin) {
      viewport.scrollLeft = Math.max(0, Math.round(activeNode.x - viewWidth / 2));
    }
  }

  function jumpToCommitByIndex(commitIdx) {
    if (typeof commitIdx !== "number" || commitIdx < 0 || commitIdx >= commits.length) return;
    stopPlayIfRunning();
    state.timelineWaitMessage = "";
    const activeIndices = getActiveBranchIndices();
    const pos = activeIndices.indexOf(commitIdx);
    if (pos >= 0) {
      state.branchPos = pos;
      state.commitIndex = commitIdx;
    } else {
      const targetBranch = branches.find((b) => b.commit_indices.includes(commitIdx));
      if (targetBranch) {
        state.activeBranch = targetBranch.name;
        const bSel = document.getElementById("branch-select");
        if (bSel) bSel.value = targetBranch.name;
        renderBranchBadge();
        const nextPos = targetBranch.commit_indices.indexOf(commitIdx);
        state.branchPos = nextPos >= 0 ? nextPos : 0;
        state.commitIndex = commitIdx;
        populateDiffPickers();
      } else {
        state.commitIndex = commitIdx;
      }
    }
    if (state.mode === "diff") {
      state.targetIndex = state.commitIndex;
      const targetSel = document.getElementById("diff-target-select");
      if (targetSel) targetSel.value = String(state.targetIndex);
    }
    state.diffCache = null;
    renderAll();
  }

  function renderGitGraphTimeline() {
    const svg = document.getElementById("timeline-graph-svg");
    if (!svg) return;
    clear(svg);
    hideTimelineNodeTooltip();

    const layout = computeGitGraphLayout(commits, branches, state.timelineZoom);
    svg.setAttribute("viewBox", `0 0 ${layout.width} ${layout.height}`);
    svg.setAttribute("width", String(layout.width));
    svg.setAttribute("height", String(layout.height));

    if (!layout.nodes.length) {
      svg.appendChild(svgEl("text", {
        x: "20",
        y: String(Math.round(layout.height / 2)),
        class: "timeline-commit-label",
      }, "No commits available."));
      return;
    }

    // Subtle horizontal lane guides.
    for (let lane = 0; lane < layout.laneCount; lane++) {
      const ly = layout.topPad + lane * layout.laneHeight;
      svg.appendChild(svgEl("line", {
        x1: "0",
        y1: String(ly),
        x2: String(layout.width),
        y2: String(ly),
        class: "timeline-lane-guide",
      }));
    }

    // Parent-to-child and merge Bezier edges.
    for (const edge of layout.edges) {
      const midX = (edge.from.x + edge.to.x) / 2;
      const d = edge.from.y === edge.to.y
        ? `M ${edge.from.x} ${edge.from.y} L ${edge.to.x} ${edge.to.y}`
        : `M ${edge.from.x} ${edge.from.y} C ${midX} ${edge.from.y}, ${midX} ${edge.to.y}, ${edge.to.x} ${edge.to.y}`;
      svg.appendChild(svgEl("path", {
        d,
        stroke: edge.color,
        class: `timeline-edge${edge.isMerge ? " timeline-edge-merge" : ""}`,
      }));
    }

    const activeIndices = getActiveBranchIndices();
    const activeIndexPosMap = new Map(activeIndices.map((idx, pos) => [idx, pos + 1]));
    const minLabelGap = 76;
    let lastLabelRight = -Infinity;
    let activeNode = null;

    for (let i = 0; i < layout.nodes.length; i++) {
      const node = layout.nodes[i];
      const c = node.commit;
      const isCurrent = node.commitIndex === state.commitIndex;
      const isBaseA = state.mode === "diff" && node.commitIndex === state.baseIndex;
      const isTargetB = state.mode === "diff" && node.commitIndex === state.targetIndex;
      if (isCurrent) activeNode = node;

      const sha = c.short_sha || String(c.sha || "").slice(0, 7);
      const dateStr = formatHumanDate(c.iso_date, c.file_ts) || String(c.iso_date || "");
      const waveTag = detectCommitWave(c);
      const branchLabel = (Array.isArray(c.branches) ? c.branches : [])
        .map((name) => {
          const b = branches.find((br) => br.name === name);
          return b ? `${b.branch_code} ${b.name}` : name;
        })
        .join(", ");
      const errText = (node.ingestionState === "failed" && c && c.ingestion_error)
        ? `error: ${String(c.ingestion_error)}`
        : "";
      const ariaParts = [
        `Commit ${sha}`,
        dateStr,
        branchLabel,
        waveTag,
        c.subject || "",
        node.ingestionState !== "ready" ? `ingestion ${node.ingestionState}` : "",
        errText,
      ].filter(Boolean);

      const g = svgEl("g", {
        class: `timeline-node timeline-node-${node.ingestionState}${isCurrent ? " is-active" : ""}`,
        role: "button",
        tabindex: "0",
        "data-commit-index": String(node.commitIndex),
        "data-ingestion-state": node.ingestionState,
        "aria-label": ariaParts.join(" · "),
      });
      g.appendChild(svgEl("title", {}, ariaParts.join(" · ")));

      // Invisible generous hit target for easy clicking.
      g.appendChild(svgEl("circle", {
        cx: String(node.x),
        cy: String(node.y),
        r: "14",
        class: "timeline-node-hit",
      }));

      if (isCurrent) {
        g.appendChild(svgEl("circle", {
          cx: String(node.x),
          cy: String(node.y),
          r: "11.5",
          class: "timeline-node-active-ring",
        }));
      }

      const radius = isCurrent ? 7.5 : 6;
      g.appendChild(svgEl("circle", {
        cx: String(node.x),
        cy: String(node.y),
        r: String(radius),
        fill: node.color,
        stroke: isCurrent ? "#0f172a" : node.color,
        class: "timeline-node-core",
      }));

      if (node.ingestionState === "failed") {
        g.appendChild(svgEl("text", {
          x: String(node.x),
          y: String(node.y),
          class: "timeline-node-failed-glyph",
        }, "×"));
      }

      // Unambiguous NOW / A / B pin markers above node.
      if (isCurrent && !isBaseA && !isTargetB) {
        g.appendChild(svgEl("rect", {
          x: String(node.x - 15),
          y: String(node.y - 24),
          width: "30",
          height: "12",
          rx: "6",
          class: "timeline-marker-now-bg",
        }));
        g.appendChild(svgEl("text", {
          x: String(node.x),
          y: String(node.y - 18),
          class: "timeline-marker-now-text",
        }, "NOW"));
      }
      if (isBaseA) {
        const ax = isTargetB ? node.x - 10 : node.x;
        g.appendChild(svgEl("rect", {
          x: String(ax - 8),
          y: String(node.y - 24),
          width: "16",
          height: "12",
          rx: "4",
          class: "timeline-marker-a-bg",
        }));
        g.appendChild(svgEl("text", {
          x: String(ax),
          y: String(node.y - 18),
          class: "timeline-marker-ab-text",
        }, "A"));
      }
      if (isTargetB) {
        const bx = isBaseA ? node.x + 10 : node.x;
        g.appendChild(svgEl("rect", {
          x: String(bx - 8),
          y: String(node.y - 24),
          width: "16",
          height: "12",
          rx: "4",
          class: "timeline-marker-b-bg",
        }));
        g.appendChild(svgEl("text", {
          x: String(bx),
          y: String(node.y - 18),
          class: "timeline-marker-ab-text",
        }, "B"));
      }

      // Non-overlapping commit labels below the graph lanes.
      const isEdgeNode = i === 0 || i === layout.nodes.length - 1;
      const forceShow = isCurrent || isBaseA || isTargetB || isEdgeNode;
      const canFit = node.x - lastLabelRight >= minLabelGap;
      if (forceShow || canFit) {
        const labelY = layout.topPad + (layout.laneCount - 1) * layout.laneHeight + 19;
        const posNum = activeIndexPosMap.get(node.commitIndex);
        const posSuffix = posNum ? ` #${posNum}` : "";
        const shortDate = dateStr.slice(5, 10);
        g.appendChild(svgEl("text", {
          x: String(node.x),
          y: String(labelY),
          "text-anchor": "middle",
          class: "timeline-commit-label timeline-commit-label-sha",
        }, `${sha}${posSuffix}`));
        if (shortDate || waveTag) {
          g.appendChild(svgEl("text", {
            x: String(node.x),
            y: String(labelY + 11),
            "text-anchor": "middle",
            class: "timeline-commit-label timeline-commit-label-meta",
          }, [shortDate, waveTag].filter(Boolean).join(" ")));
        }
        lastLabelRight = node.x;
      }

      g.addEventListener("click", (e) => {
        e.stopPropagation();
        if (node.ingestionState === "queued" || node.ingestionState === "failed") {
          const shortSha = (c && (c.short_sha || String(c.sha || "").slice(0, 7))) || "commit";
          const waitMsg = `Prioritized ${shortSha} for backfill...`;
          state.timelineWaitMessage = waitMsg;
          workspaceState.backfillWaitMessage = waitMsg;
          renderBackfillStatusStrip(null, payload);
          const statusPill = document.getElementById("timeline-playback-status");
          if (statusPill) {
            statusPill.textContent = waitMsg;
            statusPill.hidden = false;
          }
          if (workspaceState.serverMode && workspaceState.activeSlug && c && c.sha) {
            void prioritizeWorkspaceCommit(workspaceState.activeSlug, String(c.sha));
          }
          return;
        }
        if (
          workspaceState.serverMode
          && workspaceState.activeSlug
          && node.ingestionState === "partial"
          && c && c.sha
        ) {
          void prioritizeWorkspaceCommit(workspaceState.activeSlug, String(c.sha));
        }
        jumpToCommitByIndex(node.commitIndex);
      });
      g.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          jumpToCommitByIndex(node.commitIndex);
        }
      });
      g.addEventListener("pointerenter", () => showTimelineNodeTooltip(g, node));
      g.addEventListener("pointerleave", hideTimelineNodeTooltip);
      g.addEventListener("focus", () => showTimelineNodeTooltip(g, node));
      g.addEventListener("blur", hideTimelineNodeTooltip);

      svg.appendChild(g);
    }

    // Numbered branch tip flags (#b1 main, #b2 ...).
    for (const flag of layout.tipFlags) {
      const fx = flag.node.x + 14;
      const fy = flag.node.y - 8;
      const textWidth = Math.max(44, Math.min(130, flag.label.length * 6.2 + 12));
      svg.appendChild(svgEl("rect", {
        x: String(fx),
        y: String(fy),
        width: String(Math.round(textWidth)),
        height: "16",
        rx: "4",
        fill: "#ffffff",
        stroke: flag.color,
        class: "timeline-branch-flag-bg",
      }));
      svg.appendChild(svgEl("text", {
        x: String(fx + 6),
        y: String(flag.node.y),
        fill: flag.color,
        class: "timeline-branch-flag-text",
      }, trunc(flag.label, 19)));
    }

    if (activeNode) {
      scrollActiveCommitIntoView(activeNode);
    }
    renderTimelineStateLegend();
  }

  function renderTimelineStateLegend() {
    const legend = document.getElementById("timeline-state-legend");
    if (!legend) return;
    const hasNonReady = Array.isArray(commits) && commits.some((c) => getCommitIngestionState(c) !== "ready");
    legend.hidden = !hasNonReady;
  }

  function jumpToBranchEndpoint(which) {
    const indices = getActiveBranchIndices();
    if (!indices.length) return;
    stopPlayIfRunning();
    state.timelineWaitMessage = "";
    const targetPos = which === "first" ? 0 : indices.length - 1;
    if (targetPos === state.branchPos) return;
    stepCommit(targetPos - state.branchPos);
  }

  function stepCommit(delta) {
    const indices = getActiveBranchIndices();
    if (!indices.length) return;
    const nextPos = clamp(state.branchPos + delta, 0, indices.length - 1);
    if (nextPos === state.branchPos) return;
    state.timelineWaitMessage = "";
    state.branchPos = nextPos;
    state.commitIndex = indices[nextPos];
    if (state.mode === "diff") {
      state.targetIndex = state.commitIndex;
      const targetSel = document.getElementById("diff-target-select");
      if (targetSel) targetSel.value = String(state.targetIndex);
    }
    state.diffCache = null;
    renderAll();
  }

  function evaluateNextPlaybackStep(curIndices, currentPos, commitList) {
    if (!Array.isArray(curIndices) || curIndices.length === 0) return { action: "stop" };
    let candidatePos = currentPos + 1;
    while (candidatePos < curIndices.length) {
      const candidateCommit = commitList[curIndices[candidatePos]];
      const st = getCommitIngestionState(candidateCommit);
      if (st === "ready") {
        return { action: "advance", targetPos: candidatePos, commit: candidateCommit };
      }
      if (st === "queued" || st === "partial") {
        const sha = (candidateCommit && (candidateCommit.short_sha || String(candidateCommit.sha || "").slice(0, 7))) || "unknown";
        const eta = (candidateCommit && candidateCommit.eta) ? String(candidateCommit.eta) : "ETA unknown";
        return {
          action: "wait",
          message: `Waiting for commit ${sha} ingestion (${eta})`,
          commit: candidateCommit,
        };
      }
      // Failed commits are skipped so playback never stalls silently or displays broken state.
      candidatePos += 1;
    }
    return { action: "stop" };
  }

  function togglePlay() {
    const btn = document.getElementById("btn-play-toggle");
    if (state.playing) {
      state.playing = false;
      clearInterval(state.playTimer);
      state.playTimer = null;
      btn.textContent = "▶";
      btn.setAttribute("aria-pressed", "false");
      btn.setAttribute("aria-label", "Play commit evolution");
      return;
    }
    const indices = getActiveBranchIndices();
    if (indices.length < 2) return;
    state.timelineWaitMessage = "";
    state.playing = true;
    btn.textContent = "❚❚";
    btn.setAttribute("aria-pressed", "true");
    btn.setAttribute("aria-label", "Pause commit evolution");
    if (state.branchPos >= indices.length - 1) state.branchPos = -1;
    const speed = Number(state.playSpeed) > 0 ? Number(state.playSpeed) : 1;
    const intervalMs = Math.max(200, Math.round(1200 / speed));
    state.playTimer = setInterval(() => {
      const curIndices = getActiveBranchIndices();
      const decision = evaluateNextPlaybackStep(curIndices, state.branchPos, commits);
      if (decision.action === "stop") {
        togglePlay();
        renderTimeBar();
        return;
      }
      if (decision.action === "wait") {
        togglePlay();
        state.timelineWaitMessage = decision.message;
        renderTimeBar();
        announce(decision.message);
        return;
      }
      stepCommit(decision.targetPos - state.branchPos);
    }, intervalMs);
  }

  function setMode(mode) {
    state.mode = mode;
    if (typeof syncAtlasHashState === "function") syncAtlasHashState();
    const diffToggleBtn = document.getElementById("btn-diff-toggle");
    if (diffToggleBtn) diffToggleBtn.setAttribute("aria-pressed", String(mode === "diff"));
    const diffPickers = document.getElementById("diff-pickers");
    if (diffPickers) diffPickers.hidden = mode !== "diff";
    if (mode === "diff") {
      const indices = getActiveBranchIndices();
      if (branches.length > 1 && state.activeBranch !== defaultBranchName) {
        // Smart default: compare default branch tip against active feature branch tip.
        state.baseIndex = getBranchTipIndex(defaultBranchObj);
        state.targetIndex = getBranchTipIndex(getActiveBranch());
      } else {
        const prevPos = state.branchPos > 0 ? state.branchPos - 1 : 0;
        state.baseIndex = indices.length ? indices[prevPos] : state.commitIndex;
        state.targetIndex = state.commitIndex;
      }
      populateDiffPickers();
      if (state.lens === "architecture") {
        state.lens = "diff";
        document.getElementById("lens-select").value = "diff";
      }
    }
    state.diffCache = null;
    renderAll();
  }

  function activateTab(tab) {
    const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
    tabs.forEach((t) => {
      const selected = t === tab;
      t.setAttribute("aria-selected", String(selected));
      t.setAttribute("tabindex", selected ? "0" : "-1");
      const panel = document.getElementById(t.dataset.panel);
      if (panel) panel.hidden = !selected;
    });
    state.activeTab = tab.dataset.panel;
    renderActivePanel();
    renderInspector();
    syncWave26Chrome();
    syncAtlasHashState();
    pushNavHistory(false);
  }

  function setSemanticZoom(z) {
    state.zoomLevel = clamp(z, 0, 3);
    clearBlastRadiusIfOutOfScope();
    document.querySelectorAll(".zoom-btn").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(Number(btn.dataset.zoom) === state.zoomLevel));
    });
    const stubChk = document.getElementById("chk-show-stubs");
    state.showStubs = state.zoomLevel === 0;
    stubChk.checked = state.showStubs;
    renderBlueprintGraph();
    renderInspector();
    syncWave26Chrome();
    syncAtlasHashState();
    pushNavHistory(false);
  }

  function toggleInspector(_force) {
    // Wave 26: Inspector is permanently visible; never collapse it.
    state.inspectorOpen = true;
    const panel = document.getElementById("inspector");
    if (panel) panel.classList.remove("is-collapsed");
    const toggleBtn = document.getElementById("btn-toggle-inspector");
    if (toggleBtn) toggleBtn.setAttribute("aria-expanded", "true");
  }

  // ── ADR / SPEC Canonicalization & Sanitized Reader Helpers ──────────────────
  function normalizeDocId(refOrPath) {
    const raw = String(refOrPath || "").trim();
    if (!raw) return "";
    const match = raw.match(/(ADR|SPEC)-\d+/i);
    if (match) return match[0].toUpperCase();
    return raw;
  }

  function isSafeMarkdownHref(rawHref) {
    const trimmed = String(rawHref || "").trim();
    if (!trimmed) return false;
    if (/^https?:\/\//i.test(trimmed)) return true;
    return !/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(trimmed);
  }

  const EDITOR_URI_STORAGE_KEY = "atl_editor_uri_template";
  const SAVED_VIEWS_STORAGE_KEY = "atl_saved_views_v1";
  const SAFE_EDITOR_URI_TEMPLATES = [
    "vscode://file/{path}:{line}",
    "vscode-insiders://file/{path}:{line}",
    "cursor://file/{path}:{line}",
    "windsurf://file/{path}:{line}",
    "zed://file/{path}:{line}",
    "pycharm://open?file={path}&line={line}",
    "idea://open?file={path}&line={line}",
    "subl://open?url=file://{path}&line={line}",
  ];

  function validateEditorUriTemplate(rawTemplate) {
    const chosen = String(rawTemplate || "").trim();
    if (!chosen) return { valid: false, reason: "Template cannot be empty." };
    if (/[\x00-\x1f\x7f\s"'<>`\\]/.test(chosen)) {
      return { valid: false, reason: "Template contains disallowed characters or whitespace." };
    }
    if (!/^(vscode|vscode-insiders|cursor|windsurf|zed|pycharm|idea):\/\//i.test(chosen)) {
      return {
        valid: false,
        reason: "Scheme not allowlisted. Use vscode://, vscode-insiders://, cursor://, windsurf://, zed://, pycharm://, or idea://.",
      };
    }
    if (!chosen.includes("{path}")) {
      return { valid: false, reason: "Template must include the {path} placeholder." };
    }
    return { valid: true, template: chosen };
  }

  function getConfiguredEditorUriTemplate() {
    try {
      const stored = window.localStorage.getItem(EDITOR_URI_STORAGE_KEY);
      if (stored) {
        const check = validateEditorUriTemplate(stored);
        if (check.valid) return check.template;
      }
    } catch (_err) {
      // Ignore sandboxed storage access errors.
    }
    return SAFE_EDITOR_URI_TEMPLATES[0];
  }

  function isSafeRepoRelativePath(rawPath) {
    const p = String(rawPath || "").trim();
    if (!p || p.startsWith("/") || p.includes("\0")) return false;
    if (/[\x00-\x1f\x7f]/.test(p)) return false;
    const parts = p.split("/");
    return !parts.some((seg) => seg === "..");
  }

  function buildSafeEditorHref(rootDir, repoPath, lineno, template) {
    const root = String(rootDir || "").trim().replace(/\/+$/, "");
    if (!root || /[\x00-\x1f\x7f]/.test(root)) return "";
    if (!isSafeRepoRelativePath(repoPath)) return "";
    const parsedLine = Number(lineno);
    if (!Number.isInteger(parsedLine) || parsedLine < 1) return "";
    const chosen = template ? String(template).trim() : SAFE_EDITOR_URI_TEMPLATES[0];
    if (/[\x00-\x1f\x7f\s"'<>`\\]/.test(chosen)) return "";
    if (!/^(vscode|vscode-insiders|cursor|windsurf|zed|pycharm|idea):\/\//i.test(chosen)) return "";
    if (!chosen.includes("{path}")) return "";
    const fullPath = `${root}/${String(repoPath).trim()}`;
    return chosen.replace("{path}", fullPath).replace("{line}", String(parsedLine));
  }

  function copyTextToClipboard(text, buttonEl) {
    const value = String(text || "");
    const markCopied = () => {
      if (!buttonEl) return;
      const orig = buttonEl.dataset.origLabel || buttonEl.textContent || "Copy path";
      buttonEl.dataset.origLabel = orig;
      buttonEl.textContent = "Copied";
      announce("Copied path to clipboard");
      window.setTimeout(() => {
        buttonEl.textContent = orig;
      }, 1500);
    };
    const fallbackCopy = () => {
      try {
        const ta = document.createElement("textarea");
        ta.value = value;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.left = "-9999px";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
        markCopied();
      } catch (_err) {
        announce("Unable to copy path automatically");
      }
    };
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      navigator.clipboard.writeText(value).then(markCopied, fallbackCopy);
    } else {
      fallbackCopy();
    }
  }

  function inferLanguageFromPath(repoPath) {
    const p = String(repoPath || "").toLowerCase();
    if (p.endsWith(".py")) return "Python";
    if (p.endsWith(".ts") || p.endsWith(".tsx")) return "TypeScript";
    if (p.endsWith(".js") || p.endsWith(".jsx") || p.endsWith(".mjs") || p.endsWith(".cjs")) return "JavaScript";
    if (p.endsWith(".go")) return "Go";
    if (p.endsWith(".rs")) return "Rust";
    return "Source";
  }

  function initInspectorResizer() {
    const resizer = document.getElementById("inspector-resizer");
    const inspector = document.getElementById("inspector");
    if (!resizer || !inspector) return;

    const minW = 280;
    const maxW = () => Math.max(minW, Math.round(window.innerWidth * 0.56));
    const applyWidth = (w, persist) => {
      const clamped = clamp(Math.round(w), minW, maxW());
      inspector.style.width = `${clamped}px`;
      if (persist) {
        try { window.localStorage.setItem("atl.inspectorWidth", String(clamped)); } catch (_err) { /* ignore sandboxed storage */ }
      }
    };
    const notifyResize = () => {
      if (state.activeTab === "panel-graph" && cyInstance && !cyInstance.destroyed()) {
        isProgrammaticViewport = true;
        cyInstance.resize();
        cyInstance.fit(undefined, 32);
        isProgrammaticViewport = false;
        const pctEl = document.getElementById("graph-zoom-pct");
        if (pctEl) pctEl.textContent = `${Math.round(cyInstance.zoom() * 100)}%`;
      } else if (state.activeTab === "panel-treemap") {
        renderTreemap();
      }
    };

    try {
      const stored = window.localStorage.getItem("atl.inspectorWidth");
      if (stored !== null && /^\d+$/.test(stored.trim())) {
        applyWidth(Number(stored.trim()), false);
      }
    } catch (_err) { /* ignore sandboxed storage */ }

    let dragging = false;
    let startX = 0;
    let startW = 390;

    resizer.addEventListener("pointerdown", (ev) => {
      dragging = true;
      startX = ev.clientX;
      startW = inspector.getBoundingClientRect().width || 390;
      resizer.classList.add("is-dragging");
      if (typeof resizer.setPointerCapture === "function") {
        try { resizer.setPointerCapture(ev.pointerId); } catch (_err) { /* ignore */ }
      }
      ev.preventDefault();
    });

    resizer.addEventListener("pointermove", (ev) => {
      if (!dragging) return;
      const delta = startX - ev.clientX;
      applyWidth(startW + delta, false);
    });

    const endDrag = (ev) => {
      if (!dragging) return;
      dragging = false;
      resizer.classList.remove("is-dragging");
      if (ev && typeof resizer.releasePointerCapture === "function") {
        try { resizer.releasePointerCapture(ev.pointerId); } catch (_err) { /* ignore */ }
      }
      const finalW = inspector.getBoundingClientRect().width || 390;
      applyWidth(finalW, true);
      notifyResize();
    };
    resizer.addEventListener("pointerup", endDrag);
    resizer.addEventListener("pointercancel", endDrag);

    resizer.addEventListener("keydown", (ev) => {
      const currentW = inspector.getBoundingClientRect().width || 390;
      if (ev.key === "ArrowLeft") {
        ev.preventDefault();
        applyWidth(currentW + 24, true);
        notifyResize();
      } else if (ev.key === "ArrowRight") {
        ev.preventDefault();
        applyWidth(currentW - 24, true);
        notifyResize();
      }
    });
  }

  function initGlossaryDialog() {
    const btn = document.getElementById("btn-open-glossary");
    const dialog = document.getElementById("glossary-dialog");
    if (!btn || !dialog) return;
    btn.addEventListener("click", () => {
      if (!dialog.open) dialog.showModal();
    });
    installDialogLightDismissFallback(dialog);
  }

  // ── Wave 19b: Navigation History Stack (P2-02 / ATLAS-D02) ─────────────────
  const NAV_HISTORY_MAX = 100;
  let navHistory = [];
  let navCursor = -1;
  let isRestoringHistory = false;
  let isRestoringHash = false;
  let isSyncingHash = false;

  function makeNavEntry(commit) {
    const c = commit || getActiveCommit();
    const sha = c ? String(c.short_sha || (c.sha ? String(c.sha).slice(0, 7) : "")) : "";
    return {
      tab: state.activeTab,
      lens: state.lens,
      z: state.zoomLevel,
      branch: state.activeBranch,
      sha,
      ctx: (state.scope && state.scope.context) || "",
      mod: (state.scope && state.scope.module) || "",
      cls: (state.scope && state.scope.cls) || "",
      sel: (state.selected && state.selected.id) || "",
      size: state.graphSizeMetric || "uniform",
      attn: state.attentionFilter || "all",
      gen: Boolean(state.includeGenerated),
      stubs: Boolean(state.showStubs),
    };
  }

  function navEntryKey(entry) {
    return JSON.stringify(entry);
  }

  function updateNavHistoryButtons() {
    const backBtn = document.getElementById("btn-nav-back");
    const fwdBtn = document.getElementById("btn-nav-fwd");
    if (backBtn) backBtn.disabled = navCursor <= 0;
    if (fwdBtn) fwdBtn.disabled = navCursor < 0 || navCursor >= navHistory.length - 1;
  }

  function pushNavHistory(forceReplace) {
    if (isRestoringHistory || isRestoringHash) return;
    const entry = makeNavEntry();
    const key = navEntryKey(entry);
    if (navCursor >= 0 && navHistory[navCursor] && navEntryKey(navHistory[navCursor]) === key) {
      return;
    }
    if (forceReplace && navHistory.length === 0) {
      navHistory = [entry];
      navCursor = 0;
      updateNavHistoryButtons();
      return;
    }
    if (navCursor < navHistory.length - 1) {
      navHistory = navHistory.slice(0, navCursor + 1);
    }
    navHistory.push(entry);
    if (navHistory.length > NAV_HISTORY_MAX) {
      navHistory.shift();
    }
    navCursor = navHistory.length - 1;
    updateNavHistoryButtons();
  }

  function stepNavHistory(delta) {
    const nextIdx = navCursor + delta;
    if (nextIdx < 0 || nextIdx >= navHistory.length) return;
    navCursor = nextIdx;
    const entry = navHistory[navCursor];
    updateNavHistoryButtons();
    if (!entry) return;
    isRestoringHistory = true;
    try {
      applyParsedStateFields(entry, false);
    } finally {
      isRestoringHistory = false;
    }
    syncAtlasHashState();
  }

  // ── Wave 19b / Wave 33: Complete URL Hash State Serialization & Saved Views ─
  function serializeAtlasHashState(stateObj, commit) {
    const s = stateObj && typeof stateObj === "object" ? stateObj : {};
    const scope = s.scope && typeof s.scope === "object" ? s.scope : {};
    const sha = commit && (commit.short_sha || (commit.sha ? String(commit.sha).slice(0, 7) : ""));
    const modeVal = s.mode === "diff" ? "diff" : "snapshot";
    const baseRaw = s.diffBase !== undefined && s.diffBase !== null && s.diffBase !== ""
      ? String(s.diffBase)
      : (modeVal === "diff" && Number.isFinite(Number(s.baseIndex)) ? String(Math.trunc(Number(s.baseIndex))) : "");
    const targetRaw = s.diffTarget !== undefined && s.diffTarget !== null && s.diffTarget !== ""
      ? String(s.diffTarget)
      : (modeVal === "diff" && Number.isFinite(Number(s.targetIndex)) ? String(Math.trunc(Number(s.targetIndex))) : "");
    const lfiltRaw = String(s.legendCategoryFilter || s.legendFilter || "");
    const params = [
      ["v", "1"],
      ["tab", s.activeTab || "panel-graph"],
      ["lens", s.lens || "architecture"],
      ["z", String(Number.isFinite(Number(s.zoomLevel)) ? Number(s.zoomLevel) : 0)],
      ["ctx", scope.context || ""],
      ["mod", scope.module || ""],
      ["cls", scope.cls || ""],
      ["branch", s.activeBranch || ""],
      ["sha", sha ? String(sha) : ""],
      ["sel", (s.selected && s.selected.id) || ""],
      ["size", s.graphSizeMetric || "uniform"],
      ["attn", s.attentionFilter || "all"],
      ["gen", s.includeGenerated ? "1" : "0"],
      ["stubs", s.showStubs === false ? "0" : "1"],
      ["inv", s.investigateMode || "query"],
      ["mode", modeVal],
      ["base", baseRaw],
      ["target", targetRaw],
      ["ext", s.showExternalBoundary ? "1" : "0"],
      ["dep", s.z1DepFilter || "all"],
      ["lfilt", lfiltRaw],
    ];
    return "#" + params.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join("&");
  }

  function parseAtlasHashState(hashStr) {
    const raw = String(hashStr || "").trim().replace(/^#/, "");
    if (!raw) return null;
    const out = {};
    const validDep = new Set(["all", "internal", "cross", "cycles"]);
    for (const pair of raw.split("&")) {
      if (!pair) continue;
      const eq = pair.indexOf("=");
      if (eq <= 0) continue;
      let k = "";
      let v = "";
      try {
        k = decodeURIComponent(pair.slice(0, eq));
        v = decodeURIComponent(pair.slice(eq + 1));
      } catch (_err) {
        continue;
      }
      if (k === "z") {
        const num = Number(v);
        out.z = Number.isFinite(num) ? Math.max(0, Math.min(3, Math.trunc(num))) : 0;
      } else if (k === "gen") {
        out.gen = v === "1" || v === "true";
      } else if (k === "stubs") {
        out.stubs = !(v === "0" || v === "false");
      } else if (k === "ext") {
        out.ext = v === "1" || v === "true";
      } else if (k === "mode") {
        out.mode = v === "diff" ? "diff" : "snapshot";
      } else if (k === "dep") {
        out.dep = validDep.has(v) ? v : "all";
      } else if (
        k === "v" || k === "tab" || k === "lens" || k === "ctx" ||
        k === "mod" || k === "cls" || k === "branch" || k === "sha" ||
        k === "sel" || k === "size" || k === "attn" || k === "inv" ||
        k === "base" || k === "target" || k === "lfilt"
      ) {
        out[k] = v;
      }
    }
    return out;
  }

  function syncAtlasHashState() {
    if (isRestoringHash) return;
    if (typeof window === "undefined" || !window.history || typeof window.history.replaceState !== "function") return;
    const hash = serializeAtlasHashState(state, getActiveCommit());
    if (window.location.hash === hash) return;
    isSyncingHash = true;
    try {
      window.history.replaceState(null, "", hash);
    } catch (_err) {
      // Ignore restricted history state environments.
    } finally {
      isSyncingHash = false;
    }
  }

  function showUrlRestoreNotice(missingItems) {
    const notice = document.getElementById("url-restore-notice");
    const textEl = document.getElementById("url-restore-notice-text");
    if (!notice || !textEl) return;
    if (!missingItems || !missingItems.length) {
      notice.hidden = true;
      textEl.textContent = "";
      return;
    }
    textEl.textContent = `Some shared view items could not be restored: ${missingItems.join(", ")}. Showing closest valid view.`;
    notice.hidden = false;
  }

  function findEntityByIdInCommit(commit, entityId) {
    if (!commit || !entityId) return null;
    for (const c of commit.contexts || []) {
      if (c.id === entityId || c.name === entityId) {
        return { kind: "context", id: c.id, name: c.name || c.id, context: c.id, data: c };
      }
    }
    for (const m of commit.modules || []) {
      if (m.id === entityId || m.module_name === entityId || m.path === entityId) {
        return { kind: "module", id: m.id, name: m.short_name || m.module_name || m.id, module: m.id, context: m.context, data: m };
      }
      for (const cls of m.classes || []) {
        if (cls.id === entityId || cls.qualified_name === entityId) {
          return { kind: "class", id: cls.id, name: cls.name || cls.id, module: m.id, context: m.context, data: cls };
        }
        for (const meth of cls.methods || []) {
          if (meth.id === entityId || meth.qualified_name === entityId) {
            return { kind: "method", id: meth.id, name: meth.name || meth.id, module: m.id, context: m.context, data: meth };
          }
        }
      }
      for (const fn of m.functions || []) {
        if (fn.id === entityId || fn.qualified_name === entityId) {
          return { kind: "function", id: fn.id, name: fn.name || fn.id, module: m.id, context: m.context, data: fn };
        }
      }
    }
    return null;
  }

  function applyParsedStateFields(parsed, reportMissing) {
    const missing = [];
    if (!parsed) return missing;

    const validTabs = new Set(["panel-graph", "panel-treemap", "panel-dsm", "panel-tree", "panel-analytics", "panel-investigate"]);
    if (parsed.tab && validTabs.has(parsed.tab)) {
      state.activeTab = parsed.tab;
      document.querySelectorAll('[role="tab"]').forEach((t) => {
        const isSel = t.dataset.panel === parsed.tab;
        t.setAttribute("aria-selected", String(isSel));
        t.setAttribute("tabindex", isSel ? "0" : "-1");
        const panel = document.getElementById(t.dataset.panel);
        if (panel) panel.hidden = !isSel;
      });
    }

    const validLenses = new Set(["architecture", "diff", "hotspots", "quality", "adr", "effects", "config"]);
    const extendedLenses = new Set(["persistence", "errors", "concurrency", "ownership", "runtime"]);
    if (parsed.lens && (validLenses.has(parsed.lens) || extendedLenses.has(parsed.lens))) {
      state.lens = parsed.lens;
      const lensSel = document.getElementById("lens-select");
      if (lensSel) lensSel.value = parsed.lens;
    }

    if (parsed.inv) {
      setInvestigateMode(parsed.inv);
    }

    if (typeof parsed.z === "number" && Number.isFinite(parsed.z)) {
      state.zoomLevel = clamp(parsed.z, 0, 3);
      document.querySelectorAll(".zoom-btn").forEach((b) => {
        b.setAttribute("aria-pressed", String(Number(b.dataset.zoom) === state.zoomLevel));
      });
    }

    if (parsed.size) {
      state.graphSizeMetric = parsed.size;
      const sizeSel = document.getElementById("graph-size-metric");
      if (sizeSel) sizeSel.value = parsed.size;
    }

    if (parsed.attn) {
      state.attentionFilter = parsed.attn;
      const attSel = document.getElementById("attention-filter-select");
      if (attSel) attSel.value = parsed.attn;
    }

    if (typeof parsed.gen === "boolean") {
      state.includeGenerated = parsed.gen;
      const genChk = document.getElementById("chk-include-generated");
      if (genChk) genChk.checked = parsed.gen;
    }

    if (typeof parsed.stubs === "boolean") {
      state.showStubs = parsed.stubs;
      const stubChk = document.getElementById("chk-show-stubs");
      if (stubChk) stubChk.checked = parsed.stubs;
    }

    if (typeof parsed.ext === "boolean") {
      state.showExternalBoundary = parsed.ext;
      const extChk = document.getElementById("chk-show-external-boundary");
      if (extChk) extChk.checked = parsed.ext;
    }

    if (parsed.dep) {
      state.z1DepFilter = parsed.dep;
      const depSel = document.getElementById("z1-dep-filter");
      if (depSel) depSel.value = parsed.dep;
    }

    if (typeof parsed.lfilt === "string") {
      state.legendCategoryFilter = parsed.lfilt;
    }

    if (parsed.mode === "diff" || parsed.mode === "snapshot") {
      state.mode = parsed.mode;
      const diffToggleBtn = document.getElementById("btn-diff-toggle");
      const diffPickers = document.getElementById("diff-pickers");
      if (diffToggleBtn) diffToggleBtn.setAttribute("aria-pressed", String(state.mode === "diff"));
      if (diffPickers) diffPickers.hidden = state.mode !== "diff";
    }

    const resolveCommitRef = (ref) => {
      if (!ref) return null;
      const asStr = String(ref).trim().toLowerCase();
      if (/^\d+$/.test(asStr)) {
        const idx = Number(asStr);
        return commits.find((c) => c.index === idx) || null;
      }
      return commits.find((c) => {
        const s = String(c.sha || "").toLowerCase();
        const ss = String(c.short_sha || "").toLowerCase();
        return ss === asStr || (s && s.startsWith(asStr));
      }) || null;
    };
    if (parsed.base) {
      const baseCommit = resolveCommitRef(parsed.base);
      if (baseCommit) {
        state.baseIndex = baseCommit.index;
      } else {
        missing.push(`base commit "${parsed.base}"`);
      }
    }
    if (parsed.target) {
      const targetCommit = resolveCommitRef(parsed.target);
      if (targetCommit) {
        state.targetIndex = targetCommit.index;
      } else {
        missing.push(`target commit "${parsed.target}"`);
      }
    }

    if (parsed.branch) {
      const targetBranch = branches.find((b) => b.name === parsed.branch);
      if (targetBranch) {
        state.activeBranch = targetBranch.name;
        const bSel = document.getElementById("branch-select");
        if (bSel) bSel.value = targetBranch.name;
        syncTimelineBounds();
      } else {
        missing.push(`branch "${parsed.branch}"`);
      }
    }

    if (parsed.sha) {
      const wanted = String(parsed.sha).toLowerCase();
      const matchCommit = commits.find((c) => {
        const s = String(c.sha || "").toLowerCase();
        const ss = String(c.short_sha || "").toLowerCase();
        return ss === wanted || (s && s.startsWith(wanted));
      });
      if (matchCommit) {
        const indices = getActiveBranchIndices();
        const pos = indices.indexOf(matchCommit.index);
        if (pos >= 0) {
          state.branchPos = pos;
          state.commitIndex = matchCommit.index;
        } else {
          state.commitIndex = matchCommit.index;
        }
      } else {
        missing.push(`commit "${parsed.sha}"`);
      }
    }

    const commit = getActiveCommit();
    const nextScope = { context: null, module: null, cls: null };
    if (parsed.ctx && commit) {
      const ctxOk = (commit.contexts || []).some((c) => c.id === parsed.ctx || c.name === parsed.ctx);
      if (ctxOk) nextScope.context = parsed.ctx;
      else missing.push(`context "${parsed.ctx}"`);
    }
    if (parsed.mod && commit) {
      const modOk = (commit.modules || []).some((m) => m.id === parsed.mod || m.module_name === parsed.mod);
      if (modOk) nextScope.module = parsed.mod;
      else missing.push(`module "${parsed.mod}"`);
    }
    if (parsed.cls && commit) {
      let clsOk = false;
      for (const m of commit.modules || []) {
        if ((m.classes || []).some((cl) => cl.id === parsed.cls || cl.name === parsed.cls)) {
          clsOk = true;
          break;
        }
      }
      if (clsOk) nextScope.cls = parsed.cls;
      else missing.push(`class "${parsed.cls}"`);
    }
    state.scope = nextScope;

    if (parsed.sel && commit) {
      const found = findEntityByIdInCommit(commit, parsed.sel);
      if (found) {
        state.selected = found;
        state.selectedIds = [found.id];
      } else {
        state.selected = null;
        state.selectedIds = [];
        missing.push(`symbol "${parsed.sel}"`);
      }
    } else if (!parsed.sel) {
      state.selected = null;
      state.selectedIds = [];
    }

    state.diffCache = null;
    if (reportMissing) showUrlRestoreNotice(missing);
    renderScopeControls();
    renderAll();
    return missing;
  }

  function restoreAtlasHashState(hashStr) {
    const parsed = parseAtlasHashState(hashStr);
    if (!parsed) return;
    isRestoringHash = true;
    try {
      applyParsedStateFields(parsed, true);
    } finally {
      isRestoringHash = false;
    }
    pushNavHistory(true);
  }

  function loadSavedViewsFromStorage() {
    try {
      const raw = window.localStorage.getItem(SAVED_VIEWS_STORAGE_KEY);
      if (!raw) return [];
      const arr = JSON.parse(raw);
      return Array.isArray(arr) ? arr.filter((v) => v && typeof v.name === "string" && typeof v.hash === "string") : [];
    } catch (_err) {
      return [];
    }
  }

  function saveViewsToStorage(views) {
    try {
      window.localStorage.setItem(SAVED_VIEWS_STORAGE_KEY, JSON.stringify(views));
    } catch (_err) {
      // Ignore quota or sandboxed storage errors.
    }
  }

  function renderSavedViewsList() {
    const listEl = document.getElementById("saved-views-list");
    if (!listEl) return;
    clear(listEl);
    const views = loadSavedViewsFromStorage();
    if (!views.length) {
      listEl.appendChild(el("div", {
        className: "saved-view-hint",
        text: "No saved views yet. Enter a name above and click Save.",
      }));
      return;
    }
    views.forEach((view, idx) => {
      const copyBtn = el("button", {
        type: "button",
        className: "btn btn-sm",
        text: "Copy",
        title: "Copy shareable link",
        onClick: () => {
          const fullUrl = `${window.location.origin}${window.location.pathname}${window.location.search}${view.hash}`;
          copyTextToClipboard(fullUrl, copyBtn);
        },
      });
      listEl.appendChild(el("div", { className: "saved-view-row" },
        el("div", { className: "saved-view-meta" },
          el("span", { className: "saved-view-name", text: view.name }),
          el("span", { className: "saved-view-hint mono", text: view.hash.slice(0, 42) })
        ),
        el("div", { className: "saved-view-actions" },
          el("button", {
            type: "button",
            className: "btn btn-sm btn-active",
            text: "Open",
            onClick: () => {
              restoreAtlasHashState(view.hash);
              syncAtlasHashState();
              const pop = document.getElementById("saved-views-popover");
              if (pop && typeof pop.hidePopover === "function") pop.hidePopover();
            },
          }),
          copyBtn,
          el("button", {
            type: "button",
            className: "btn btn-sm btn-icon",
            text: "×",
            "aria-label": `Delete saved view ${view.name}`,
            onClick: () => {
              const next = loadSavedViewsFromStorage().filter((_, i) => i !== idx);
              saveViewsToStorage(next);
              renderSavedViewsList();
            },
          })
        )
      ));
    });
  }

  function initSavedViewsMenu() {
    const trigger = document.getElementById("btn-saved-views");
    const pop = document.getElementById("saved-views-popover");
    const saveBtn = document.getElementById("btn-save-current-view");
    const nameInput = document.getElementById("saved-view-name-input");
    const copyCurrentBtn = document.getElementById("btn-copy-share-link");
    if (!trigger || !pop) return;

    trigger.addEventListener("click", () => {
      renderSavedViewsList();
      if (typeof pop.togglePopover === "function") pop.togglePopover();
      else pop.hidden = !pop.hidden;
    });
    pop.addEventListener("toggle", (ev) => {
      trigger.setAttribute("aria-expanded", String(ev.newState === "open"));
    });

    if (saveBtn && nameInput) {
      saveBtn.addEventListener("click", () => {
        const name = nameInput.value.trim();
        if (!name) return;
        const hash = serializeAtlasHashState(state, getActiveCommit());
        const views = loadSavedViewsFromStorage();
        views.unshift({ name, hash, savedAt: new Date().toISOString() });
        saveViewsToStorage(views.slice(0, 50));
        nameInput.value = "";
        renderSavedViewsList();
        announce(`Saved view ${name}`);
      });
    }

    if (copyCurrentBtn) {
      copyCurrentBtn.addEventListener("click", () => {
        syncAtlasHashState();
        const hash = serializeAtlasHashState(state, getActiveCommit());
        const fullUrl = `${window.location.origin}${window.location.pathname}${window.location.search}${hash}`;
        copyTextToClipboard(fullUrl, copyCurrentBtn);
      });
    }
  }

  // ── Wave 19b: Help Dialog & Editor URI Config (P2-06 / ATLAS-D06) ──────────
  function openHelpDialog() {
    const dialog = document.getElementById("help-dialog");
    if (!dialog) return;
    if (!dialog.open) dialog.showModal();
  }

  function initHelpDialog() {
    const btn = document.getElementById("btn-open-help");
    const dialog = document.getElementById("help-dialog");
    if (btn && dialog) {
      btn.addEventListener("click", openHelpDialog);
      installDialogLightDismissFallback(dialog);
    }

    applyPlatformShortcutLabels();

    const singleKeyChk = document.getElementById("chk-disable-single-key-shortcuts");
    if (singleKeyChk) {
      singleKeyChk.checked = isSingleKeyShortcutsDisabled();
      singleKeyChk.addEventListener("change", () => {
        setSingleKeyShortcutsDisabled(singleKeyChk.checked);
        announce(singleKeyChk.checked ? "Single-key shortcuts disabled" : "Single-key shortcuts enabled");
      });
    }

    const presetSel = document.getElementById("editor-uri-preset");
    const customInput = document.getElementById("editor-uri-custom");
    const statusEl = document.getElementById("editor-uri-status");
    if (!presetSel || !customInput || !statusEl) return;

    const updateStatus = (rawVal) => {
      const check = validateEditorUriTemplate(rawVal);
      if (check.valid) {
        statusEl.textContent = `Active template: ${check.template}`;
        statusEl.className = "editor-uri-status is-valid";
        try { window.localStorage.setItem(EDITOR_URI_STORAGE_KEY, check.template); } catch (_err) { /* ignore */ }
      } else {
        statusEl.textContent = `Invalid template: ${check.reason} Falling back to default.`;
        statusEl.className = "editor-uri-status is-invalid";
      }
      renderInspector();
    };

    const current = getConfiguredEditorUriTemplate();
    customInput.value = current;
    const presetValues = Array.from(presetSel.options).map((o) => o.value);
    presetSel.value = presetValues.includes(current) ? current : "custom";
    statusEl.textContent = `Active template: ${current}`;
    statusEl.className = "editor-uri-status is-valid";

    presetSel.addEventListener("change", () => {
      if (presetSel.value !== "custom") {
        customInput.value = presetSel.value;
        updateStatus(presetSel.value);
      } else {
        customInput.focus();
      }
    });

    customInput.addEventListener("input", () => {
      const val = customInput.value.trim();
      presetSel.value = presetValues.includes(val) ? val : "custom";
      updateStatus(val);
    });
  }

  // ── Wave 19b: Module Source Preview Renderer (P2-02 / ATLAS-D02) ───────────
  function renderSourcePreview(parent, modObj, repoPath) {
    if (!modObj || !modObj.source_preview) return;
    const preview = modObj.source_preview;
    const lines = Array.isArray(preview.lines)
      ? preview.lines
      : (typeof preview === "string" ? preview.split(/\r?\n/).slice(0, 80) : []);
    if (!lines.length) return;

    const total = Number(preview.total_lines || lines.length);
    const truncated = Boolean(preview.truncated || total > lines.length);
    const subtitle = truncated
      ? `Source Preview (first ${lines.length} of ${total} lines, truncated)`
      : `Source Preview (${lines.length} lines)`;

    const headerActions = el("div", { className: "pill-list" });
    if (repoPath) {
      const copyBtn = el("button", {
        type: "button",
        className: "btn btn-sm",
        text: "Copy path",
        onClick: () => copyTextToClipboard(`${repoPath}:1`, copyBtn),
      });
      headerActions.appendChild(copyBtn);
      const href = buildSafeEditorHref(repoRoot, repoPath, 1, getConfiguredEditorUriTemplate());
      if (href) {
        headerActions.appendChild(el("a", {
          className: "btn btn-sm insp-link",
          href,
          text: "Open in Editor",
        }));
      }
    }

    const linesWrap = el("div", { className: "source-preview-lines", role: "region", "aria-label": subtitle });
    lines.forEach((lineText, idx) => {
      linesWrap.appendChild(el("div", { className: "source-preview-line" },
        el("span", { className: "source-preview-lineno", text: String(idx + 1) }),
        el("code", { className: "source-preview-code", text: String(lineText) })
      ));
    });

    parent.appendChild(el("div", { className: "insp-section" },
      el("h4", { className: "insp-section-title", text: subtitle }),
      headerActions,
      linesWrap
    ));
  }

  // ── Wave 19b: Accessible <details> Table Fallbacks (P2-06 / ATLAS-D06) ─────
  function renderEvolutionA11yTable(branchCommits, activeIndices) {
    const table = document.getElementById("evolution-a11y-table");
    if (!table) return;
    const tbody = table.querySelector("tbody");
    if (!tbody) return;
    clear(tbody);
    for (const c of branchCommits || []) {
      const pos = activeIndices ? activeIndices.indexOf(c.index) + 1 : c.index + 1;
      const m = c.metrics || {};
      tbody.appendChild(el("tr", {},
        el("td", { text: String(pos) }),
        el("td", { className: "mono", text: String(c.short_sha || "") }),
        el("td", { text: trunc(String(c.subject || ""), 60) }),
        el("td", { text: String(m.total_symbols || 0) }),
        el("td", { text: String(m.total_tests || 0) }),
        el("td", { text: String(m.total_loc || 0) })
      ));
    }
  }

  function renderHotspotA11yTable(classified) {
    const table = document.getElementById("hotspot-a11y-table");
    if (!table) return;
    const tbody = table.querySelector("tbody");
    if (!tbody) return;
    clear(tbody);
    for (const item of classified || []) {
      const mod = item.mod || {};
      const cls = item.cls || {};
      tbody.appendChild(el("tr", {},
        el("td", { className: "mono", text: String(mod.module_name || mod.short_name || mod.id || "") }),
        el("td", { text: String(cls.label || cls.category || "") }),
        el("td", { text: String(cls.recentChurn !== undefined ? cls.recentChurn : 0) }),
        el("td", { text: String(mod.complexity_max || 0) }),
        el("td", { text: String(mod.loc || 0) }),
        el("td", { text: String(cls.dependentsCount || 0) })
      ));
    }
  }

  function renderDsmA11yTable(model, itemName) {
    const table = document.getElementById("dsm-a11y-table");
    if (!table) return;
    const tbody = table.querySelector("tbody");
    if (!tbody) return;
    clear(tbody);
    if (!model || !model.items || !model.edgeMap) return;
    const byId = new Map(model.items.map((it) => [it.id, it]));
    for (const edge of model.edgeMap.values()) {
      const src = byId.get(edge.source);
      const tgt = byId.get(edge.target);
      const ruleState = edge.isViolation ? "forbidden" : (edge.ruleState || "undeclared");
      tbody.appendChild(el("tr", {},
        el("td", { text: src ? itemName(src) : String(edge.source) }),
        el("td", { text: tgt ? itemName(tgt) : String(edge.target) }),
        el("td", { text: String(edge.weight || 0) }),
        el("td", { text: edge.isCycle ? "Yes" : "No" }),
        el("td", { text: ruleState })
      ));
    }
  }

  function renderShowStubsLabel(commit) {
    updateGraphFilterCounts(commit);
  }

  function updateGraphFilterCounts(commit) {
    const c = commit || getActiveCommit();
    const mods = c ? getVisibleModules(c) : [];
    const stubCount = mods.filter((m) => !m.is_populated).length;
    const labelEl = document.getElementById("show-stubs-label");
    if (labelEl) {
      labelEl.textContent = state.showStubs === false
        ? `Show Stubs (${stubCount} hidden)`
        : `Show Stubs (${stubCount})`;
      labelEl.title = "Stubs are modules with zero extracted classes, functions, constants, or type aliases (e.g. package __init__.py files)";
    }

    const extPkgs = (c && c.external_deps && Array.isArray(c.external_deps.packages))
      ? c.external_deps.packages.filter((p) => {
        if (!p || !p.name) return false;
        const isDirect = p.direct === true || p.is_direct === true || p.relation === "direct";
        return isDirect && String(p.scope || "").toLowerCase() === "production";
      })
      : [];
    const extLabelEl = document.getElementById("show-external-boundary-label");
    if (extLabelEl) {
      extLabelEl.textContent = `External Boundary (${extPkgs.length})`;
    }

    const attSel = document.getElementById("attention-filter-select");
    if (attSel && c) {
      const popMods = mods.filter((m) => m.is_populated);
      let hotCount = 0;
      let dormantCount = 0;
      let riskDormCount = 0;
      let orphanCount = 0;
      let frozenCount = 0;
      for (const m of popMods) {
        const flags = typeof classifyAttentionFlags === "function" ? classifyAttentionFlags(m, c) : null;
        if (flags) {
          if (flags.isHotspot) hotCount += 1;
          if (flags.isDormant) dormantCount += 1;
          if (flags.isRiskDormancy) riskDormCount += 1;
          if (flags.isOrphan) orphanCount += 1;
          if (flags.isFrozen) frozenCount += 1;
        } else {
          const hs = computeHotspotScore(m, "module");
          if (hs && hs.score > 0 && Number(m.loc || 0) >= 10) hotCount += 1;
        }
      }
      const optLabels = {
        all: `All entities (${mods.length})`,
        hotspots: `Hotspots (${hotCount})`,
        dormant: `All Dormant (${dormantCount})`,
        risk_dormancy: `Risk Dormancy (${riskDormCount})`,
        orphans: `Structural Orphans (${orphanCount})`,
        hide_frozen: `Hide Frozen (${Math.max(0, mods.length - frozenCount)})`,
      };
      for (const opt of Array.from(attSel.options)) {
        if (optLabels[opt.value]) opt.textContent = optLabels[opt.value];
      }
    }

    const z1DepSel = document.getElementById("z1-dep-filter");
    if (z1DepSel && c) {
      const modById = new Map((c.modules || []).map((m) => [m.id, m]));
      const edges = (c.edges && Array.isArray(c.edges.module_deps)) ? c.edges.module_deps : [];
      const cycleInfo = typeof computeCycleInfo === "function" ? computeCycleInfo(c, 1) : { edgeSet: new Set() };
      let internalCount = 0;
      let crossCount = 0;
      let cycleCount = 0;
      for (const e of edges) {
        const s = e.source || e[0];
        const t = e.target || e[1];
        if (!s || !t || s === t) continue;
        const sm = modById.get(s);
        const tm = modById.get(t);
        if (sm && tm && normCtx(sm.context) === normCtx(tm.context)) internalCount += 1;
        else crossCount += 1;
        if (cycleInfo.edgeSet && cycleInfo.edgeSet.has(`${s}->${t}`)) cycleCount += 1;
      }
      const depLabels = {
        all: `All dependencies (${edges.length})`,
        internal: `Internal to context (${internalCount})`,
        cross: `Cross-context only (${crossCount})`,
        cycles: `Cycles only (${cycleCount})`,
      };
      for (const opt of Array.from(z1DepSel.options)) {
        if (depLabels[opt.value]) opt.textContent = depLabels[opt.value];
      }
    }

    const filtersBtn = document.getElementById("btn-graph-filters");
    if (filtersBtn) {
      let activeCount = 0;
      if (state.showStubs === false) activeCount += 1;
      if (state.showExternalBoundary) activeCount += 1;
      if (state.attentionFilter && state.attentionFilter !== "all") activeCount += 1;
      if (state.z1DepFilter && state.z1DepFilter !== "all") activeCount += 1;
      filtersBtn.textContent = `Filters (${activeCount} active)`;
    }
  }

  function collectExportLegendEntries(viewKind, commit) {
    const lens = state.lens;
    const swatches = [];
    let title = "";
    let subtitle = "";

    const add = (color, label, dashed) => {
      swatches.push({ color, label, dashed: Boolean(dashed) });
    };

    if (viewKind === "panel-dsm") {
      title = "DSM Matrix · Which modules/contexts depend on which others?";
      add("#dbeafe", "1 → max imports", false);
      add("#1d4ed8", "Heavy coupling", false);
      add("#22c55e", "New in diff", false);
      add("#ffe4e6", "↻ Cycle edge", false);
      add("#be123c", "✕ Forbidden violation", false);
      add("#e2e8f0", "Self (diagonal)", false);
      subtitle = "Row imports Column · Out / In totals shown on margins";
    } else if (lens === "diff") {
      if (state.mode === "diff") {
        title = "Diff Lens · What changed between Base A and Target B?";
        add("#dcfce7", "Added (+)", false);
        add("#fef3c7", "Modified (~)", false);
        add("#ffe4e6", "Removed (-)", false);
        add("#f8fafc", "Unchanged", true);
        subtitle = "Color = structural change status relative to Base A";
      } else {
        const parents = (commit && Array.isArray(commit.parents)) ? commit.parents : [];
        const activeSha = String((commit && (commit.short_sha || commit.sha)) || "").slice(0, 7) || "HEAD";
        if (parents.length > 0) {
          const parentSha = String(parents[0] || "").slice(0, 7);
          title = `Diff Lens (Snapshot) · Base: parent[0] (${parentSha}) → active commit (${activeSha})`;
          add("#dcfce7", "Added (+)", false);
          add("#fef3c7", "Modified (~)", false);
          add("#ffe4e6", "Removed (-)", false);
          add("#f8fafc", "Unchanged", true);
          subtitle = `Base: parent[0] (${parentSha}) → active commit (${activeSha})`;
        } else {
          title = "Diff Lens (Snapshot) · No comparison base (root commit)";
          add("#f8fafc", "Unbased (root commit)", true);
          subtitle = "No comparison base (root commit)";
        }
      }
    } else if (lens === "hotspots") {
      const churnState = getCommitChurnState(commit);
      title = "Hotspots · Where do change frequency and complexity collide?";
      if (!churnState.available) {
        add("#f8fafc", "Unavailable (no churn data)", true);
        subtitle = "Hotspot scale unavailable (no churn data) · Rebuild index to populate history";
      } else {
        let maxHeat = 1;
        let usedFallback = false;
        for (const m of getVisibleModules(commit)) {
          const hs = computeHotspotScore(m, "module");
          if (hs.isFallback) usedFallback = true;
          const mLoc = Number(m.loc || 0);
          if (hs.maxCc > 0 && mLoc >= 10 && !m.is_stub && m.is_populated) {
            maxHeat = Math.max(maxHeat, hs.score);
          }
        }
        const tWarm = Math.round(maxHeat * 0.25);
        const tHot = Math.round(maxHeat * 0.55);
        const tCrit = Math.round(maxHeat * 0.8);
        add("#f1f5f9", "Zero-CC / Low mass (LOC < 10 or stub)", true);
        add("#dbeafe", `Cool (0–25% · 0–${tWarm})`, false);
        add("#fef3c7", `Warm (25–55% · ${tWarm}–${tHot})`, false);
        add("#fed7aa", `Hot (55–80% · ${tHot}–${tCrit})`, false);
        add("#ffe4e6", `Critical (80–100% · ${tCrit}–${maxHeat})`, false);
        const windowNote = usedFallback
          ? "Fallback: all-time churn (recent_churn_20 unavailable)"
          : "Last 20 commits";
        subtitle = `Score = Recent Churn (20 commits) × Max CC · Window: ${windowNote} · Range: 0 → ${maxHeat} commits×CC · Min-mass rule: LOC >= 10, Max CC >= 1`;
      }
    } else if (lens === "quality") {
      const rules = getQualityRules(commit);
      const docPct = Math.round(rules.docstring_threshold * 100);
      const covPct = Math.round(rules.coverage_threshold_pct);
      const covMeta = getCoverageMetadata(commit);
      const sourceLabel = getCoverageSourceLabel(covMeta);
      const visMods = getVisibleModules(commit);
      const popMods = visMods.filter((m) => m.is_populated && !m.is_stub && !m.is_generated);
      const completeMods = popMods.filter((m) => classifyModuleQualityState(m, commit).state === "complete");
      title = "Quality Lens · 5-state test/coverage and documentation health";
      add("#dcfce7", `Complete (${completeMods.length}/${popMods.length} · >= ${docPct}% · ${sourceLabel})`, false);
      add("#fef3c7", "Missing tests", false);
      add("#e0f2fe", "Missing docs", false);
      add("#ffe4e6", "Missing both", false);
      add("#f8fafc", "N/A (Stub / Generated)", true);
      subtitle = `Complete: ${completeMods.length}/${popMods.length} (${popMods.length}/${visMods.length} populated) · threshold >= ${docPct}% docs or ${rules.coverage_field} >= ${covPct}% · source: ${sourceLabel}`;
    } else if (lens === "adr") {
      title = `ADR / SPEC Lens · Which components trace to ${state.adrRef || "selected ref"}?`;
      add("#1e293b", `Linked to ${state.adrRef || "selected ref"}`, false);
      add("#f8fafc", "Not linked", true);
      subtitle = "Match derived from explicit ADR/SPEC references in docstrings and metadata";
    } else if (lens === "effects") {
      const tableVer = getEffectsTableVersion(commit);
      const effSum = (commit && commit.effects_summary) || {};
      const aMod = Number(effSum.analyzed_modules ?? getVisibleModules(commit).length);
      const tMod = Number(effSum.total_modules ?? (commit && Array.isArray(commit.modules) ? commit.modules.length : aMod));
      const aFn = Number(effSum.analyzed_functions ?? 0);
      const tFn = Number(effSum.total_functions ?? aFn);
      title = `Effects & Purity Lens · Effects Table v${tableVer}`;
      add("#dcfce7", "✓ Declared Pure", false);
      add("#f8fafc", "○ No Known Effect Collected", false);
      add("#dbeafe", "● Has Known Effects", false);
      add("#f5f3ff", "? Unknown Dynamic", true);
      add("#ffe4e6", "⚠ Conflict", false);
      for (const meta of Object.values(EFFECT_CATEGORY_META)) {
        add(meta.fill, `${meta.icon} ${meta.label}`, false);
      }
      subtitle = `Effects Table v${tableVer} · Analyzed: ${aMod}/${tMod} modules · ${aFn}/${tFn} functions · Non-color icons + borders distinguish purity states; absence of evidence never labeled "Pure"`;
    } else if (lens === "config") {
      title = "Which modules define or read configuration and secret references?";
      const cfgInfo = collectConfigMapSummary(commit);
      for (const meta of Object.values(CONFIG_ROLE_META)) {
        add(meta.fill, `${meta.icon} ${meta.label}`, meta.borderStyle === "dashed");
      }
      const markersPart = cfgInfo.markersSearched.length ? ` · Markers: ${cfgInfo.markersSearched.join(", ")}` : "";
      subtitle = `Configs: ${cfgInfo.summary.total_entries} · Settings classes: ${cfgInfo.settingsClasses.length} · Analyzed: ${cfgInfo.analyzed_modules} modules, ${cfgInfo.analyzed_classes} classes${markersPart} · Secret refs: ${cfgInfo.summary.secret_ref_count} · Dynamic: ${cfgInfo.summary.unresolved_dynamic_count}`;
    } else if (lens === "persistence") {
      title = "Which modules write, read, or both read and write persistence stores?";
      const persInfo = collectPersistenceMapSummary(commit);
      for (const meta of Object.values(PERSISTENCE_ROLE_META)) {
        add(meta.fill, `${meta.icon} ${meta.label}`, false);
      }
      subtitle = `Stores: ${persInfo.summary.total_stores} · Balanced: ${persInfo.summary.balanced_count} · Write-only: ${persInfo.summary.write_only_count} · Read-only: ${persInfo.summary.read_only_count} · ${formatAnalysisScopeText(persInfo.analysisScope)}`;
    } else if (lens === "errors") {
      title = "Where are exceptions raised, caught, or captured broadly?";
      const errInfo = collectErrorsMapSummary(commit);
      for (const meta of Object.values(ERROR_VISUAL_META)) {
        add(meta.fill, `${meta.icon} ${meta.label}`, false);
      }
      subtitle = `Raises: ${errInfo.summary.functions_with_raises} · Catches: ${errInfo.summary.functions_with_catches} · Broad: ${errInfo.summary.broad_catch_count} · ${formatAnalysisScopeText(errInfo.analysisScope)}`;
    } else if (lens === "concurrency") {
      title = "Which modules contain async, threads, processes, locks, or shared mutable state?";
      const concInfo = collectConcurrencyMapSummary(commit);
      for (const meta of Object.values(CONCURRENCY_VISUAL_META)) {
        add(meta.fill, `${meta.icon} ${meta.label}`, false);
      }
      subtitle = `Async: ${concInfo.summary.async_modules} · Threads: ${concInfo.summary.thread_modules} · Locks: ${concInfo.summary.lock_modules} · Shared states: ${concInfo.summary.total_shared_states} · ${formatAnalysisScopeText(concInfo.analysisScope)} · Never proves race-freedom.`;
    } else if (lens === "ownership") {
      title = "Which contexts and modules have declared owners vs undeclared ownership?";
      const ownInfo = collectOwnershipMapSummary(commit);
      add(OWNERSHIP_VISUAL_META.declared.fill, `${OWNERSHIP_VISUAL_META.declared.icon} Declared Owner`, false);
      add(OWNERSHIP_VISUAL_META.undeclared.fill, `${OWNERSHIP_VISUAL_META.undeclared.icon} Undeclared Owner`, true);
      subtitle = `Contexts: ${ownInfo.summary.declared_contexts}/${ownInfo.summary.total_contexts} declared · Modules: ${ownInfo.summary.declared_modules}/${ownInfo.summary.total_modules} declared · Commit authorship != declared ownership.`;
    } else if (lens === "runtime") {
      title = "Which static modules and edges were observed in the loaded runtime artifact?";
      const rt = getActiveRuntimeOverlay(commit);
      for (const meta of Object.values(RUNTIME_VISUAL_META)) {
        add(meta.fill, `${meta.icon} ${meta.label}`, meta.borderStyle === "dashed");
      }
      subtitle = rt.available
        ? `Observed: ${rt.summary.static_and_observed_count} · Unobserved: ${rt.summary.static_only_unobserved_count} · Unmatched: ${rt.summary.observed_only_count} · Unobserved != dead.`
        : "No runtime artifact loaded. Load a .json artifact in Investigate -> Runtime.";
    } else {
      title = "Architecture Lens · Base structural lens (declared zones only)";
      add("#fef3c7", "Core / Kernel", false);
      add("#f3e8ff", "Contracts", false);
      add("#ccfbf1", "Infra / Adapters", false);
      add("#e0f2fe", "Services / Layers", false);
      add("#dcfce7", "Domain / Tests", false);
      add("#f8fafc", "Stub / Undeclared", true);
      subtitle = "Base structural lens · Zones from declared ZonePolicy / architecture rules (undeclared contexts remain Undeclared; names never infer layers)";
    }

    if (viewKind === "panel-treemap") {
      const metricNames = {
        loc: "LOC",
        cc: "Complexity (CC)",
        symbols: "Symbols",
        churn: "Churn",
      };
      const lensNames = {
        architecture: "Architecture layer",
        diff: "Diff change",
        hotspots: "Hotspots",
        quality: "Test & doc health",
        adr: `ADR link (${state.adrRef || "ref"})`,
        effects: `Effects & Purity (Table v${getEffectsTableVersion(commit)})`,
        config: "Configuration & Secret References",
        persistence: "Persistence Role (Writer / Reader / Read+Write)",
        errors: "Error & Exception Propagation",
        concurrency: "Concurrency & Shared Mutable State",
        ownership: "Declared Ownership & Authorship",
        runtime: "Runtime Artifact Overlay",
      };
      title = `Treemap · Area = ${metricNames[state.treemapMetric] || state.treemapMetric} · Color = ${lensNames[lens] || lens}`;
    } else if (viewKind === "panel-graph") {
      const sizeScale = getActiveGraphSizeScale(commit);
      let sizeNote = "";
      if (sizeScale.metric === "uniform") {
        sizeNote = "Size = Uniform";
      } else if (!sizeScale.available) {
        sizeNote = `Size = ${sizeScale.label} (unavailable for this level)`;
        add("#f8fafc", `${sizeScale.label} unavailable`, true);
      } else {
        sizeNote = `Size = ${sizeScale.label} (${sizeScale.min} -> ${sizeScale.max} ${sizeScale.unit})`;
        add("#f8fafc", "Metric unavailable (dashed)", true);
      }
      subtitle = subtitle
        ? `${subtitle} · ${sizeNote} · Arrow A → B means A depends on B · ↑ Dependents reach selected · ↓ Dependencies are relied on by selected`
        : `${sizeNote} · Arrow A → B means A depends on B · ↑ Dependents reach selected · ↓ Dependencies are relied on by selected`;
    }

    return { title, subtitle, swatches };
  }

  function getLegendShapeGlyph(label, dashed) {
    const low = String(label || "").toLowerCase();
    if (dashed || low.includes("stub") || low.includes("unchanged") || low.includes("external")) return "◇";
    if (low.includes("cycle") || low.includes("violation") || low.includes("removed") || low.includes("error")) return "▲";
    if (low.includes("hotspot") || low.includes("modified") || low.includes("risk")) return "◆";
    if (low.includes("complete") || low.includes("added") || low.includes("pure")) return "●";
    return "■";
  }

  function applyLegendCategoryFilterToCy() {
    if (!cyInstance || cyInstance.destroyed()) return;
    const key = String(state.legendCategoryFilter || "").trim().toLowerCase();
    cyInstance.batch(() => {
      cyInstance.nodes("[!isGroup]").forEach((n) => {
        if (!key) {
          n.removeClass("legend-dimmed");
          n.style("opacity", 1);
          return;
        }
        const label = String(n.data("label") || "").toLowerCase();
        const isCycle = Boolean(n.data("isCycle"));
        const isExt = Boolean(n.data("isExternalBoundary"));
        const entity = n.data("entity") || {};
        const data = entity.data || {};
        const isStub = data.is_stub === true || data.is_populated === false;
        let matches = false;
        if (key.includes("cycle")) matches = isCycle;
        else if (key.includes("external")) matches = isExt;
        else if (key.includes("stub") || key.includes("empty")) matches = isStub;
        else if (key.includes("violation")) matches = n.hasClass("violation-node");
        else if (label.includes(key)) matches = true;
        else if (data.layer && String(data.layer).toLowerCase().includes(key)) matches = true;
        else if (data.zone && String(data.zone).toLowerCase().includes(key)) matches = true;
        n.toggleClass("legend-dimmed", !matches);
        n.style("opacity", matches ? 1 : 0.22);
      });
    });
  }

  function countLegendMatches(label, viewKind) {
    if (viewKind !== "panel-graph" || !cyInstance || cyInstance.destroyed()) return null;
    const key = String(label || "").toLowerCase();
    let count = 0;
    cyInstance.nodes("[!isGroup]").forEach((n) => {
      const nLabel = String(n.data("label") || "").toLowerCase();
      const entity = n.data("entity") || {};
      const data = entity.data || {};
      if (key.includes("cycle") && n.data("isCycle")) count += 1;
      else if (key.includes("external") && n.data("isExternalBoundary")) count += 1;
      else if ((key.includes("stub") || key.includes("empty")) && (data.is_stub === true || data.is_populated === false)) count += 1;
      else if (data.layer && key.includes(String(data.layer).toLowerCase())) count += 1;
      else if (data.zone && key.includes(String(data.zone).toLowerCase())) count += 1;
      else if (key.includes("domain") && nLabel.includes("domain")) count += 1;
    });
    return count;
  }

  function renderUniversalLegend(container, viewKind, commit) {
    if (!container) return;
    clear(container);

    const legend = collectExportLegendEntries(viewKind, commit);
    const activeFilter = String(state.legendCategoryFilter || "").toLowerCase();
    const swatches = legend.swatches.map((sw) => {
      const filterKey = String(sw.label || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
      const isPressed = Boolean(activeFilter && activeFilter === filterKey);
      const count = countLegendMatches(sw.label, viewKind);
      const glyph = getLegendShapeGlyph(sw.label, sw.dashed);
      return el("button", {
        type: "button",
        className: "legend-item legend-filter-btn",
        "aria-pressed": String(isPressed),
        "data-legend-key": filterKey,
        title: `Toggle filter: ${sw.label}`,
        onClick: () => {
          state.legendCategoryFilter = state.legendCategoryFilter === filterKey ? "" : filterKey;
          syncAtlasHashState();
          renderUniversalLegend(container, viewKind, getActiveCommit());
          applyLegendCategoryFilterToCy();
        },
      },
        el("span", {
          className: sw.dashed ? "legend-swatch legend-swatch-dashed" : "legend-swatch",
          style: sw.dashed ? "" : `background:${sw.color}`,
          "aria-hidden": "true",
        }),
        el("span", { className: "legend-shape-glyph", text: glyph, "aria-hidden": "true" }),
        el("span", { text: sw.label }),
        count !== null ? el("span", { className: "legend-chip-count", text: `(${count})` }) : null
      );
    });

    container.appendChild(el("span", { className: "legend-question", text: legend.title }));
    if (swatches.length) {
      container.appendChild(el("div", { className: "legend-swatches" }, swatches));
    }
    if (legend.subtitle) {
      container.appendChild(el("span", { className: "legend-scale-note", text: legend.subtitle }));
    }
  }

  function renderGlobalLegendDialog(commit) {
    const body = document.getElementById("global-legend-body");
    if (!body) return;
    clear(body);
    const activeLegend = collectExportLegendEntries(state.activeTab, commit);

    const makeSection = (title, entries, note) => {
      const sec = el("section", { className: "global-legend-section" });
      sec.appendChild(el("h2", { className: "global-legend-section-title", text: title }));
      const grid = el("div", { className: "global-legend-grid" });
      for (const item of entries) {
        grid.appendChild(el("div", { className: "global-legend-entry" },
          el("span", {
            className: item.dashed ? "legend-swatch legend-swatch-dashed" : "legend-swatch",
            style: item.dashed ? "" : `background:${item.color}`,
            "aria-hidden": "true",
          }),
          el("span", { className: "legend-shape-glyph", text: item.glyph || getLegendShapeGlyph(item.label, item.dashed), "aria-hidden": "true" }),
          el("span", { text: item.label })
        ));
      }
      sec.appendChild(grid);
      if (note) sec.appendChild(el("p", { className: "global-legend-note", text: note }));
      return sec;
    };

    body.appendChild(makeSection("Boxes & Edges", [
      { color: "#e0f2fe", label: "Territory / Context (Z0)", glyph: "▢" },
      { color: "#ffffff", label: "Module (Z1)", glyph: "□" },
      { color: "#ede9fe", label: "Type / Class (Z2)", glyph: "◇" },
      { color: "#f0fdfa", label: "External Boundary", dashed: true, glyph: "◇" },
      { color: "#64748b", label: "Solid dependency (A → B)", glyph: "→" },
      { color: "#dc2626", label: "Cycle SCC edge", glyph: "↻" },
      { color: "#be123c", label: "Forbidden rule violation", glyph: "▲" },
      { color: "#7c3aed", label: "Missing expected rule", dashed: true, glyph: "…" },
    ], "Double-click compound boxes to drill down across Z0 Territories, Z1 Modules, Z2 Types, and Z3 Calls."));

    body.appendChild(makeSection(
      `Active Lens: ${LENS_LABELS_W26[state.lens] || state.lens}`,
      activeLegend.swatches.map((s) => ({ color: s.color, label: s.label, dashed: s.dashed })),
      activeLegend.subtitle || "Active lens fill colors remain intact when selecting a node; reach appears as outlines and badges."
    ));

    body.appendChild(makeSection("Metrics & Buckets", [
      { color: "#f59e0b", label: "Hotspot Score = Churn × Max CC", glyph: "◆" },
      { color: "#3b82f6", label: "Max CC: peak callable complexity", glyph: "■" },
      { color: "#14b8a6", label: "Populated / Total files (n / m)", glyph: "●" },
      { color: "#94a3b8", label: "N/A = unmeasured (distinct from 0)", dashed: true, glyph: "○" },
    ], "Zero-CC, stubs, and low-mass modules (LOC < 10) never receive Critical hotspot classification."));

    body.appendChild(makeSection("CC Distribution Buckets", [
      { color: "#10b981", label: "1–5 (low branching)", glyph: "■" },
      { color: "#3b82f6", label: "6–10 (moderate branching)", glyph: "■" },
      { color: "#f59e0b", label: "11–20 (elevated branching)", glyph: "■" },
      { color: "#f97316", label: "21–30 (high branching)", glyph: "■" },
      { color: "#dc2626", label: ">30 (very high branching)", glyph: "■" },
    ], "Bucket counts sum to callable_count for each Context and Module. Instability = Ce / (Ca + Ce) is a neutral dependency balance ratio, never a quality grade."));

    body.appendChild(makeSection("Class Cohesion (Z2)", [
      { color: "#3b82f6", label: "Measured: connected method components sharing self.<attr>", glyph: "◇" },
      { color: "#94a3b8", label: "N/A: dataclass, Protocol/ABC, Enum, < 2 methods, stub, or dynamic self", dashed: true, glyph: "○" },
    ], "Each component groups eligible instance methods connected by shared attribute reads, writes, or deletes. N/A states are neutral and never quality alerts."));

    body.appendChild(makeSection("Effects, Config, Concurrency & Errors", [
      { color: "#10b981", label: "Pure / no observed effects", glyph: "●" },
      { color: "#f59e0b", label: "I/O or Config reference", glyph: "◆" },
      { color: "#6366f1", label: "Async / Threads / Locks", glyph: "⚡" },
      { color: "#ef4444", label: "AST Raise / Broad Catch", glyph: "▲" },
    ], "Empty sections in the Inspector collapse to a single line showing the analyzed denominator."));

    body.appendChild(makeSection("Relation Directions", [
      { color: "#d97706", label: "↑ Used by / Dependents (orange in selection & hover)", glyph: "↑" },
      { color: "#6d28d9", label: "↓ Uses / Dependencies (purple in selection & hover)", glyph: "↓" },
    ], "Arrow A → B means A uses B. Orange is always Used by (dependents); purple is always Uses (dependencies). Hover uses dashed provisional edges without changing hue."));

    body.appendChild(makeSection("Timeline Ingestion States", [
      { color: "#10b981", label: "Ready (fully indexed)", glyph: "●" },
      { color: "#94a3b8", label: "Queued (pending backfill)", dashed: true, glyph: "○" },
      { color: "#f59e0b", label: "Partial (provisional metrics)", glyph: "◆" },
      { color: "#ef4444", label: "Failed (check diagnostics)", glyph: "▲" },
    ], "Static HTML bundles show pre-indexed snapshots; Workspace Server updates timeline nodes live."));
  }

  function appendInlineMarkdown(parent, text) {
    const src = String(text || "");
    const tokenRe = /(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))/g;
    let last = 0;
    let match;
    while ((match = tokenRe.exec(src)) !== null) {
      if (match.index > last) {
        parent.appendChild(document.createTextNode(src.slice(last, match.index)));
      }
      const tok = match[0];
      if (tok.startsWith("`") && tok.endsWith("`")) {
        parent.appendChild(el("code", { text: tok.slice(1, -1) }));
      } else if (tok.startsWith("**") && tok.endsWith("**")) {
        parent.appendChild(el("strong", { text: tok.slice(2, -2) }));
      } else if (tok.startsWith("[")) {
        const linkMatch = tok.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
        if (linkMatch) {
          const label = linkMatch[1];
          const href = linkMatch[2].trim();
          if (isSafeMarkdownHref(href)) {
            const attrs = { href, text: label };
            if (/^https?:\/\//i.test(href)) {
              attrs.rel = "noopener noreferrer";
              attrs.target = "_blank";
            }
            parent.appendChild(el("a", attrs));
          } else {
            parent.appendChild(document.createTextNode(`${label} (blocked link)`));
          }
        } else {
          parent.appendChild(document.createTextNode(tok));
        }
      }
      last = tokenRe.lastIndex;
    }
    if (last < src.length) {
      parent.appendChild(document.createTextNode(src.slice(last)));
    }
  }

  function renderSafeMarkdown(markdownText) {
    const root = el("article", { className: "doc-reader-body" });
    const lines = String(markdownText || "").replace(/\r\n/g, "\n").split("\n");
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];

      // Fenced code blocks.
      if (line.trim().startsWith("```")) {
        const codeLines = [];
        i += 1;
        while (i < lines.length && !lines[i].trim().startsWith("```")) {
          codeLines.push(lines[i]);
          i += 1;
        }
        i += 1;
        root.appendChild(el("pre", { className: "code-block" }, el("code", { text: codeLines.join("\n") })));
        continue;
      }

      // Skip blank lines between blocks.
      if (!line.trim()) {
        i += 1;
        continue;
      }

      // Headings (# / ## / ###).
      const headingMatch = line.match(/^(#{1,6})\s+(.*)$/);
      if (headingMatch) {
        const level = headingMatch[1].length;
        const tag = level <= 1 ? "h4" : level === 2 ? "h5" : "h6";
        const h = el(tag);
        appendInlineMarkdown(h, headingMatch[2].trim());
        root.appendChild(h);
        i += 1;
        continue;
      }

      // Blockquotes.
      if (line.trim().startsWith(">")) {
        const qLines = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) {
          qLines.push(lines[i].trim().replace(/^>\s?/, ""));
          i += 1;
        }
        const bq = el("blockquote");
        appendInlineMarkdown(bq, qLines.join(" "));
        root.appendChild(bq);
        continue;
      }

      // Simple markdown pipe tables.
      if (line.trim().startsWith("|") && i + 1 < lines.length && /^\s*\|?\s*[-:| ]+\|\s*$/.test(lines[i + 1])) {
        const parseRow = (row) => row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
        const table = el("table");
        const thead = el("thead");
        const headTr = el("tr");
        for (const cell of parseRow(line)) {
          const th = el("th");
          appendInlineMarkdown(th, cell);
          headTr.appendChild(th);
        }
        thead.appendChild(headTr);
        table.appendChild(thead);
        const tbody = el("tbody");
        i += 2;
        while (i < lines.length && lines[i].trim().startsWith("|")) {
          const tr = el("tr");
          for (const cell of parseRow(lines[i])) {
            const td = el("td");
            appendInlineMarkdown(td, cell);
            tr.appendChild(td);
          }
          tbody.appendChild(tr);
          i += 1;
        }
        table.appendChild(tbody);
        root.appendChild(table);
        continue;
      }

      // Unordered lists.
      if (/^\s*[-*]\s+/.test(line)) {
        const ul = el("ul");
        while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
          const li = el("li");
          appendInlineMarkdown(li, lines[i].replace(/^\s*[-*]\s+/, ""));
          ul.appendChild(li);
          i += 1;
        }
        root.appendChild(ul);
        continue;
      }

      // Ordered lists.
      if (/^\s*\d+\.\s+/.test(line)) {
        const ol = el("ol");
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
          const li = el("li");
          appendInlineMarkdown(li, lines[i].replace(/^\s*\d+\.\s+/, ""));
          ol.appendChild(li);
          i += 1;
        }
        root.appendChild(ol);
        continue;
      }

      // Paragraph accumulation.
      const pLines = [];
      while (
        i < lines.length &&
        lines[i].trim() &&
        !lines[i].trim().startsWith("```") &&
        !lines[i].trim().startsWith(">") &&
        !/^(#{1,6})\s+/.test(lines[i]) &&
        !/^\s*[-*]\s+/.test(lines[i]) &&
        !/^\s*\d+\.\s+/.test(lines[i])
      ) {
        pLines.push(lines[i].trim());
        i += 1;
      }
      const p = el("p");
      appendInlineMarkdown(p, pLines.join(" "));
      root.appendChild(p);
    }
    return root;
  }

  function resolveDocRecord(refOrPath) {
    const docId = normalizeDocId(refOrPath);
    const rawDoc = (documentsMap && docId && documentsMap[docId]) || null;
    const commit = getActiveCommit();
    const linkedContexts = [];
    const linkedModules = [];
    const linkedCommits = [];

    if (commit) {
      for (const ctx of commit.contexts || []) {
        if ((ctx.refs || []).some((r) => normalizeDocId(r) === docId)) {
          linkedContexts.push(ctx);
        }
      }
      for (const mod of commit.modules || []) {
        if ((mod.refs || []).some((r) => normalizeDocId(r) === docId)) {
          linkedModules.push(mod);
        }
      }
    }

    const activeIndices = getActiveBranchIndices();
    const candidateCommits = activeIndices.length ? activeIndices.map((idx) => commits[idx]).filter(Boolean) : commits;
    const seenSha = new Set();
    for (const c of candidateCommits) {
      const refsMatch = (c.refs || []).some((r) => normalizeDocId(r) === docId);
      const adrMatch = (c.adrs || []).some((p) => normalizeDocId(p) === docId);
      const specMatch = (c.specs || []).some((p) => normalizeDocId(p) === docId);
      if ((refsMatch || adrMatch || specMatch) && !seenSha.has(c.sha || c.index)) {
        seenSha.add(c.sha || c.index);
        linkedCommits.push(c);
      }
    }

    return {
      docId,
      doc: rawDoc,
      linkedContexts,
      linkedModules,
      linkedCommits,
      expectedPath: (rawDoc && rawDoc.path) || (String(refOrPath || "").includes("/") ? String(refOrPath) : ""),
    };
  }

  function openDocumentReader(refOrPath, { highlightInLens = false } = {}) {
    const docId = normalizeDocId(refOrPath);
    if (!docId) return;
    if (!state.activeDocId) {
      state.docReturnState = {
        activeTab: state.activeTab,
        lens: state.lens,
        adrRef: state.adrRef,
        selected: state.selected,
      };
    }
    state.activeDocId = docId;

    // Only change lens when explicitly requested by user action.
    if (highlightInLens) {
      state.lens = "adr";
      state.adrRef = docId;
      const lensSel = document.getElementById("lens-select");
      const adrSel = document.getElementById("adr-select");
      const adrLabel = document.getElementById("adr-select-label");
      const adrReaderBtn = document.getElementById("btn-open-adr-reader");
      if (lensSel) lensSel.value = "adr";
      if (adrSel) adrSel.hidden = false;
      if (adrLabel) adrLabel.hidden = false;
      if (adrReaderBtn) adrReaderBtn.hidden = false;
      populateAdrSelect();
      renderActivePanel();
    }

    if (!state.inspectorOpen) toggleInspector(true);
    renderInspector();
    announce(`Opened document ${docId}`);
  }

  function closeDocumentReader() {
    const ret = state.docReturnState;
    state.activeDocId = null;
    state.docReturnState = null;

    if (ret) {
      state.activeTab = ret.activeTab || "panel-graph";
      state.lens = ret.lens || "architecture";
      state.adrRef = ret.adrRef || "";
      state.selected = ret.selected || null;

      const lensSel = document.getElementById("lens-select");
      const adrSel = document.getElementById("adr-select");
      const adrLabel = document.getElementById("adr-select-label");
      const adrReaderBtn = document.getElementById("btn-open-adr-reader");
      const showAdr = state.lens === "adr";
      if (lensSel) lensSel.value = state.lens;
      if (adrSel) adrSel.hidden = !showAdr;
      if (adrLabel) adrLabel.hidden = !showAdr;
      if (adrReaderBtn) adrReaderBtn.hidden = !showAdr || !state.adrRef;
      if (showAdr) populateAdrSelect();

      const targetTab = document.querySelector(`[role="tab"][data-panel="${state.activeTab}"]`);
      if (targetTab) {
        document.querySelectorAll('[role="tab"]').forEach((t) => {
          const isTarget = t === targetTab;
          t.setAttribute("aria-selected", String(isTarget));
          t.setAttribute("tabindex", isTarget ? "0" : "-1");
          const panel = document.getElementById(t.dataset.panel);
          if (panel) panel.hidden = !isTarget;
        });
      }
    }

    renderAll();
    announce("Closed document reader");
  }

  function populateAdrSelect() {
    const c = getActiveCommit();
    const sel = document.getElementById("adr-select");
    const readerBtn = document.getElementById("btn-open-adr-reader");
    const refs = new Set();
    if (c) {
      for (const r of c.adrs || []) { const id = normalizeDocId(r); if (id) refs.add(id); }
      for (const r of c.specs || []) { const id = normalizeDocId(r); if (id) refs.add(id); }
      for (const m of c.modules || []) for (const r of m.refs || []) { const id = normalizeDocId(r); if (id) refs.add(id); }
      for (const ctx of c.contexts || []) for (const r of ctx.refs || []) { const id = normalizeDocId(r); if (id) refs.add(id); }
    }
    for (const k of Object.keys(documentsMap || {})) {
      const id = normalizeDocId(k);
      if (id) refs.add(id);
    }
    const sorted = Array.from(refs).sort();
    clear(sel);
    if (!sorted.length) {
      sel.appendChild(el("option", { value: "", text: "No ADR/SPEC refs" }));
      state.adrRef = "";
      if (readerBtn) readerBtn.hidden = true;
      return;
    }
    for (const r of sorted) sel.appendChild(el("option", { value: r, text: r }));
    const currentNorm = normalizeDocId(state.adrRef);
    if (!currentNorm || !refs.has(currentNorm)) state.adrRef = sorted[0];
    else state.adrRef = currentNorm;
    sel.value = state.adrRef;
    if (readerBtn) readerBtn.hidden = state.lens !== "adr" || !state.adrRef;
  }

  // ── Master Render Dispatcher ────────────────────────────────────────────────
  function renderSnapshotAgeBadge(meta, currentPayload) {
    const pill = document.getElementById("snapshot-age-pill");
    if (!pill) return;
    const ts = (meta && meta.updated_at) || (currentPayload && currentPayload.generated_at) || "";
    const shortSha = String((currentPayload && currentPayload.head_sha) || "").slice(0, 7);
    if (!ts) {
      pill.textContent = "";
      pill.title = "";
      pill.hidden = true;
      return;
    }
    const formatted = formatHumanDate(ts, 0) || String(ts);
    const prefix = meta && meta.cache_hit === false ? "Built" : "Cached";
    pill.textContent = shortSha ? `${prefix} ${formatted} · ${shortSha}` : `${prefix} ${formatted}`;
    pill.title = `${ts} — Click Rebuild to re-analyze from Git`;
    pill.hidden = false;
    syncWave26Chrome();
  }

  function renderLensNoticeBanner() {
    const banner = document.getElementById("lens-notice-banner");
    if (!banner) return;
    clear(banner);
    banner.classList.remove("is-warning", "is-info");
    if (state.lens === "persistence") {
      const persInfo = collectPersistenceMapSummary(getActiveCommit());
      banner.classList.add("is-info");
      banner.appendChild(el("span", {
        text: `Persistence · ${formatAnalysisScopeText(persInfo.analysisScope)}`,
      }));
      banner.hidden = false;
      return;
    }
    if (state.lens === "errors") {
      const errInfo = collectErrorsMapSummary(getActiveCommit());
      banner.classList.add("is-warning");
      banner.appendChild(el("span", { text: `⚠ ${errInfo.caveat} · ${formatAnalysisScopeText(errInfo.analysisScope)}` }));
      banner.hidden = false;
      return;
    }
    if (state.lens === "concurrency") {
      const concInfo = collectConcurrencyMapSummary(getActiveCommit());
      banner.classList.add("is-warning");
      banner.appendChild(el("span", { text: `⚠ ${concInfo.caveat} · ${formatAnalysisScopeText(concInfo.analysisScope)}` }));
      banner.hidden = false;
      return;
    }
    if (state.lens === "diff" && state.mode !== "diff") {
      const activeCommit = getActiveCommit();
      const parents = (activeCommit && Array.isArray(activeCommit.parents)) ? activeCommit.parents : [];
      const activeSha = String((activeCommit && (activeCommit.short_sha || activeCommit.sha)) || "").slice(0, 7) || "HEAD";
      if (parents.length > 0) {
        banner.classList.add("is-info");
        banner.appendChild(el("span", {
          text: `Base: parent[0] (${String(parents[0]).slice(0, 7)}) → active commit (${activeSha})`,
        }));
      } else {
        banner.classList.add("is-warning");
        banner.appendChild(el("span", { text: "No comparison base (root commit)" }));
      }
      banner.hidden = false;
      return;
    }
    if (state.lens === "ownership") {
      const ownInfo = collectOwnershipMapSummary(getActiveCommit());
      banner.classList.add("is-info");
      banner.appendChild(el("span", {
        text: `Declared ownership: ${ownInfo.summary.declared_contexts}/${ownInfo.summary.total_contexts} contexts · ${ownInfo.summary.declared_modules}/${ownInfo.summary.total_modules} modules (${ownInfo.summary.undeclared_modules} undeclared). Commit authorship is NOT declared ownership.`,
      }));
      banner.hidden = false;
      return;
    }
    if (state.lens === "runtime") {
      const rt = getActiveRuntimeOverlay(getActiveCommit());
      if (!rt.available) {
        banner.classList.add("is-warning");
        banner.appendChild(el("span", {
          text: `⚠ No runtime artifact loaded. ${rt.reason} ${DEFAULT_RUNTIME_CAVEAT}`,
        }));
      } else {
        banner.classList.add(rt.commit_match === "mismatch" ? "is-warning" : "is-info");
        const prov = rt.provenance || {};
        banner.appendChild(el("span", {
          text: `Runtime Overlay (${prov.source || "artifact"} · match: ${rt.commit_match}): ${rt.summary.static_and_observed_count} observed, ${rt.summary.static_only_unobserved_count} unobserved, ${rt.summary.observed_only_count} unmatched. ${DEFAULT_RUNTIME_CAVEAT}`,
        }));
      }
      banner.hidden = false;
      return;
    }
    if (state.lens !== "hotspots") {
      banner.hidden = true;
      return;
    }
    const churnState = getCommitChurnState(getActiveCommit());
    if (!churnState.available) {
      banner.classList.add("is-warning");
      banner.appendChild(el("span", { text: `⚠ ${churnState.reason}` }));
      if (workspaceState.serverMode && workspaceState.activeRepoPath) {
        banner.appendChild(el("button", {
          type: "button",
          className: "btn btn-sm",
          text: "Rebuild",
          onClick: () => { void loadWorkspaceProject(workspaceState.activeRepoPath, true); },
        }));
      }
      banner.hidden = false;
      return;
    }
    banner.classList.add("is-info");
    banner.appendChild(el("span", {
      text: "Hotspots: Score = Recent Churn (20 commits) × Max CC · Min-mass rule: LOC >= 10, Max CC >= 1 (zero-CC/low-mass/stubs never Critical)",
    }));
    banner.hidden = false;
  }

  function renderDiffDrawer() {
    const drawer = document.getElementById("diff-changes-drawer");
    const body = document.getElementById("diff-drawer-body");
    const countsPill = document.getElementById("diff-drawer-counts");
    const toggleBtn = document.getElementById("btn-toggle-diff-drawer");
    if (!drawer || !body || !countsPill || !toggleBtn) return;

    if (state.mode !== "diff") {
      drawer.hidden = true;
      return;
    }

    drawer.hidden = false;
    const diff = computeDiff(getBaseCommit(), getActiveCommit());
    toggleBtn.textContent = state.diffDrawerOpen ? "Hide" : "Show";
    toggleBtn.setAttribute("aria-expanded", String(state.diffDrawerOpen));
    body.hidden = !state.diffDrawerOpen;

    if (diff.sameCommit || diff.identicalTree) {
      countsPill.className = "pill pill-slate";
      countsPill.textContent = "Identical snapshots";
    } else {
      countsPill.className = "pill pill-amber";
      countsPill.textContent = `+${diff.counts.added} / ~${diff.counts.modified} / -${diff.counts.removed} mod · +${diff.symbolCounts.added} / ~${diff.symbolCounts.modified} / -${diff.symbolCounts.removed} sym`;
    }

    clear(body);
    if (diff.sameCommit) {
      body.appendChild(el("div", {
        className: "diff-identical-banner",
        text: "Identical snapshots: Base A and Target B point to the same commit.",
      }));
      return;
    }
    if (diff.identicalTree) {
      body.appendChild(el("div", {
        className: "diff-identical-banner",
        text: "Identical snapshots (Base and Target have the same tree).",
      }));
      return;
    }

    const groups = [
      { key: "added", label: "Added (+)", cls: "is-added", items: diff.items.added },
      { key: "modified", label: "Modified (~)", cls: "is-modified", items: diff.items.modified },
      { key: "removed", label: "Removed (-)", cls: "is-removed", items: diff.items.removed },
    ];
    for (const grp of groups) {
      if (!grp.items.length) continue;
      const ul = el("ul", { className: "diff-change-list" });
      for (const item of grp.items) {
        const prefix = grp.key === "added" ? "+" : grp.key === "modified" ? "~" : "-";
        const modShort = item.kind !== "module" && item.module ? String(item.module).split(".").pop() : "";
        const btn = el("button", {
          type: "button",
          className: `diff-change-item ${grp.cls}`,
          title: `${prefix} ${item.kind}: ${item.id}`,
          onClick: () => {
            selectEntity({
              kind: item.kind,
              id: item.id,
              name: item.name,
              module: item.module,
              context: item.context,
              data: item.data,
            });
            if (state.activeTab === "panel-graph" && cyInstance && !cyInstance.destroyed()) {
              const node = cyInstance.getElementById(item.id);
              if (node && node.length > 0) {
                cyInstance.animate({ center: { eles: node } }, { duration: 220 });
              }
            }
          },
        },
        el("span", { text: `${prefix} ${item.name}` }),
        el("span", { className: "diff-change-item-sub", text: modShort ? `${item.kind} · ${modShort}` : item.kind }));
        ul.appendChild(el("li", {}, btn));
      }
      body.appendChild(el("div", { className: "diff-change-group" },
        el("h4", { className: "diff-change-group-title", text: `${grp.label} · ${grp.items.length}` }),
        ul
      ));
    }
  }

  function renderRulesStatusPills(commit) {
    const summary = getRuleEvaluationSummary(commit);
    ["rules-status-pill", "dsm-rules-status-pill"].forEach((id) => {
      const pill = document.getElementById(id);
      if (!pill) return;
      pill.textContent = summary.pillText;
      pill.className = summary.pillClass;
      pill.removeAttribute("title");
      pill.dataset.hoverDetail = summary.hasRules
        ? `Architecture rules from: ${summary.sources.join(", ") || "declared config"}`
        : "No .atl-rules.json or pyproject.toml Import Linter contracts declared";
    });
  }

  function renderAll() {
    renderTimeBar();
    renderIncludeGeneratedToggle();
    renderShowStubsLabel(getActiveCommit());
    renderRulesStatusPills(getActiveCommit());
    renderLensNoticeBanner();
    renderDiffDrawer();
    applyProvisionalMetricHeadings();
    if (state.lens === "adr") populateAdrSelect();
    renderUniversalLegend(document.getElementById("universal-legend-bar"), state.activeTab, getActiveCommit());
    renderActivePanel();
    renderInspector();
    syncAtlasHashState();
    pushNavHistory(false);
  }

  function applyProvisionalMetricHeadings() {
    const suffix = formatProvisionalHistoricalSuffix(payload);
    const headingSpecs = [
      ["hotspot-heading", "Hotspots & Operational Dormancy Map"],
      ["evolution-heading", "Evolution Across Commits"],
      ["lineage-heading", "Symbol Lineage Ledger"],
    ];
    for (const [id, baseText] of headingSpecs) {
      const node = document.getElementById(id);
      if (!node) continue;
      node.textContent = suffix ? `${baseText} · ${suffix}` : baseText;
      if (suffix) node.title = `${baseText} (${suffix})`;
      else node.removeAttribute("title");
    }
  }

  function renderActivePanel() {
    renderUniversalLegend(document.getElementById("universal-legend-bar"), state.activeTab, getActiveCommit());
    if (state.activeTab === "panel-graph") renderBlueprintGraph();
    else if (state.activeTab === "panel-treemap") renderTreemap();
    else if (state.activeTab === "panel-dsm") renderDSM();
    else if (state.activeTab === "panel-tree") renderTree();
    else if (state.activeTab === "panel-analytics") renderAnalytics();
    else if (state.activeTab === "panel-investigate") renderInvestigateWorkbench();
  }

  function renderTimeBar() {
    const c = getActiveCommit();
    const indices = getActiveBranchIndices();
    const diff = computeDiff(getBaseCommit(), c);
    const atFirst = state.branchPos <= 0;
    const atLatest = state.branchPos >= Math.max(0, indices.length - 1);
    document.getElementById("btn-prev-commit").disabled = atFirst;
    document.getElementById("btn-next-commit").disabled = atLatest;
    const firstBtn = document.getElementById("btn-timeline-first");
    const lastBtn = document.getElementById("btn-timeline-last");
    if (firstBtn) firstBtn.disabled = atFirst;
    if (lastBtn) lastBtn.disabled = atLatest;

    const statusPill = document.getElementById("timeline-playback-status");
    if (statusPill) {
      if (state.timelineWaitMessage) {
        statusPill.textContent = state.timelineWaitMessage;
        statusPill.hidden = false;
      } else {
        statusPill.textContent = "";
        statusPill.hidden = true;
      }
    }

    if (!c) {
      document.getElementById("commit-index-badge").textContent = "Commit 0 of 0";
      document.getElementById("commit-ts").textContent = "";
      document.getElementById("commit-sha").textContent = "";
      const subjEl = document.getElementById("commit-subject");
      subjEl.textContent = "No commits loaded.";
      subjEl.title = "";
      subjEl.classList.remove("is-expanded");
      subjEl.setAttribute("aria-expanded", "false");
      clear(document.getElementById("commit-refs"));
      document.getElementById("commit-delta").textContent = "";
      renderGitGraphTimeline();
      return;
    }
    document.getElementById("commit-index-badge").textContent = `Commit ${state.branchPos + 1} of ${indices.length}`;
    const waveBadge = document.getElementById("commit-wave-badge");
    if (waveBadge) {
      const waveTag = detectCommitWave(c);
      if (waveTag && waveTag !== "M") {
        waveBadge.textContent = waveTag;
        waveBadge.hidden = false;
      } else {
        waveBadge.textContent = "";
        waveBadge.hidden = true;
      }
    }
    const tsEl = document.getElementById("commit-ts");
    tsEl.textContent = formatHumanDate(c.iso_date, c.file_ts);
    tsEl.title = c.iso_date || "";
    const shaEl = document.getElementById("commit-sha");
    shaEl.textContent = c.short_sha || (c.sha || "").slice(0, 7);
    shaEl.title = c.sha || c.short_sha || "";
    const subjEl = document.getElementById("commit-subject");
    subjEl.textContent = c.subject || "";
    subjEl.title = c.subject || "";

    const refsBox = document.getElementById("commit-refs");
    clear(refsBox);
    for (const r of (c.refs || []).slice(0, 4)) {
      refsBox.appendChild(el("button", {
        type: "button",
        className: "pill pill-purple pill-btn",
        title: "Open ADR/SPEC reader",
        text: normalizeDocId(r),
        onClick: () => openDocumentReader(r),
      }));
    }
    const m = c.metrics || {};
    const deltaEl = document.getElementById("commit-delta");
    deltaEl.textContent =
      `Symbols vs parent[0]: +${m.added || 0} added · ~${m.modified || 0} modified · -${m.removed || 0} removed | Snapshot: ${m.total_symbols || 0} symbols · ${m.total_tests || 0} tests`;
    deltaEl.title =
      "Changes relative to commit parent[0] · Active classes, methods, functions, and type aliases in this commit snapshot";
    if (state.mode === "diff") {
      const diffBadge = document.getElementById("diff-summary-badge");
      if (diffBadge) {
        if (diff.sameCommit || diff.identicalTree) {
          diffBadge.className = "pill pill-slate diff-summary-badge";
          diffBadge.textContent = "Delta A → B: +0 added · ~0 modified · -0 removed (identical)";
        } else {
          diffBadge.className = "pill pill-amber diff-summary-badge";
          diffBadge.textContent =
            `Delta A → B: +${diff.symbolCounts.added} added · ~${diff.symbolCounts.modified} modified · -${diff.symbolCounts.removed} removed`;
        }
      }
    }
    renderGitGraphTimeline();
    syncWave26Chrome();
  }

  function selectEntity(entity, options) {
    const opts = options && typeof options === "object" ? options : {};
    state.activeDocId = null;
    state.docReturnState = null;
    state.selectedEdge = null;
    state.showCyclesInInspector = false;
    if (!opts.preserveMulti) {
      clearBlastRadiusIfOutOfScope(entity.id);
      state.selected = entity;
      state.selectedIds = [entity.id];
      if (opts.activateBlast) {
        state.blastRadius = true;
        state.blastScope = { entityId: entity.id, zoomLevel: state.zoomLevel };
      }
    }
    renderScopeControls();
    if (!state.inspectorOpen) toggleInspector(true);
    renderInspector();
    if (state.activeTab === "panel-graph") applyBlastRadiusToCy();
    if (state.activeTab === "panel-tree") renderTree();
    syncQueryTableSelection();
    syncInspectorCompareButton();
    syncAtlasHashState();
    pushNavHistory(false);
    announce(`Selected ${entity.kind} ${entity.name}`);
  }

  function getCycleEdgeKeySet(commit, zoomLevel) {
    const edgeSet = new Set();
    const nodeSet = new Set();
    const cyclesRoot = (commit && commit.edges && commit.edges.cycles) || {};
    const list = zoomLevel === 0
      ? (Array.isArray(cyclesRoot.contexts) ? cyclesRoot.contexts : [])
      : (zoomLevel === 1 ? (Array.isArray(cyclesRoot.modules) ? cyclesRoot.modules : []) : []);
    for (const cyc of list) {
      if (!Array.isArray(cyc) || cyc.length < 2) continue;
      for (let i = 0; i < cyc.length; i++) {
        nodeSet.add(cyc[i]);
        if (i + 1 < cyc.length) {
          edgeSet.add(`${cyc[i]}->${cyc[i + 1]}`);
        }
      }
    }
    return { edgeSet, nodeSet, cycles: list };
  }

  function renderCycleStatusPill(commit) {
    const pill = document.getElementById("cycle-status-pill");
    if (!pill) return;
    const zInfo = getCycleEdgeKeySet(commit, state.zoomLevel);
    if (!zInfo.cycles.length) {
      pill.hidden = true;
      pill.textContent = "";
      return;
    }
    const label = zInfo.cycles.length === 1 ? "1 cycle detected" : `${zInfo.cycles.length} cycles detected`;
    pill.textContent = `⚠ ${label}`;
    pill.removeAttribute("title");
    pill.dataset.hoverDetail = `${label}. Click to inspect detected dependency cycles.`;
    pill.hidden = false;
  }

  function computeUnionBlastRadius(commit, selectedIds, zoomLevel) {
    const selectedSet = new Set(Array.isArray(selectedIds) ? selectedIds : []);
    const edgesObj = (commit && commit.edges) || {};
    const rawEdges = zoomLevel === 0
      ? (edgesObj.context_deps || [])
      : zoomLevel === 1
        ? (edgesObj.module_deps || [])
        : zoomLevel === 2
          ? (edgesObj.class_relations || [])
          : [...(edgesObj.call_edges || []), ...(edgesObj.raise_edges || [])];

    const outgoing = new Map();
    const incoming = new Map();
    const addAdj = (map, from, to) => {
      let arr = map.get(from);
      if (!arr) { arr = []; map.set(from, arr); }
      if (!arr.includes(to)) arr.push(to);
    };
    for (const e of rawEdges) {
      const s = e.source || e[0];
      const t = e.target || e[1];
      if (!s || !t || s === t) continue;
      addAdj(outgoing, s, t);
      addAdj(incoming, t, s);
    }

    const bfs = (startId, adj) => {
      const visited = new Map();
      const queue = [{ id: startId, dist: 0, path: [startId] }];
      visited.set(startId, { dist: 0, path: [startId] });
      while (queue.length > 0) {
        const cur = queue.shift();
        const neighbors = adj.get(cur.id) || [];
        for (const nxt of neighbors) {
          if (visited.has(nxt)) continue;
          const nextPath = cur.path.concat(nxt);
          visited.set(nxt, { dist: cur.dist + 1, path: nextPath });
          queue.push({ id: nxt, dist: cur.dist + 1, path: nextPath });
        }
      }
      visited.delete(startId);
      return visited;
    };

    const upstreamMap = new Map();
    const downstreamMap = new Map();
    const internalSelectedCycles = [];
    const seenCycleKeys = new Set();

    for (const sid of selectedSet) {
      const up = bfs(sid, incoming);
      for (const [nid, info] of up.entries()) {
        if (selectedSet.has(nid)) continue;
        const existing = upstreamMap.get(nid);
        if (!existing) {
          upstreamMap.set(nid, { minDist: info.dist, paths: [info.path], hitBy: new Set([sid]) });
        } else {
          if (info.dist < existing.minDist) existing.minDist = info.dist;
          existing.paths.push(info.path);
          existing.hitBy.add(sid);
        }
      }

      const down = bfs(sid, outgoing);
      for (const [nid, info] of down.entries()) {
        if (selectedSet.has(nid)) {
          const rev = bfs(nid, outgoing);
          if (rev.has(sid)) {
            const ckey = [sid, nid].sort().join("<->");
            if (!seenCycleKeys.has(ckey)) {
              seenCycleKeys.add(ckey);
              internalSelectedCycles.push(info.path.concat(rev.get(sid).path.slice(1)));
            }
          }
          continue;
        }
        const existing = downstreamMap.get(nid);
        if (!existing) {
          downstreamMap.set(nid, { minDist: info.dist, paths: [info.path], hitBy: new Set([sid]) });
        } else {
          if (info.dist < existing.minDist) existing.minDist = info.dist;
          existing.paths.push(info.path);
          existing.hitBy.add(sid);
        }
      }
    }

    const bothIds = new Set();
    const sharedIds = new Set();
    let directUp = 0;
    let transitiveUp = 0;
    for (const [nid, info] of upstreamMap.entries()) {
      if (info.minDist === 1) directUp += 1;
      else transitiveUp += 1;
      if (info.hitBy.size >= 2) sharedIds.add(nid);
      if (downstreamMap.has(nid)) bothIds.add(nid);
    }

    let directDown = 0;
    let transitiveDown = 0;
    for (const [nid, info] of downstreamMap.entries()) {
      if (info.minDist === 1) directDown += 1;
      else transitiveDown += 1;
      if (info.hitBy.size >= 2) sharedIds.add(nid);
    }

    return {
      selectedSet,
      upstreamMap,
      downstreamMap,
      bothIds,
      sharedIds,
      internalSelectedCycles,
      directUp,
      transitiveUp,
      directDown,
      transitiveDown,
      totalUp: upstreamMap.size,
      totalDown: downstreamMap.size,
    };
  }

  // ── Tab 1: Blueprint Graph (Cytoscape.js + ELK.js) ──────────────────────────
  function renderScopeControls() {
    const commit = getActiveCommit();
    const ctxSel = document.getElementById("scope-context-select");
    const modSel = document.getElementById("scope-module-select");
    const clsSel = document.getElementById("scope-class-select");
    const modSep = document.getElementById("scope-mod-sep");
    const clsSep = document.getElementById("scope-cls-sep");
    const pill = document.getElementById("scope-status-pill");
    const z1Controls = document.getElementById("z1-controls");
    const z1DepSel = document.getElementById("z1-dep-filter");

    if (z1Controls) z1Controls.hidden = state.zoomLevel !== 1;
    if (z1DepSel) z1DepSel.value = state.z1DepFilter || "all";

    if (!ctxSel || !commit) return;
    const ctxs = getEffectiveContexts(commit);
    const selfView = isSelfViewPayload(payload);
    clear(ctxSel);
    ctxSel.appendChild(el("option", { value: "", text: `All contexts (${ctxs.length})` }));
    for (const c of ctxs) {
      const displayName = selfView && (c.name || c.id) === "atl" ? "atl (root pkg)" : (c.name || c.id);
      ctxSel.appendChild(el("option", {
        value: c.id,
        text: `${displayName} (${c.files || 0} mod)`,
      }));
    }
    ctxSel.value = state.scope.context || "";

    const showMod = Boolean(state.scope.context) || state.zoomLevel >= 2;
    if (modSel && modSep) {
      modSel.hidden = !showMod;
      modSep.hidden = !showMod;
      if (showMod) {
        let mods = getVisibleModules(commit);
        if (state.scope.context) {
          mods = mods.filter((m) => normCtx(m.context) === normCtx(state.scope.context));
        }
        clear(modSel);
        const ctxLabel = state.scope.context ? normCtx(state.scope.context) : "all contexts";
        modSel.appendChild(el("option", { value: "", text: `All modules in ${ctxLabel}` }));
        for (const m of mods) {
          modSel.appendChild(el("option", {
            value: m.id,
            text: m.short_name || m.module_name || m.id,
          }));
        }
        modSel.value = state.scope.module || "";
      }
    }

    const activeMod = state.scope.module
      ? getVisibleModules(commit).find((m) => m.id === state.scope.module)
      : null;
    const modClasses = activeMod && Array.isArray(activeMod.classes) ? activeMod.classes : [];
    const showCls = Boolean(state.scope.module) && modClasses.length > 0;
    if (clsSel && clsSep) {
      clsSel.hidden = !showCls;
      clsSep.hidden = !showCls;
      if (showCls) {
        clear(clsSel);
        clsSel.appendChild(el("option", { value: "", text: `All classes (${modClasses.length})` }));
        for (const cls of modClasses) {
          clsSel.appendChild(el("option", { value: cls.name, text: cls.name }));
        }
        clsSel.value = state.scope.cls || "";
      }
    }

    if (pill) {
      const zNames = ["Z0 Territories", "Z1 Modules", "Z2 Types", "Z3 Calls"];
      const zLabel = zNames[state.zoomLevel] || `Z${state.zoomLevel}`;
      const scopePart = state.scope.cls
        ? state.scope.cls
        : state.scope.module
          ? state.scope.module.split(".").pop()
          : state.scope.context
            ? normCtx(state.scope.context)
            : "All";
      const selCount = state.selectedIds.length;
      if (state.zoomLevel === 3 && state.activeTab === "panel-graph" && commit) {
        let mods = getVisibleModules(commit).filter((m) => state.showStubs || m.is_populated);
        if (state.scope.module) mods = mods.filter((m) => m.id === state.scope.module);
        else if (state.scope.context) mods = mods.filter((m) => normCtx(m.context) === normCtx(state.scope.context));
        let totalCallables = 0;
        for (const m of mods) {
          for (const cls of m.classes || []) {
            if (state.scope.cls && cls.name !== state.scope.cls) continue;
            totalCallables += (cls.methods || []).length;
          }
          if (!state.scope.cls) totalCallables += (m.functions || []).length;
        }
        const plottedCount = cyInstance && !cyInstance.destroyed()
          ? cyInstance.nodes("[!isGroup][!isDenseMore]").length
          : Math.min(36, totalCallables);
        pill.textContent = `Calls: ${plottedCount} / ${totalCallables} plotted · ${scopePart}`;
        return;
      }
      const selPart = selCount > 1
        ? `Sel: ${selCount} boxes`
        : state.selected
          ? `Sel: ${trunc(state.selected.name || state.selected.id, 18)}`
          : state.selectedEdge
            ? "Sel: edge"
            : "Sel: none";
      pill.textContent = `Scope: ${scopePart} · ${selPart} · ${zLabel}`;
    }
    renderCycleStatusPill(commit);
  }

  function renderGraphBreadcrumb() {
    renderScopeControls();
  }

  function buildCytoscapeElements(commit, diff) {
    const elements = [];
    const nodeIds = new Set();
    const parentsAdded = new Set();

    const addParent = (id, label) => {
      if (parentsAdded.has(id)) return;
      parentsAdded.add(id);
      elements.push({ group: "nodes", data: { id, label: label.toUpperCase(), isGroup: true } });
    };

    const modDeps = (commit.edges && commit.edges.module_deps) || [];
    const depsCountMap = computeModuleDependentsMap(commit);
    const activeRules = getActiveHotspotRules();
    const attFilter = state.attentionFilter || "all";

    const addNode = (id, parent, label, width, height, style, entity, extra) => {
      nodeIds.add(id);
      let finalLabel = label;
      let attDimmed = false;
      if (entity && entity.kind === "module" && entity.data && attFilter !== "all") {
        const cls = classifyModuleHotspotDormancy(
          entity.data,
          commit,
          depsCountMap.get(entity.data.id) || 0,
          activeRules
        );
        if (cls.badge) finalLabel = `${cls.badge} ${finalLabel}`;
        if (!moduleMatchesAttentionFilter(cls, attFilter)) attDimmed = true;
      } else if (entity && entity.kind === "module" && entity.data && state.lens === "hotspots") {
        const cls = classifyModuleHotspotDormancy(
          entity.data,
          commit,
          depsCountMap.get(entity.data.id) || 0,
          activeRules
        );
        if (cls.badge) finalLabel = `${cls.badge} ${finalLabel}`;
      }
      const activeSizeScale = getActiveGraphSizeScale(commit);
      const sizeEntry = activeSizeScale.metric !== "uniform" ? activeSizeScale.valuesById.get(id) : null;
      let nodeW = width;
      let nodeH = height;
      let nodeBorderStyle = style.style || style.borderStyle || "solid";
      let nodeBorderWidth = style.borderWidth || 1.6;
      let nodeStroke = style.stroke;
      if ((state.lens === "effects" || state.lens === "config" || state.lens === "persistence" || state.lens === "errors" || state.lens === "concurrency" || state.lens === "ownership" || state.lens === "runtime") && style && style.icon) {
        const catPart = state.lens === "effects" && style.categoryIconsText ? ` ${style.categoryIconsText}` : "";
        finalLabel = `${style.icon}${catPart} ${finalLabel}`;
      }
      let sizeUnavailable = false;
      let nodeClasses = "";
      if (sizeEntry) {
        nodeW = sizeEntry.width;
        nodeH = sizeEntry.height;
        if (sizeEntry.unavailable) {
          sizeUnavailable = true;
          nodeBorderStyle = "dashed";
          nodeStroke = "#94a3b8";
          nodeClasses = "metric-unavailable";
          finalLabel = `${finalLabel}\n${activeSizeScale.label}: N/A`;
        } else if (sizeEntry.value !== null) {
          finalLabel = `${finalLabel}\n${activeSizeScale.label}: ${sizeEntry.value}${activeSizeScale.unit ? " " + activeSizeScale.unit : ""}`;
        }
      }
      elements.push({
        group: "nodes",
        classes: nodeClasses,
        data: Object.assign({
          id,
          parent: parent || undefined,
          label: finalLabel,
          origLabel: finalLabel,
          w: nodeW,
          h: nodeH,
          fill: style.fill,
          stroke: nodeStroke,
          textColor: style.text,
          borderStyle: nodeBorderStyle,
          borderWidth: nodeBorderWidth,
          sizeMetric: activeSizeScale.metric,
          sizeLabel: activeSizeScale.label,
          sizeUnit: activeSizeScale.unit,
          sizeValue: sizeEntry ? sizeEntry.value : null,
          sizeUnavailable,
          entity,
          attentionDimmed: attDimmed,
        }, extra || {}),
      });
    };

    const cycleInfo = getCycleEdgeKeySet(commit, state.zoomLevel);

    if (state.zoomLevel === 0) {
      const ctxs = getEffectiveContexts(commit).filter((c) => state.showStubs || (c.populated_files || 0) > 0);
      const selfView = isSelfViewPayload(payload);
      for (const c of ctxs) {
        const pid = `zone:${c.zone || "Architecture"}`;
        addParent(pid, c.zone || "Architecture");
        const rawCtxName = c.name || c.id;
        const displayCtxName = selfView && rawCtxName === "atl" ? "atl (root pkg)" : rawCtxName;
        const docSummary = c.doc && c.doc.summary && c.doc.status !== "undeclared"
          ? trunc(c.doc.summary, 42)
          : "No description declared";
        const ctxModNames = getVisibleModules(commit)
          .filter((m) => normCtx(m.context) === normCtx(c.id))
          .map((m) => String(m.short_name || m.module_name || m.id).split(".").pop());
        const invPreview = ctxModNames.slice(0, 3).join(", ");
        const invOverflow = ctxModNames.length > 3 ? ` +${ctxModNames.length - 3} more` : "";
        const invLine = ctxModNames.length ? `\nModules: ${invPreview}${invOverflow}` : "";
        let label = `${displayCtxName}\n${docSummary}\n${c.populated_files || 0}/${c.files || 0} files · ${c.loc || 0} LOC${invLine}`;
        let nodeStyle = lensStyle(c, "context", commit, diff);
        if (state.lens === "persistence" || state.lens === "errors" || state.lens === "concurrency") {
          const ctxMods = getVisibleModules(commit).filter((m) => normCtx(m.context) === normCtx(c.id));
          let markerLabel = "";
          let scopeObj = null;
          if (state.lens === "persistence") {
            const pInfo = collectPersistenceMapSummary(commit);
            scopeObj = pInfo.analysisScope;
            const ctxStoreCount = pInfo.stores.filter((st) => st && Array.isArray(st.contexts) && st.contexts.includes(c.id)).length;
            markerLabel = `${ctxStoreCount} stores`;
          } else if (state.lens === "errors") {
            const eInfo = collectErrorsMapSummary(commit);
            scopeObj = eInfo.analysisScope;
            const rCount = ctxMods.reduce((acc, m) => acc + Number((m.error_summary && (m.error_summary.raises_count ?? m.error_summary.raise_count)) || 0), 0);
            markerLabel = `${rCount} raises`;
          } else {
            const cInfo = collectConcurrencyMapSummary(commit);
            scopeObj = cInfo.analysisScope;
            const mCount = ctxMods.filter((m) => m.concurrency_summary && (m.concurrency_summary.has_async || m.concurrency_summary.has_threads || m.concurrency_summary.has_processes || m.concurrency_summary.has_locks || m.concurrency_summary.has_shared_mutable_state)).length;
            markerLabel = `${mCount} concurrent mods`;
          }
          const aMod = scopeObj ? scopeObj.analyzed_modules : ctxMods.length;
          const tMod = scopeObj ? scopeObj.total_modules : ctxMods.length;
          const natLvl = scopeObj ? scopeObj.natural_level : "Z1/Z3";
          label = `${displayCtxName}\n${markerLabel} · ${aMod}/${tMod} modules analyzed\nNatural level: ${natLvl}`;
          nodeStyle = {
            fill: "#f8fafc",
            stroke: nodeStyle.stroke || "#64748b",
            text: "#1e293b",
            style: "dashed",
            borderWidth: 1.8,
            icon: nodeStyle.icon,
          };
        }
        const isCycleNode = cycleInfo.nodeSet.has(c.id);
        addNode(
          c.id,
          pid,
          isCycleNode ? `[CYCLE] ${label}` : label,
          245,
          78,
          nodeStyle,
          { kind: "context", id: c.id, name: displayCtxName, context: c.id, data: c },
          { isCycle: isCycleNode }
        );
      }
      const ruleEval = getRuleEvaluationSummary(commit);
      for (const e of ((commit.edges && commit.edges.context_deps) || [])) {
        const s = e.source || e[0];
        const t = e.target || e[1];
        if (!nodeIds.has(s) || !nodeIds.has(t) || s === t) continue;
        const edgeKey = `${s}->${t}`;
        const added = diff.addedContextEdges.has(edgeKey);
        const isCycleEdge = cycleInfo.edgeSet.has(edgeKey);
        const ruleCls = getRuleClassificationForEdge(edgeKey, ruleEval);
        const isViolation = ruleCls.state === "forbidden";
        const baseLabel = e.label || (e.weight ? `${e.weight} imp` : "");
        const labelParts = [];
        if (isViolation) labelParts.push("[VIOLATION]");
        if (isCycleEdge) labelParts.push("CYCLE");
        if (baseLabel) labelParts.push(baseLabel);
        elements.push({
          group: "edges",
          classes: isViolation ? "violation-edge" : "",
          data: {
            id: `e:${edgeKey}`,
            source: s,
            target: t,
            label: labelParts.join(" · "),
            color: isViolation ? "#be123c" : (isCycleEdge ? "#dc2626" : (added ? "#22c55e" : "#64748b")),
            edgeStyle: "solid",
            edgeKind: "context",
            weight: e.weight || (Array.isArray(e.evidences) ? e.evidences.length : 1),
            modulePairs: e.module_pairs || 0,
            evidences: Array.isArray(e.evidences) ? e.evidences : [],
            isCycle: isCycleEdge,
            ruleState: ruleCls.state,
            ruleName: ruleCls.ruleName,
            ruleSource: ruleCls.ruleSource,
          },
        });
      }

      // Overlay summarized direct production external packages when toggle is enabled.
      if (state.showExternalBoundary && commit.external_deps && Array.isArray(commit.external_deps.packages)) {
        const directProd = commit.external_deps.packages.filter((p) => {
          if (!p || !p.name) return false;
          const isDirect = p.direct === true || p.is_direct === true || p.relation === "direct";
          const scope = String(p.scope || "").toLowerCase();
          return isDirect && scope === "production";
        });
        if (directProd.length) {
          const extParentId = "zone:external-boundary";
          addParent(extParentId, "External Boundary (Direct Production)");
          const modById = new Map((commit.modules || []).map((m) => [m.id, m]));
          const seenExtEdges = new Set();
          for (const pkg of directProd) {
            const pkgName = String(pkg.name);
            const extId = `ext:${pkgName}`;
            const ver = String(pkg.resolved_version || pkg.version || "");
            const label = ver ? `${pkgName}\n${ver}` : pkgName;
            addNode(
              extId,
              extParentId,
              label,
              180,
              52,
              { fill: "#f0fdfa", stroke: "#0d9488", text: "#115e59", borderStyle: "dashed", borderWidth: 2 },
              { kind: "external_package", id: extId, name: pkgName, data: pkg },
              { isExternalBoundary: true }
            );
            const consumers = Array.isArray(pkg.consumers) ? pkg.consumers : [];
            for (const c of consumers) {
              const modId = typeof c === "string" ? c : String(c.module || c.path || "");
              const modRec = modById.get(modId);
              const ctxId = modRec ? modRec.context : "";
              if (!ctxId || !nodeIds.has(ctxId)) continue;
              const ek = `${ctxId}->${extId}`;
              if (seenExtEdges.has(ek)) continue;
              seenExtEdges.add(ek);
              elements.push({
                group: "edges",
                data: {
                  id: `e:${ek}`,
                  source: ctxId,
                  target: extId,
                  label: "ext",
                  color: "#0d9488",
                  edgeStyle: "dashed",
                  edgeKind: "external",
                  weight: 1,
                  evidences: [],
                },
              });
            }
          }
        }
      }
      for (const m of ruleEval.missingExpected) {
        const s = m.source;
        const t = m.target;
        if (!s || !t || !nodeIds.has(s) || !nodeIds.has(t) || s === t) continue;
        const edgeKey = `${s}->${t}`;
        elements.push({
          group: "edges",
          classes: "missing-edge",
          data: {
            id: `e:missing:${edgeKey}`,
            source: s,
            target: t,
            label: "[MISSING]",
            color: "#7c3aed",
            edgeStyle: "dotted",
            edgeKind: "context",
            weight: 0,
            modulePairs: 0,
            evidences: [],
            isCycle: false,
            ruleState: "expected_missing",
            ruleName: m.rule_name || m.rule || "",
            ruleSource: m.rule_source || "",
          },
        });
      }
    } else if (state.zoomLevel === 1) {
      let mods = getVisibleModules(commit).filter((m) => state.showStubs || m.is_populated);
      if (state.scope.context) mods = mods.filter((m) => normCtx(m.context) === normCtx(state.scope.context));

      const modsByCtx = new Map();
      const baseNameCounts = new Map();
      for (const m of mods) {
        const ck = normCtx(m.context || "root");
        if (!modsByCtx.has(ck)) modsByCtx.set(ck, []);
        modsByCtx.get(ck).push(m);
        const base = String(m.short_name || m.module_name || "").split(".").pop();
        baseNameCounts.set(base, (baseNameCounts.get(base) || 0) + 1);
      }

      const rawModDeps = (commit.edges && commit.edges.module_deps) || [];
      const modCtxMap = new Map(mods.map((m) => [m.id, normCtx(m.context || "root")]));
      const ctxInOut = new Map();
      for (const ck of modsByCtx.keys()) ctxInOut.set(ck, { inCount: 0, outCount: 0 });
      for (const e of rawModDeps) {
        const sCtx = modCtxMap.get(e.source || e[0]);
        const tCtx = modCtxMap.get(e.target || e[1]);
        if (sCtx && tCtx && sCtx !== tCtx) {
          if (ctxInOut.has(sCtx)) ctxInOut.get(sCtx).outCount += 1;
          if (ctxInOut.has(tCtx)) ctxInOut.get(tCtx).inCount += 1;
        }
      }

      const effCtxByName = new Map(getEffectiveContexts(commit).map((c) => [normCtx(c.id), c]));
      const modToNodeId = new Map();
      for (const [ck, ctxMods] of modsByCtx.entries()) {
        const ctxObj = effCtxByName.get(ck);
        const pop = ctxMods.filter((m) => m.is_populated).length;
        const tot = ctxMods.length;
        const loc = ctxMods.reduce((acc, m) => acc + Number(m.loc || 0), 0);
        const io = ctxInOut.get(ck) || { inCount: 0, outCount: 0 };

        if (state.collapsedZ1Contexts.has(ck)) {
          const sumId = `ctx-summary:${ck}`;
          const label = `${ck}\n${pop}/${tot} files · ${loc} LOC\n${io.inCount} in / ${io.outCount} out · click to expand`;
          addNode(
            sumId,
            null,
            label,
            240,
            72,
            PALETTE.slate,
            null,
            { isCtxSummary: true, ctxKey: ck }
          );
          for (const m of ctxMods) modToNodeId.set(m.id, sumId);
        } else {
          const pid = `ctx:${ck}`;
          const headerLabel = `${ck} · ${pop}/${tot} files · ${loc} LOC (${io.inCount} in / ${io.outCount} out)`;
          addParent(pid, headerLabel);
          elements[elements.length - 1].data.origLabel = headerLabel.toUpperCase();
          elements[elements.length - 1].data.ctxKey = ck;
          for (const m of ctxMods) {
            const ccInfo = formatModuleCC(m);
            const rawShort = m.short_name || m.module_name || m.id;
            const base = String(rawShort).split(".").pop();
            const isHomonym = (baseNameCounts.get(base) || 0) > 1;
            const titleLine = isHomonym
              ? `${ck} · ${m.layer || "module"}\n${base}`
              : rawShort;
            const isCycleNode = cycleInfo.nodeSet.has(m.id);
            const rawTypes = (m.classes || []).map((cl) => cl.name).concat((m.functions || []).map((fn) => `${fn.name}()`));
            const invPreview = rawTypes.slice(0, 2).join(", ");
            const invOverflow = rawTypes.length > 2 ? ` +${rawTypes.length - 2} more` : "";
            const invLine = rawTypes.length ? `\n${invPreview}${invOverflow}` : "";
            const label = `${titleLine}\n${m.loc || 0} LOC · ${ccInfo.maxText}${invLine}`;
            addNode(
              m.id,
              pid,
              isCycleNode ? `[CYCLE] ${label}` : label,
              isHomonym ? 210 : 195,
              isHomonym ? 68 : 58,
              lensStyle(m, "module", commit, diff),
              { kind: "module", id: m.id, name: rawShort, module: m.id, context: m.context, data: m },
              { isCycle: isCycleNode, ctxKey: ck }
            );
            modToNodeId.set(m.id, m.id);
          }
        }
      }

      const depFilter = state.z1DepFilter || "all";
      const ruleEvalZ1 = getRuleEvaluationSummary(commit);
      const seenAgg = new Set();
      const runtimeOverlayZ1 = state.lens === "runtime" ? getActiveRuntimeOverlay(commit) : null;
      const runtimeEdgeStatusMap = new Map();
      if (runtimeOverlayZ1 && runtimeOverlayZ1.available) {
        for (const re of runtimeOverlayZ1.edges) {
          if (!re) continue;
          runtimeEdgeStatusMap.set(`${re.source}->${re.target}`, re);
        }
      }
      for (const e of rawModDeps) {
        const rawS = e.source || e[0];
        const rawT = e.target || e[1];
        const s = modToNodeId.get(rawS);
        const t = modToNodeId.get(rawT);
        if (!s || !t || s === t) continue;
        const sCtx = modCtxMap.get(rawS);
        const tCtx = modCtxMap.get(rawT);
        const isInternal = sCtx === tCtx;
        const rawKey = `${rawS}->${rawT}`;
        const isCycleEdge = cycleInfo.edgeSet.has(rawKey);
        if (depFilter === "internal" && !isInternal) continue;
        if (depFilter === "cross" && isInternal) continue;
        if (depFilter === "cycles" && !isCycleEdge) continue;
        const displayKey = `${s}->${t}`;
        if (seenAgg.has(displayKey)) continue;
        seenAgg.add(displayKey);
        const added = diff.addedModuleEdges.has(rawKey);
        const ruleCls = getRuleClassificationForEdge(rawKey, ruleEvalZ1);
        const isViolation = ruleCls.state === "forbidden";
        const w = e.weight || (Array.isArray(e.evidences) ? e.evidences.length : 1);
        const baseLabel = e.label || (w > 1 ? `${w}` : "");
        const labelParts = [];
        let edgeColor = isViolation ? "#be123c" : (isCycleEdge ? "#dc2626" : (added ? "#22c55e" : (isInternal ? "#94a3b8" : "#3b82f6")));
        let edgeStyle = isViolation ? "solid" : (isCycleEdge ? "solid" : (isInternal ? "dashed" : "solid"));
        if (runtimeOverlayZ1 && runtimeOverlayZ1.available) {
          const rtEdge = runtimeEdgeStatusMap.get(rawKey);
          const rtStatus = rtEdge ? rtEdge.status : "static_only_unobserved";
          if (rtStatus === "static_and_observed") {
            labelParts.push("[OBS]");
            edgeColor = "#059669";
            edgeStyle = "solid";
          } else {
            labelParts.push("[UNOBS]");
            edgeColor = "#64748b";
            edgeStyle = "dashed";
          }
        }
        if (isViolation) labelParts.push("[VIOLATION]");
        if (isCycleEdge) labelParts.push("CYCLE");
        if (baseLabel) labelParts.push(baseLabel);
        elements.push({
          group: "edges",
          classes: isViolation ? "violation-edge" : "",
          data: {
            id: `e:${displayKey}`,
            source: s,
            target: t,
            label: labelParts.join(" · "),
            color: edgeColor,
            edgeStyle,
            edgeKind: "module",
            isInternal,
            weight: w,
            evidences: Array.isArray(e.evidences) ? e.evidences : [],
            isCycle: isCycleEdge,
            ruleState: ruleCls.state,
            ruleName: ruleCls.ruleName,
            ruleSource: ruleCls.ruleSource,
          },
        });
      }
      if (runtimeOverlayZ1 && runtimeOverlayZ1.available) {
        for (const re of runtimeOverlayZ1.edges) {
          if (!re || re.status !== "observed_only_unmatched") continue;
          const s = modToNodeId.get(re.source);
          const t = modToNodeId.get(re.target);
          if (!s || !t || s === t) continue;
          const displayKey = `${s}->${t}`;
          if (seenAgg.has(`rt:${displayKey}`)) continue;
          seenAgg.add(`rt:${displayKey}`);
          elements.push({
            group: "edges",
            data: {
              id: `e:rt:${displayKey}`,
              source: s,
              target: t,
              label: `[DYN-OBS] · ${re.observed_count || 1}`,
              color: "#d97706",
              edgeStyle: "solid",
              edgeKind: "runtime",
              weight: re.observed_count || 1,
              evidences: [],
              isCycle: false,
            },
          });
        }
      }
      for (const m of ruleEvalZ1.missingExpected) {
        const s = modToNodeId.get(m.source);
        const t = modToNodeId.get(m.target);
        if (!s || !t || s === t) continue;
        elements.push({
          group: "edges",
          classes: "missing-edge",
          data: {
            id: `e:missing:${s}->${t}`,
            source: s,
            target: t,
            label: "[MISSING]",
            color: "#7c3aed",
            edgeStyle: "dotted",
            edgeKind: "module",
            weight: 0,
            evidences: [],
            isCycle: false,
            ruleState: "expected_missing",
            ruleName: m.rule_name || m.rule || "",
            ruleSource: m.rule_source || "",
          },
        });
      }

      // Overlay summarized direct production external packages in Z1 when enabled.
      if (state.showExternalBoundary && commit.external_deps && Array.isArray(commit.external_deps.packages)) {
        const directProd = commit.external_deps.packages.filter((p) => {
          if (!p || !p.name) return false;
          const isDirect = p.direct === true || p.is_direct === true || p.relation === "direct";
          const scope = String(p.scope || "").toLowerCase();
          return isDirect && scope === "production";
        });
        if (directProd.length) {
          const extParentId = "zone:external-boundary";
          addParent(extParentId, "External Boundary (Direct Production)");
          const seenExtEdges = new Set();
          for (const pkg of directProd) {
            const pkgName = String(pkg.name);
            const extId = `ext:${pkgName}`;
            const ver = String(pkg.resolved_version || pkg.version || "");
            const label = ver ? `${pkgName}\n${ver}` : pkgName;
            addNode(
              extId,
              extParentId,
              label,
              180,
              52,
              { fill: "#f0fdfa", stroke: "#0d9488", text: "#115e59", borderStyle: "dashed", borderWidth: 2 },
              { kind: "external_package", id: extId, name: pkgName, data: pkg },
              { isExternalBoundary: true }
            );
            const consumers = Array.isArray(pkg.consumers) ? pkg.consumers : [];
            for (const c of consumers) {
              const rawMod = typeof c === "string" ? c : String(c.module || c.path || "");
              const s = modToNodeId.get(rawMod);
              if (!s) continue;
              const ek = `${s}->${extId}`;
              if (seenExtEdges.has(ek)) continue;
              seenExtEdges.add(ek);
              elements.push({
                group: "edges",
                data: {
                  id: `e:${ek}`,
                  source: s,
                  target: extId,
                  label: "ext",
                  color: "#0d9488",
                  edgeStyle: "dashed",
                  edgeKind: "external",
                  weight: 1,
                  evidences: [],
                },
              });
            }
          }
        }
      }
    } else if (state.zoomLevel === 2) {
      let mods = getVisibleModules(commit).filter((m) => state.showStubs || m.is_populated);
      if (state.scope.module) mods = mods.filter((m) => m.id === state.scope.module);
      else if (state.scope.context) mods = mods.filter((m) => normCtx(m.context) === normCtx(state.scope.context));
      const allClasses = [];
      for (const m of mods) {
        for (const cls of m.classes || []) allClasses.push({ mod: m, cls });
      }
      const denseKey = `z2:${state.scope.context || "*"}:${state.scope.module || "*"}`;
      const maxLeaves = 36;
      const shouldGroup = allClasses.length > maxLeaves && !state.expandedDenseGroups.has(denseKey);
      const visibleEntries = shouldGroup ? allClasses.slice(0, maxLeaves) : allClasses;
      const cfgSummaryZ2 = collectConfigMapSummary(commit);
      const settingsByKey = new Map();
      for (const sc of cfgSummaryZ2.settingsClasses) {
        if (!sc || typeof sc !== "object") continue;
        const cName = String(sc.class_name || sc.name || "");
        const cMod = String(sc.module || "");
        if (cName) settingsByKey.set(`${cMod}::${cName}`, sc);
      }
      for (const { mod: m, cls } of visibleEntries) {
        const pid = `mod:${m.id}`;
        addParent(pid, m.short_name || m.module_name);
        const scMeta = settingsByKey.get(`${m.module_name || m.id}::${cls.name}`) || settingsByKey.get(`${m.id}::${cls.name}`) || null;
        const stubTag = scMeta && scMeta.is_stub ? " [definition_stub]" : (scMeta ? " [Settings]" : "");
        const memberNames = (cls.methods || []).map((mt) => mt.name).concat((cls.fields || []).map((fd) => fd.name));
        const memberPreview = memberNames.slice(0, 2).join(", ");
        const memberOverflow = memberNames.length > 2 ? ` +${memberNames.length - 2} more` : "";
        const memberLine = memberNames.length ? `\n${memberPreview}${memberOverflow}` : "";
        const label = `${cls.name}${stubTag}\n${cls.kind || "class"} · ${(cls.fields || []).length}f/${(cls.methods || []).length}m${memberLine}`;
        const z2Style = scMeta && scMeta.is_stub && state.lens === "config"
          ? CONFIG_ROLE_META.definition_stub
          : lensStyle(cls, "class", commit, diff);
        addNode(cls.id, pid, label, 200, 58, z2Style, {
          kind: "class", id: cls.id, name: cls.name, module: m.id, context: m.context, data: cls,
        });
      }
      if (shouldGroup) {
        const hiddenCount = allClasses.length - visibleEntries.length;
        addNode(
          `dense-more:${denseKey}`,
          null,
          `+${hiddenCount} more symbols\n(click to expand)`,
          205,
          56,
          PALETTE.slate,
          null,
          { isDenseMore: true, denseKey }
        );
      }
      for (const e of ((commit.edges && commit.edges.class_relations) || [])) {
        if (!nodeIds.has(e.source) || !nodeIds.has(e.target) || e.source === e.target) continue;
        elements.push({
          group: "edges",
          data: {
            id: `cr:${e.source}->${e.target}:${e.kind || ""}`,
            source: e.source,
            target: e.target,
            label: e.label || e.kind || "",
            color: e.kind === "inherits" ? "#a855f7" : "#64748b",
            edgeStyle: e.kind === "inherits" ? "solid" : "dashed",
            edgeKind: "class",
            evidences: [],
            weight: 1,
          },
        });
      }
    } else {
      let mods = getVisibleModules(commit).filter((m) => state.showStubs || m.is_populated);
      if (state.scope.module) mods = mods.filter((m) => m.id === state.scope.module);
      else if (state.scope.context) mods = mods.filter((m) => normCtx(m.context) === normCtx(state.scope.context));
      const allCallables = [];
      for (const m of mods) {
        for (const cls of m.classes || []) {
          if (state.scope.cls && cls.name !== state.scope.cls) continue;
          for (const meth of cls.methods || []) {
            allCallables.push({
              id: meth.id,
              label: `${cls.name}.${meth.name}\nCC ${meth.complexity || 1} · L${meth.lineno || 0}`,
              width: 210,
              style: lensStyle(meth, "method", commit, diff),
              entity: { kind: "method", id: meth.id, name: meth.name, module: m.id, context: m.context, data: meth },
            });
          }
        }
        if (!state.scope.cls) {
          for (const fn of m.functions || []) {
            allCallables.push({
              id: fn.id,
              label: `${fn.name}()\nCC ${fn.complexity || 1} · L${fn.lineno || 0}`,
              width: 200,
              style: lensStyle(fn, "function", commit, diff),
              entity: { kind: "function", id: fn.id, name: fn.name, module: m.id, context: m.context, data: fn },
            });
          }
        }
      }
      const denseKey = `z3:${state.scope.context || "*"}:${state.scope.module || "*"}:${state.scope.cls || "*"}`;
      const maxLeaves = 36;
      const shouldGroup = allCallables.length > maxLeaves && !state.expandedDenseGroups.has(denseKey);
      const visibleCallables = shouldGroup ? allCallables.slice(0, maxLeaves) : allCallables;
      for (const item of visibleCallables) {
        addNode(item.id, null, item.label, item.width, 54, item.style, item.entity);
      }
      if (shouldGroup) {
        const hiddenCount = allCallables.length - visibleCallables.length;
        addNode(
          `dense-more:${denseKey}`,
          null,
          `+${hiddenCount} more symbols\n(click to expand)`,
          205,
          56,
          PALETTE.slate,
          null,
          { isDenseMore: true, denseKey }
        );
      }
      for (const e of ((commit.edges && commit.edges.call_edges) || [])) {
        const s = e.source || e[0];
        const t = e.target || e[1];
        if (!nodeIds.has(s) || !nodeIds.has(t) || s === t) continue;
        elements.push({ group: "edges", data: { id: `call:${s}->${t}`, source: s, target: t, label: "calls", color: "#3b82f6", edgeStyle: "solid", edgeKind: "call", evidences: [], weight: 1 } });
      }
      for (const e of ((commit.edges && commit.edges.raise_edges) || [])) {
        const s = e.source || e[0];
        const t = e.target || e[1];
        if (!nodeIds.has(s) || !nodeIds.has(t) || s === t) continue;
        elements.push({ group: "edges", data: { id: `raise:${s}->${t}`, source: s, target: t, label: "raises", color: "#f43f5e", edgeStyle: "dashed", edgeKind: "raise", evidences: [], weight: 1 } });
      }
    }
    return elements;
  }

  function ensureCyInstance(container) {
    if (cyInstance && !cyInstance.destroyed()) return cyInstance;
    cyInstance = cyLib({
      container,
      elements: [],
      minZoom: 0.2,
      maxZoom: 3.0,
      style: [
        {
          selector: "node[?isGroup]",
          style: {
            "background-color": "#f1f5f9",
            "background-opacity": 0.72,
            "border-color": "#94a3b8",
            "border-width": 1.4,
            "border-style": "dashed",
            shape: "round-rectangle",
            padding: "24px",
            label: "data(label)",
            "text-valign": "top",
            "text-halign": "left",
            "text-margin-y": -6,
            "text-margin-x": 12,
            "font-size": 10,
            "font-weight": 700,
            color: "#475569",
            "text-background-color": "#ffffff",
            "text-background-opacity": 1,
            "text-background-padding": "4px",
            "text-background-shape": "roundrectangle",
            "text-border-width": 1,
            "text-border-color": "#cbd5e1",
            "text-border-opacity": 1,
          },
        },
        {
          selector: "node[!isGroup]",
          style: {
            shape: "round-rectangle",
            width: "data(w)",
            height: "data(h)",
            "background-color": "data(fill)",
            "border-color": "data(stroke)",
            "border-width": "data(borderWidth)",
            "border-style": "data(borderStyle)",
            label: "data(label)",
            color: "data(textColor)",
            "text-wrap": "wrap",
            "text-valign": "center",
            "text-halign": "center",
            "font-family": "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif",
            "font-size": 11,
            "font-weight": 600,
            "line-height": 1.35,
          },
        },
        {
          selector: "edge",
          style: {
            width: 1.6,
            "line-color": "data(color)",
            "target-arrow-color": "data(color)",
            "target-arrow-shape": "triangle",
            "arrow-scale": 0.9,
            "curve-style": "taxi",
            "taxi-direction": "auto",
            "taxi-turn": 20,
            "line-style": "data(edgeStyle)",
            label: "data(label)",
            "font-size": 9.5,
            color: "#475569",
            "text-background-color": "#ffffff",
            "text-background-opacity": 1,
            "text-background-padding": "3px",
            "text-background-shape": "roundrectangle",
            "text-border-width": 0.8,
            "text-border-color": "#cbd5e1",
            "text-border-opacity": 1,
          },
        },
        {
          selector: ".metric-unavailable",
          style: {
            "border-style": "dashed",
            "border-color": "#94a3b8",
            "border-width": 2,
          },
        },
        {
          selector: ".is-selected",
          style: {
            "border-color": "#0f172a",
            "border-width": 3.5,
          },
        },
        {
          selector: "node[?attentionDimmed]",
          style: {
            opacity: 0.24,
          },
        },
        {
          selector: ".blast-up-direct",
          style: {
            "background-color": "#fef3c7",
            "border-color": "#d97706",
            "border-width": 3.5,
            "border-style": "solid",
          },
        },
        {
          selector: ".blast-up-trans",
          style: {
            "background-color": "#fffbeb",
            "border-color": "#f59e0b",
            "border-width": 2.2,
            "border-style": "dashed",
          },
        },
        {
          selector: ".blast-down-direct",
          style: {
            "background-color": "#ede9fe",
            "border-color": "#6d28d9",
            "border-width": 3.5,
            "border-style": "solid",
          },
        },
        {
          selector: ".blast-down-trans",
          style: {
            "background-color": "#f5f3ff",
            "border-color": "#7c3aed",
            "border-width": 2.2,
            "border-style": "dashed",
          },
        },
        {
          selector: ".blast-both",
          style: {
            "background-color": "#f3e8ff",
            "border-color": "#7c3aed",
            "border-width": 3.5,
            "border-style": "double",
          },
        },
        {
          selector: ".blast-edge-up",
          style: {
            width: 3,
            "line-color": "#d97706",
            "target-arrow-color": "#d97706",
            "z-index": 20,
          },
        },
        {
          selector: ".blast-edge-down",
          style: {
            width: 3,
            "line-color": "#6d28d9",
            "target-arrow-color": "#6d28d9",
            "z-index": 20,
          },
        },
        {
          selector: ".cycle-node",
          style: {
            "border-color": "#dc2626",
            "border-width": 2.6,
          },
        },
        {
          selector: ".cycle-edge",
          style: {
            width: 2.6,
            "line-color": "#dc2626",
            "target-arrow-color": "#dc2626",
          },
        },
        {
          selector: ".violation-edge",
          style: {
            width: 3,
            "line-color": "#be123c",
            "target-arrow-color": "#be123c",
            "line-style": "solid",
          },
        },
        {
          selector: ".missing-edge",
          style: {
            width: 2.2,
            "line-color": "#7c3aed",
            "target-arrow-color": "#7c3aed",
            "line-style": "dotted",
          },
        },
        {
          selector: ".dimmed",
          style: { opacity: 0.14 },
        },
        {
          selector: ".hover-dim",
          style: { opacity: 0.28 },
        },
        {
          selector: ".hover-target",
          style: {
            "border-width": 3,
            "border-color": "#0f172a",
            "z-index": 40,
            opacity: 1,
          },
        },
        {
          selector: ".hover-neighbor",
          style: {
            "border-width": 2.2,
            "border-color": "#334155",
            "z-index": 30,
            opacity: 1,
          },
        },
        {
          selector: ".hover-group-outline",
          style: {
            "border-width": 2.5,
            "border-color": "#0f172a",
            opacity: 1,
          },
        },
        {
          selector: ".hover-edge-in",
          style: {
            width: 2.8,
            "line-color": "#d97706",
            "target-arrow-color": "#d97706",
            "line-style": "dashed",
            "z-index": 35,
            opacity: 0.92,
          },
        },
        {
          selector: ".hover-edge-out",
          style: {
            width: 2.8,
            "line-color": "#6d28d9",
            "target-arrow-color": "#6d28d9",
            "line-style": "dashed",
            "z-index": 35,
            opacity: 0.92,
          },
        },
        {
          selector: ".hover-edge-active",
          style: {
            width: 3.6,
            "line-color": "#0f172a",
            "target-arrow-color": "#0f172a",
            "z-index": 38,
            opacity: 1,
          },
        },
      ],
    });

    buildGraphAdjacencyIndex(cyInstance);

    let toggleBlastTimer = null;
    cyInstance.on("tap", "node[!isGroup]", (ev) => {
      const nodeData = ev.target.data() || {};
      if (nodeData.isCtxSummary && nodeData.ctxKey) {
        state.collapsedZ1Contexts.delete(nodeData.ctxKey);
        renderBlueprintGraph();
        return;
      }
      if (nodeData.isDenseMore && nodeData.denseKey) {
        state.expandedDenseGroups.add(nodeData.denseKey);
        renderBlueprintGraph();
        return;
      }
      const entity = nodeData.entity;
      if (!entity) return;

      if (toggleBlastTimer !== null) {
        window.clearTimeout(toggleBlastTimer);
        toggleBlastTimer = null;
      }

      const isMulti = Boolean(ev.originalEvent && (ev.originalEvent.ctrlKey || ev.originalEvent.metaKey || ev.originalEvent.shiftKey));
      if (isMulti) {
        const idx = state.selectedIds.indexOf(entity.id);
        if (idx >= 0) state.selectedIds.splice(idx, 1);
        else state.selectedIds.push(entity.id);
        state.selectedEdge = null;
        state.activeDocId = null;
        state.showCyclesInInspector = false;
        state.blastRadius = state.selectedIds.length > 0;
        if (state.selectedIds.length > 0) {
          const lastId = state.selectedIds[state.selectedIds.length - 1];
          const lastNode = cyInstance.getElementById(lastId);
          state.selected = (lastNode && lastNode.length && lastNode.data("entity")) || entity;
          state.blastScope = { entityId: lastId, zoomLevel: state.zoomLevel };
        } else {
          state.selected = null;
          state.blastScope = null;
        }
        renderScopeControls();
        if (!state.inspectorOpen) toggleInspector(true);
        renderInspector();
        applyBlastRadiusToCy();
        if (typeof syncAtlasHashState === "function") syncAtlasHashState();
        return;
      }

      // Clicking the single already-selected node clears selection and Blast Radius.
      if (
        !isMulti &&
        state.selected &&
        state.selected.id === entity.id &&
        (!state.selectedIds || state.selectedIds.length <= 1)
      ) {
        clearSelectionAndBlastRadius();
        return;
      }

      state.selectedEdge = null;
      state.activeDocId = null;
      state.showCyclesInInspector = false;
      state.selected = entity;
      state.selectedIds = [entity.id];
      state.blastRadius = true;
      state.blastScope = { entityId: entity.id, zoomLevel: state.zoomLevel };
      renderScopeControls();
      if (!state.inspectorOpen) toggleInspector(true);
      renderInspector();
      applyBlastRadiusToCy();
      if (typeof syncAtlasHashState === "function") syncAtlasHashState();
    });

    // Gesture 3: tapping empty canvas background clears selection and Blast Radius.
    cyInstance.on("tap", (evt) => {
      if (evt.target === cyInstance) {
        clearSelectionAndBlastRadius();
      }
    });

    cyInstance.on("tap", "edge", (ev) => {
      const ed = ev.target.data() || {};
      state.selectedEdge = {
        id: ed.id,
        source: ed.source,
        target: ed.target,
        edgeKind: ed.edgeKind || "dependency",
        weight: ed.weight || 1,
        modulePairs: ed.modulePairs || 0,
        evidences: Array.isArray(ed.evidences) ? ed.evidences : [],
        isCycle: Boolean(ed.isCycle),
        isInternal: ed.isInternal,
        label: ed.label || "",
      };
      state.activeDocId = null;
      state.showCyclesInInspector = false;
      renderScopeControls();
      if (!state.inspectorOpen) toggleInspector(true);
      renderInspector();
    });

    cyInstance.on("mouseover", "node[!isGroup]", (ev) => {
      const node = ev.target;
      const entity = node.data("entity");
      if (!entity) return;
      applyCanvasNodeHoverHighlight(cyInstance, node);
      if (hoverCardController) {
        hoverCardController.enter({
          kind: "node",
          target: node,
          entity,
          rect: getCyElementViewportRect(node, container),
        });
      }
    });
    cyInstance.on("mouseout", "node[!isGroup]", () => {
      clearCanvasHoverHighlight(cyInstance);
      if (hoverCardController) hoverCardController.leave();
    });
    cyInstance.on("mouseover", "edge", (ev) => {
      const edge = ev.target;
      applyCanvasEdgeHoverHighlight(cyInstance, edge);
      if (hoverCardController) {
        hoverCardController.enter({
          kind: "edge",
          target: edge,
          edgeData: edge.data() || {},
          rect: getCyElementViewportRect(edge, container),
        });
      }
    });
    cyInstance.on("mouseout", "edge", () => {
      clearCanvasHoverHighlight(cyInstance);
      if (hoverCardController) hoverCardController.leave();
    });
    cyInstance.on("mouseover", "node[?isGroup]", (ev) => {
      const groupNode = ev.target;
      clearCanvasHoverHighlight(cyInstance);
      groupNode.addClass("hover-group-outline");
      if (hoverCardController) {
        hoverCardController.enter({
          kind: "group",
          target: groupNode,
          rect: getCyElementViewportRect(groupNode, container),
        });
      }
    });
    cyInstance.on("mouseout", "node[?isGroup]", () => {
      clearCanvasHoverHighlight(cyInstance);
      if (hoverCardController) hoverCardController.leave();
    });
    cyInstance.on("dbltap", "node[!isGroup]", (ev) => {
      if (toggleBlastTimer !== null) {
        window.clearTimeout(toggleBlastTimer);
        toggleBlastTimer = null;
      }
      const entity = ev.target.data("entity");
      if (!entity) return;
      if (entity.kind === "context") {
        state.scope = { context: entity.id, module: null, cls: null };
        setSemanticZoom(1);
      } else if (entity.kind === "module") {
        state.scope = { context: entity.context, module: entity.id, cls: null };
        setSemanticZoom(2);
      } else if (entity.kind === "class") {
        state.scope = { context: entity.context, module: entity.module, cls: entity.name };
        setSemanticZoom(3);
      }
    });
    cyInstance.on("zoom pan", () => {
      if (cyInstance && !cyInstance.destroyed()) {
        const pctEl = document.getElementById("graph-zoom-pct");
        if (pctEl) pctEl.textContent = `${Math.round(cyInstance.zoom() * 100)}%`;
        if (!isProgrammaticViewport) {
          const pan = cyInstance.pan();
          state.viewportMemory[viewportKey()] = {
            zoom: cyInstance.zoom(),
            pan: { x: pan.x, y: pan.y },
          };
        }
        renderMinimap();
      }
    });
    cyInstance.on("zoom", () => {
      if (semanticZoomRafId !== null) return;
      const schedule = typeof window !== "undefined" && typeof window.requestAnimationFrame === "function"
        ? window.requestAnimationFrame.bind(window)
        : (cb) => setTimeout(cb, 0);
      semanticZoomRafId = schedule(() => {
        semanticZoomRafId = null;
        applySemanticLabelZoom(cyInstance);
      });
    });
    return cyInstance;
  }

  function renderMinimap() {
    const box = document.getElementById("graph-minimap");
    const svg = document.getElementById("graph-minimap-svg");
    if (!box || !svg || !cyInstance || cyInstance.destroyed()) {
      if (box) box.hidden = true;
      return;
    }
    const leaves = cyInstance.nodes("[!isGroup]");
    if (!leaves.length) {
      box.hidden = true;
      return;
    }
    const bb = cyInstance.elements().boundingBox();
    const ext = cyInstance.extent();
    const fitsCompletely =
      bb.x1 >= ext.x1 - 12 &&
      bb.y1 >= ext.y1 - 12 &&
      bb.x2 <= ext.x2 + 12 &&
      bb.y2 <= ext.y2 + 12;
    if (fitsCompletely) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    const W = 184;
    const H = 118;
    const pad = 16;
    const x1 = Math.min(bb.x1, ext.x1) - pad;
    const y1 = Math.min(bb.y1, ext.y1) - pad;
    const x2 = Math.max(bb.x2, ext.x2) + pad;
    const y2 = Math.max(bb.y2, ext.y2) + pad;
    const mw = Math.max(1, x2 - x1);
    const mh = Math.max(1, y2 - y1);
    box._mapBounds = { x1, y1, w: mw, h: mh };

    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    clear(svg);
    const sx = (v) => ((v - x1) / mw) * W;
    const sy = (v) => ((v - y1) / mh) * H;

    leaves.forEach((n) => {
      const nb = n.boundingBox({ includeLabels: false });
      const nw = Math.max(3, ((nb.x2 - nb.x1) / mw) * W);
      const nh = Math.max(2.5, ((nb.y2 - nb.y1) / mh) * H);
      const fill = n.hasClass("is-selected")
        ? "#0f172a"
        : n.hasClass("blast-up-direct") || n.hasClass("blast-up-trans")
          ? "#d97706"
          : n.hasClass("blast-down-direct") || n.hasClass("blast-down-trans")
            ? "#6d28d9"
            : "#64748b";
      svg.appendChild(svgEl("rect", {
        x: sx(nb.x1).toFixed(1),
        y: sy(nb.y1).toFixed(1),
        width: nw.toFixed(1),
        height: nh.toFixed(1),
        rx: 1.5,
        fill,
        opacity: n.hasClass("dimmed") ? "0.25" : "0.82",
      }));
    });

    svg.appendChild(svgEl("rect", {
      x: sx(ext.x1).toFixed(1),
      y: sy(ext.y1).toFixed(1),
      width: Math.max(6, (ext.w / mw) * W).toFixed(1),
      height: Math.max(6, (ext.h / mh) * H).toFixed(1),
      fill: "rgba(37, 99, 235, 0.12)",
      stroke: "#2563eb",
      "stroke-width": 1.6,
      rx: 2,
    }));
  }

  function getBlueprintTopologyKey(commit) {
    if (!commit) return "";
    const sc = state.scope || {};
    return [
      commit.sha || state.commitIndex,
      state.mode,
      state.mode === "diff" ? state.baseIndex : "",
      state.zoomLevel,
      sc.context || "",
      sc.module || "",
      sc.cls || "",
      state.showStubs ? "1" : "0",
      state.showExternalBoundary ? "1" : "0",
      state.includeGenerated ? "1" : "0",
      state.z1DepFilter || "all",
      state.attentionFilter || "all",
      state.graphSizeMetric || "uniform",
      state.adrRef || "",
    ].join("|");
  }

  function setGraphRefetching(isRefetching) {
    const frame = document.getElementById("graph-frame");
    if (!frame) return;
    frame.classList.toggle("is-refetching", Boolean(isRefetching));
    frame.setAttribute("aria-busy", isRefetching ? "true" : "false");
  }

  function terminateActiveElkWorker() {
    if (activeElkWorker) {
      try { activeElkWorker.terminate(); } catch (_err) { /* ignore */ }
      activeElkWorker = null;
    }
    if (activeElkWorkerUrl && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
      try { URL.revokeObjectURL(activeElkWorkerUrl); } catch (_err) { /* ignore */ }
      activeElkWorkerUrl = null;
    }
  }

  function buildElkGraphFromElements(elements, layoutOptions) {
    const nodeMap = new Map();
    const roots = [];
    const edges = [];

    for (const item of elements || []) {
      if (!item || !item.data) continue;
      if (item.group === "nodes") {
        const d = item.data;
        nodeMap.set(d.id, {
          id: d.id,
          width: Number(d.width) || 215,
          height: Number(d.height) || 68,
          parent: d.parent || null,
          children: [],
        });
      }
    }

    for (const node of nodeMap.values()) {
      const elkNode = { id: node.id, width: node.width, height: node.height };
      if (node.parent && nodeMap.has(node.parent)) {
        const parentNode = nodeMap.get(node.parent);
        parentNode.children.push(elkNode);
      }
      node._elk = elkNode;
    }

    for (const node of nodeMap.values()) {
      if (node.children.length > 0) {
        node._elk.children = node.children;
      }
      if (!node.parent || !nodeMap.has(node.parent)) {
        roots.push(node._elk);
      }
    }

    for (const item of elements || []) {
      if (!item || !item.data || item.group !== "edges") continue;
      const d = item.data;
      if (!nodeMap.has(d.source) || !nodeMap.has(d.target)) continue;
      edges.push({
        id: d.id || `${d.source}->${d.target}`,
        sources: [d.source],
        targets: [d.target],
      });
    }

    return {
      id: "root",
      layoutOptions: layoutOptions || {
        "elk.algorithm": "layered",
        "elk.direction": "RIGHT",
        "elk.spacing.nodeNode": "28",
        "elk.layered.spacing.nodeNodeBetweenLayers": "76",
        "elk.hierarchyHandling": "INCLUDE_CHILDREN",
      },
      children: roots,
      edges,
    };
  }

  // Offload layered graph layout to an inline Blob Web Worker fenced by graphRenderGen (AP-13).
  function runElkLayoutInWorker(elkGraph, gen) {
    if (
      typeof Worker === "undefined" ||
      typeof Blob === "undefined" ||
      typeof URL === "undefined" ||
      typeof URL.createObjectURL !== "function"
    ) {
      return Promise.resolve({ gen, ok: false, fallback: true, error: "Web Worker unavailable" });
    }

    terminateActiveElkWorker();

    const workerSource = [
      "self.onmessage = function(ev) {",
      "  var msg = ev.data || {};",
      "  var gen = msg.gen;",
      "  var graph = msg.graph || {};",
      "  try {",
      "    var nodes = Array.isArray(graph.children) ? graph.children : [];",
      "    var edges = Array.isArray(graph.edges) ? graph.edges : [];",
      "    var inDeg = {};",
      "    var adj = {};",
      "    var byId = {};",
      "    function register(list) {",
      "      for (var i = 0; i < list.length; i++) {",
      "        var n = list[i];",
      "        byId[n.id] = n;",
      "        inDeg[n.id] = 0;",
      "        adj[n.id] = [];",
      "        if (Array.isArray(n.children) && n.children.length) register(n.children);",
      "      }",
      "    }",
      "    register(nodes);",
      "    for (var ei = 0; ei < edges.length; ei++) {",
      "      var e = edges[ei];",
      "      var s = e.sources && e.sources[0];",
      "      var t = e.targets && e.targets[0];",
      "      if (s && t && byId[s] && byId[t] && s !== t) {",
      "        adj[s].push(t);",
      "        inDeg[t] = (inDeg[t] || 0) + 1;",
      "      }",
      "    }",
      "    var layer = {};",
      "    var queue = [];",
      "    var ids = Object.keys(byId);",
      "    for (var k = 0; k < ids.length; k++) {",
      "      if ((inDeg[ids[k]] || 0) === 0) { queue.push(ids[k]); layer[ids[k]] = 0; }",
      "    }",
      "    var head = 0;",
      "    while (head < queue.length) {",
      "      var u = queue[head++];",
      "      var outs = adj[u] || [];",
      "      for (var oi = 0; oi < outs.length; oi++) {",
      "        var v = outs[oi];",
      "        var nextL = (layer[u] || 0) + 1;",
      "        if (layer[v] === undefined || nextL > layer[v]) layer[v] = nextL;",
      "        inDeg[v] -= 1;",
      "        if (inDeg[v] <= 0) queue.push(v);",
      "      }",
      "    }",
      "    var columns = {};",
      "    for (var idIdx = 0; idIdx < ids.length; idIdx++) {",
      "      var nid = ids[idIdx];",
      "      if (byId[nid].children && byId[nid].children.length) continue;",
      "      var col = layer[nid] !== undefined ? layer[nid] : 0;",
      "      if (!columns[col]) columns[col] = [];",
      "      columns[col].push(nid);",
      "    }",
      "    var positions = {};",
      "    var colKeys = Object.keys(columns).map(Number).sort(function(a, b) { return a - b; });",
      "    var colX = 40;",
      "    for (var ck = 0; ck < colKeys.length; ck++) {",
      "      var colIds = columns[colKeys[ck]];",
      "      var maxW = 215;",
      "      var curY = 40;",
      "      for (var ri = 0; ri < colIds.length; ri++) {",
      "        var item = byId[colIds[ri]];",
      "        var w = item.width || 215;",
      "        var h = item.height || 68;",
      "        if (w > maxW) maxW = w;",
      "        positions[colIds[ri]] = { x: colX + w / 2, y: curY + h / 2, width: w, height: h };",
      "        curY += h + 32;",
      "      }",
      "      colX += maxW + 84;",
      "    }",
      "    self.postMessage({ gen: gen, ok: true, positions: positions });",
      "  } catch (err) {",
      "    self.postMessage({ gen: gen, ok: false, error: String(err && err.message ? err.message : err) });",
      "  }",
      "};",
    ].join("\n");

    let blobUrl = null;
    let worker = null;
    try {
      const blob = new Blob([workerSource], { type: "application/javascript" });
      blobUrl = URL.createObjectURL(blob);
      worker = new Worker(blobUrl);
      activeElkWorker = worker;
      activeElkWorkerUrl = blobUrl;
    } catch (err) {
      if (blobUrl && typeof URL.revokeObjectURL === "function") {
        try { URL.revokeObjectURL(blobUrl); } catch (_e) { /* ignore */ }
      }
      return Promise.resolve({ gen, ok: false, fallback: true, error: String(err && err.message ? err.message : err) });
    }

    return new Promise((resolve) => {
      let settled = false;
      const finish = (result) => {
        if (settled) return;
        settled = true;
        if (activeElkWorker === worker) {
          terminateActiveElkWorker();
        } else {
          try { worker.terminate(); } catch (_e) { /* ignore */ }
          if (blobUrl && typeof URL.revokeObjectURL === "function") {
            try { URL.revokeObjectURL(blobUrl); } catch (_e) { /* ignore */ }
          }
        }
        resolve(result);
      };

      worker.onmessage = (ev) => {
        const msg = ev && ev.data ? ev.data : {};
        if (msg.gen !== gen || gen !== graphRenderGen) {
          finish({ gen: msg.gen, ok: false, stale: true });
          return;
        }
        finish(msg);
      };
      worker.onerror = (ev) => {
        finish({ gen, ok: false, fallback: true, error: String((ev && ev.message) || "Worker error") });
      };
      worker.postMessage({ gen, graph: elkGraph });
    });
  }

  function renderGraphA11yTable(cy, commit, diff) {
    const table = document.getElementById("graph-a11y-table");
    if (!table) return;
    const tbody = table.querySelector("tbody");
    if (!tbody) return;
    clear(tbody);
    if (!cy || (typeof cy.destroyed === "function" && cy.destroyed())) return;

    const nodes = cy.nodes("[!isGroup]");
    nodes.forEach((n) => {
      const entity = n.data("entity") || {};
      const dataObj = entity.data || {};
      const name = String(n.data("origLabel") || entity.name || n.id() || "").replace(/\s+/g, " ").trim();
      const kind = String(entity.kind || n.data("kind") || "node");
      const zone = String(dataObj.zone || dataObj.layer || n.data("ctxKey") || "—");
      const metricSt = commit ? lensStyle(dataObj, kind, commit, diff) : null;
      const metricText = (metricSt && metricSt.badge) || (dataObj.loc !== undefined ? `${dataObj.loc} LOC` : "—");
      const depUp = n.incomers("edge").length;
      const depDown = n.outgoers("edge").length;
      tbody.appendChild(el("tr", {},
        el("td", { text: trunc(name, 80) }),
        el("td", { text: kind }),
        el("td", { text: zone }),
        el("td", { text: String(metricText) }),
        el("td", { text: String(depUp) }),
        el("td", { text: String(depDown) })
      ));
    });
  }

  function renderTreemapA11yTable(leaves, unit) {
    const table = document.getElementById("treemap-a11y-table");
    if (!table) return;
    const tbody = table.querySelector("tbody");
    if (!tbody) return;
    clear(tbody);
    for (const d of leaves || []) {
      const info = d.data || {};
      const entity = info.entity || {};
      const parentName = (d.parent && d.parent.data && (d.parent.data.label || d.parent.data.name)) || "Root";
      const valText = info.rawValue !== undefined ? `${info.rawValue} ${unit || ""}`.trim() : "—";
      const shareText = info.pctOfTotal !== undefined ? `${info.pctOfTotal}%` : "—";
      tbody.appendChild(el("tr", {},
        el("td", { text: String(info.label || entity.name || entity.id || "") }),
        el("td", { text: String(entity.kind || "tile") }),
        el("td", { text: String(parentName) }),
        el("td", { text: valText }),
        el("td", { text: shareText })
      ));
    }
  }

  // Update Blueprint node/edge lens styles, legend, and a11y table in place without relayout (AP-17).
  function restyleBlueprintForLens() {
    if (!cyInstance || cyInstance.destroyed()) return false;
    const commit = getActiveCommit();
    if (!commit) return false;
    const diff = computeDiff(getBaseCommit(), commit);
    cyInstance.batch(() => {
      cyInstance.nodes("[!isGroup]").forEach((n) => {
        const entity = n.data("entity");
        if (!entity) return;
        const st = lensStyle(entity.data || entity, entity.kind, commit, diff);
        if (!st) return;
        if (st.fill) n.style("background-color", st.fill);
        if (st.stroke) n.style("border-color", st.stroke);
        if (st.text) n.style("color", st.text);
        if (st.bg) n.style("background-color", st.bg);
        if (st.border) n.style("border-color", st.border);
        n.data("lens", state.lens);
      });
      cyInstance.edges().forEach((e) => {
        e.data("lens", state.lens);
      });
    });
    renderUniversalLegend(document.getElementById("universal-legend-bar"), state.activeTab, commit);
    renderGraphA11yTable(cyInstance, commit, diff);
    applyBlastRadiusToCy();
    return true;
  }

  function renderBlueprintGraph() {
    renderGraphBreadcrumb();
    const container = document.getElementById("cy-container");
    const commit = getActiveCommit();
    if (!commit || !cyLib) {
      terminateActiveElkWorker();
      setGraphRefetching(false);
      if (container && !cyLib) container.textContent = "Cytoscape.js bundle missing.";
      else if (cyInstance && !cyInstance.destroyed()) {
        cyInstance.elements().remove();
        renderGraphA11yTable(cyInstance, null, null);
      }
      lastBlueprintTopologyKey = null;
      renderMinimap();
      return;
    }

    const gen = ++graphRenderGen;
    if (activeLayout) {
      try { activeLayout.stop(); } catch (_err) { /* ignore stale stop errors */ }
      activeLayout = null;
    }
    terminateActiveElkWorker();

    const diff = computeDiff(getBaseCommit(), commit);
    const allElements = buildCytoscapeElements(commit, diff);
    const allLeafNodes = allElements.filter((e) => e.group === "nodes" && !e.data.isGroup);
    const allEdges = allElements.filter((e) => e.group === "edges");
    const focusId = state.selected && state.selected.id ? String(state.selected.id) : null;
    const doiResult = computeDoiNeighborhood(allLeafNodes, allEdges, focusId, DOI_NEIGHBORHOOD_HOPS);

    // Filter elements transparently when dense graph DOI mode is active and not overridden.
    let elements = allElements;
    if (doiResult.active && !state.doiShowAll) {
      const keepParents = new Set();
      for (const n of allLeafNodes) {
        if (doiResult.visibleIds.has(String(n.data.id)) && n.data.parent) {
          keepParents.add(String(n.data.parent));
        }
      }
      elements = allElements.filter((item) => {
        if (item.group === "nodes") {
          const id = String(item.data.id);
          return item.data.isGroup ? keepParents.has(id) : doiResult.visibleIds.has(id);
        }
        if (item.group === "edges") {
          return doiResult.visibleIds.has(String(item.data.source)) && doiResult.visibleIds.has(String(item.data.target));
        }
        return true;
      });
    }
    updateDoiDensityBanner(
      doiResult.totalCount,
      state.doiShowAll ? doiResult.totalCount : doiResult.visibleCount,
      doiResult.active,
      Boolean(state.doiShowAll)
    );

    const cy = ensureCyInstance(container);

    // Enable hideEdgesOnMove interaction hint on dense graphs to preserve pan/zoom frame rate.
    const shouldHideEdgesOnMove = allLeafNodes.length > DENSE_GRAPH_DOI_THRESHOLD || allEdges.length >= DENSE_GRAPH_EDGE_THRESHOLD;
    if (cy && cy._private && cy._private.renderer) {
      cy._private.renderer.hideEdgesOnMove = shouldHideEdgesOnMove;
    }
    if (cy && typeof cy.style === "function") {
      cy.style();
    }

    const hasPreviousGraph = cy.elements().length > 0;
    const nextTopologyKey = getBlueprintTopologyKey(commit);

    const vpKey = viewportKey();
    const isSameView = vpKey === lastGraphViewportKey;
    const applyViewportAfterLayout = () => {
      if (!cyInstance || cyInstance.destroyed()) return;
      isProgrammaticViewport = true;
      const saved = isSameView ? state.viewportMemory[vpKey] : null;
      if (saved && typeof saved.zoom === "number" && saved.pan) {
        cyInstance.zoom(clamp(saved.zoom, 0.2, 3.0));
        cyInstance.pan({ x: saved.pan.x, y: saved.pan.y });
      } else {
        delete state.viewportMemory[vpKey];
        cyInstance.fit(undefined, 28);
      }
      lastGraphViewportKey = vpKey;
      lastBlueprintTopologyKey = nextTopologyKey;
      lastSemanticZoomTier = null;
      isProgrammaticViewport = false;
      const pctEl = document.getElementById("graph-zoom-pct");
      if (pctEl) pctEl.textContent = `${Math.round(cyInstance.zoom() * 100)}%`;
      setGraphRefetching(false);
      applyBlastRadiusToCy();
      applySemanticLabelZoom(cyInstance);
      renderGraphA11yTable(cyInstance, commit, diff);
      renderMinimap();
    };

    const leafCount = elements.filter((e) => e.group === "nodes" && !e.data.isGroup).length;
    const runFallbackLayout = () => {
      if (gen !== graphRenderGen || !cyInstance || cyInstance.destroyed()) return;
      cyInstance.batch(() => {
        cyInstance.elements().remove();
        cyInstance.add(elements);
      });
      const layoutName = leafCount > 1 ? "breadthfirst" : "grid";
      activeLayout = cyInstance.layout({ name: layoutName, directed: true, padding: 32, fit: true, animate: false });
      activeLayout.run();
      applyViewportAfterLayout();
    };

    const runSyncElkFallback = () => {
      if (gen !== graphRenderGen || !cyInstance || cyInstance.destroyed()) return;
      cyInstance.batch(() => {
        cyInstance.elements().remove();
        cyInstance.add(elements);
      });
      if (elkAvailable && leafCount > 1) {
        try {
          const layout = cyInstance.layout({
            name: "elk",
            fit: true,
            padding: 32,
            elk: {
              algorithm: "layered",
              "elk.direction": "RIGHT",
              "elk.aspectRatio": 1.85,
              "elk.layered.nodePlacement.strategy": "BRANDES_KOEPF",
              "elk.edgeRouting": "ORTHOGONAL",
              "elk.spacing.nodeNode": 28,
              "elk.layered.spacing.nodeNodeBetweenLayers": 76,
              "elk.hierarchyHandling": "INCLUDE_CHILDREN",
              "elk.padding": "[top=36,left=22,bottom=22,right=22]",
            },
          });
          activeLayout = layout;
          layout.on("layoutstop", () => {
            if (gen !== graphRenderGen || !cyInstance || cyInstance.destroyed()) return;
            applyViewportAfterLayout();
          });
          layout.run();
          return;
        } catch (err) {
          console.warn("ELK layout failed, falling back:", err);
        }
      }
      runFallbackLayout();
    };

    // Preserve previous graph visible at reduced opacity during non-destructive refetch (AP-17).
    if (hasPreviousGraph) {
      setGraphRefetching(true);
      announce("Updating view...");
    }

    if (leafCount > 1) {
      const elkGraph = buildElkGraphFromElements(elements);
      runElkLayoutInWorker(elkGraph, gen).then((result) => {
        if (gen !== graphRenderGen || !cyInstance || cyInstance.destroyed()) return;
        if (result && result.stale) return;
        if (result && result.ok && result.positions) {
          const posMap = result.positions;
          const positionedElements = elements.map((item) => {
            if (item.group === "nodes" && item.data && posMap[item.data.id]) {
              const p = posMap[item.data.id];
              return Object.assign({}, item, { position: { x: p.x, y: p.y } });
            }
            return item;
          });
          cyInstance.batch(() => {
            cyInstance.elements().remove();
            cyInstance.add(positionedElements);
          });
          applyViewportAfterLayout();
          return;
        }
        runSyncElkFallback();
      }).catch(() => {
        if (gen !== graphRenderGen) return;
        runSyncElkFallback();
      });
    } else {
      runFallbackLayout();
    }
  }

  function applyBlastRadiusToCy() {
    if (!cyInstance || cyInstance.destroyed()) return;
    cyInstance.batch(() => {
      cyInstance.elements().removeClass(
        "is-selected blast-up-direct blast-up-trans blast-down-direct blast-down-trans blast-both blast-edge-up blast-edge-down cycle-node cycle-edge dimmed"
      );
      cyInstance.nodes("[!isGroup]").forEach((n) => {
        const orig = n.data("origLabel");
        if (orig !== undefined) n.data("label", orig);
        if (n.data("isCycle")) n.addClass("cycle-node");
      });
      cyInstance.nodes("[?isGroup]").forEach((g) => {
        const orig = g.data("origLabel");
        if (orig !== undefined) g.data("label", orig);
      });
      cyInstance.edges().forEach((e) => {
        if (e.data("isCycle")) e.addClass("cycle-edge");
        if (e.data("ruleState") === "forbidden") e.addClass("violation-edge");
        if (e.data("ruleState") === "expected_missing") e.addClass("missing-edge");
      });

      const activeIds = state.selectedIds.length
        ? state.selectedIds.slice()
        : (state.selected ? [state.selected.id] : []);
      if (!activeIds.length) return;

      const selectedNodes = cyInstance.collection();
      for (const sid of activeIds) {
        const n = cyInstance.getElementById(sid);
        if (n && n.length) {
          n.addClass("is-selected");
          selectedNodes.merge(n);
        }
      }
      if (!selectedNodes.length) return;
      if (!state.blastRadius) return;

      const commit = getActiveCommit();
      const union = computeUnionBlastRadius(commit, activeIds, state.zoomLevel);
      const mode = state.blastMode || "all";
      const showUp = mode === "all" || mode === "direct" || mode === "upstream";
      const showDown = mode === "all" || mode === "direct" || mode === "downstream";
      const directOnly = mode === "direct";

      const focused = cyInstance.collection();
      focused.merge(selectedNodes);
      focused.merge(selectedNodes.ancestors());

      const reachedByCtx = new Map();
      const recordReached = (n) => {
        const ck = n.data("ctxKey");
        if (!ck) return;
        reachedByCtx.set(ck, (reachedByCtx.get(ck) || 0) + 1);
      };

      const upIds = new Set();
      const downIds = new Set();
      cyInstance.nodes("[!isGroup]").forEach((n) => {
        const nid = n.id();
        if (union.selectedSet.has(nid)) {
          recordReached(n);
          return;
        }
        const upInfo = showUp ? union.upstreamMap.get(nid) : null;
        const downInfo = showDown ? union.downstreamMap.get(nid) : null;
        const keepUp = upInfo && (!directOnly || upInfo.minDist === 1);
        const keepDown = downInfo && (!directOnly || downInfo.minDist === 1);
        if (!keepUp && !keepDown) return;

        focused.merge(n);
        focused.merge(n.ancestors());
        recordReached(n);
        const orig = n.data("origLabel") || n.data("label") || "";
        if (keepUp && keepDown) {
          n.addClass("blast-both");
          n.data("label", `↑↓ ${orig}`);
          upIds.add(nid);
          downIds.add(nid);
        } else if (keepUp) {
          n.addClass(upInfo.minDist === 1 ? "blast-up-direct" : "blast-up-trans");
          n.data("label", `↑${upInfo.minDist} ${orig}`);
          upIds.add(nid);
        } else if (keepDown) {
          n.addClass(downInfo.minDist === 1 ? "blast-down-direct" : "blast-down-trans");
          n.data("label", `↓${downInfo.minDist} ${orig}`);
          downIds.add(nid);
        }
      });

      cyInstance.edges().forEach((e) => {
        const s = e.data("source");
        const t = e.data("target");
        const isSelOut = union.selectedSet.has(s);
        const isSelIn = union.selectedSet.has(t);
        if (showUp && (isSelIn || upIds.has(t)) && upIds.has(s)) {
          e.addClass("blast-edge-up");
          focused.merge(e);
        } else if (showDown && (isSelOut || downIds.has(s)) && downIds.has(t)) {
          e.addClass("blast-edge-down");
          focused.merge(e);
        }
      });

      if (state.zoomLevel === 1) {
        cyInstance.nodes("[?isGroup]").forEach((g) => {
          const ck = g.data("ctxKey");
          if (!ck) return;
          const total = g.children("[!isGroup]").length;
          const reached = reachedByCtx.get(ck) || 0;
          if (reached > 0) {
            g.data("label", `${ck.toUpperCase()} · ${reached}/${total} REACHED`);
          }
        });
      }

      cyInstance.elements().not(focused).addClass("dimmed");
    });
    renderMinimap();
  }

  function zoomGraphBy(factor) {
    if (!cyInstance) return;
    cyInstance.zoom({
      level: clamp(cyInstance.zoom() * factor, 0.2, 3.0),
      renderedPosition: { x: cyInstance.width() / 2, y: cyInstance.height() / 2 },
    });
  }

  function fitGraph() {
    if (!cyInstance) return;
    delete state.viewportMemory[viewportKey()];
    isProgrammaticViewport = true;
    cyInstance.fit(undefined, 32);
    isProgrammaticViewport = false;
    const pctEl = document.getElementById("graph-zoom-pct");
    if (pctEl) pctEl.textContent = `${Math.round(cyInstance.zoom() * 100)}%`;
  }

  // ── Tab 2: D3 Zoomable Squarified Treemap ───────────────────────────────────
  function metricValue(obj, kind) {
    if (state.treemapMetric === "churn") {
      return Number((obj && obj.churn) || 0);
    }
    if (state.treemapMetric === "cc") {
      return Math.max(1, (kind === "context" || kind === "module" ? obj.complexity_sum : obj.complexity) || 1);
    }
    if (state.treemapMetric === "symbols") {
      if (kind === "context") return Math.max(1, (obj.classes || 0) + (obj.methods || 0) + (obj.functions || 0));
      if (kind === "module") return Math.max(1, (obj.classes || []).length + (obj.functions || []).length);
      if (kind === "class") return Math.max(1, (obj.methods || []).length + 1);
      return 1;
    }
    if (kind === "class" || kind === "method" || kind === "function") {
      return Math.max(1, (obj.end_lineno || obj.lineno || 1) - (obj.lineno || 0) + 1);
    }
    return Math.max(1, obj.loc || 1);
  }

  function computeTreemapPercentages(items, grandTotal) {
    const list = Array.isArray(items) ? items : [];
    const parentTotal = list.reduce((acc, it) => acc + Math.max(0, Number(it.rawValue || 0)), 0);
    const totalDenom = grandTotal === undefined ? parentTotal : Math.max(0, Number(grandTotal || 0));
    const round1 = (num) => Math.round(num * 10) / 10;
    const enriched = list.map((it) => {
      const raw = Math.max(0, Number(it.rawValue || 0));
      const pctOfParent = parentTotal > 0 ? round1((raw / parentTotal) * 100) : 0;
      const pctOfTotal = totalDenom > 0 ? round1((raw / totalDenom) * 100) : 0;
      return Object.assign({}, it, { rawValue: raw, pctOfParent, pctOfTotal });
    });
    return { parentTotal, grandTotal: totalDenom, items: enriched };
  }

  function treemapMetricUnit() {
    if (state.treemapMetric === "cc") return "CC";
    if (state.treemapMetric === "symbols") return "sym";
    if (state.treemapMetric === "churn") return "churn";
    return "LOC";
  }

  function treemapLayoutValue(raw) {
    const n = Number(raw || 0);
    if (state.treemapMetric === "churn") return n === 0 ? 0.5 : n;
    return Math.max(0.5, n);
  }

  function syncTreemapSelectionHighlight(svgElRoot, smallTilesContainer) {
    const selectedId = state.selected ? state.selected.id : "";
    if (svgElRoot) {
      svgElRoot.querySelectorAll(".tm-cell, .tm-group-header").forEach((node) => {
        const nid = node.getAttribute("data-entity-id") || "";
        node.classList.toggle("is-selected", Boolean(selectedId && nid === selectedId));
      });
    }
    if (smallTilesContainer) {
      smallTilesContainer.querySelectorAll(".tm-small-pill").forEach((pill) => {
        const pid = pill.getAttribute("data-entity-id") || "";
        pill.classList.toggle("is-selected", Boolean(selectedId && pid === selectedId));
      });
    }
  }

  function renderTreemap() {
    const svg = document.getElementById("treemap-svg");
    const frame = document.getElementById("treemap-frame");
    const smallContainer = document.getElementById("treemap-small-tiles");
    clear(svg);
    if (smallContainer) {
      clear(smallContainer);
      smallContainer.hidden = true;
    }
    const commit = getActiveCommit();
    if (!commit || !d3Lib) return;
    const diff = computeDiff(getBaseCommit(), commit);
    const unit = treemapMetricUnit();

    const bc = document.getElementById("treemap-breadcrumb");
    clear(bc);
    const crumbs = [{ label: "All Contexts", onClick: () => { state.treemapScope = { context: null, module: null }; renderTreemap(); } }];
    if (state.treemapScope.context) {
      crumbs.push({ label: state.treemapScope.context, onClick: () => { state.treemapScope.module = null; renderTreemap(); } });
    }
    if (state.treemapScope.module) {
      crumbs.push({ label: state.treemapScope.module.split(".").pop(), onClick: () => {} });
    }
    crumbs.forEach((c, i) => {
      if (i > 0) bc.appendChild(el("span", { className: "crumb-sep", text: "›" }));
      const btn = el("button", { type: "button", className: "crumb-btn", text: c.label, onClick: c.onClick });
      if (i === crumbs.length - 1) btn.setAttribute("aria-current", "location");
      bc.appendChild(btn);
    });

    const legend = document.getElementById("treemap-legend");
    if (legend) {
      clear(legend);
      legend.hidden = true;
    }

    const W = Math.max(600, frame.clientWidth || 900);
    const H = Math.max(360, frame.clientHeight || 520);
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);

    const visibleContexts = getEffectiveContexts(commit);
    const visibleMods = getVisibleModules(commit);
    let hierarchyData = null;

    if (!state.treemapScope.context) {
      const ctxRawList = visibleContexts.map((c) => {
        const mods = visibleMods.filter((m) => normCtx(m.context) === normCtx(c.id));
        const modRaw = mods.reduce((sum, m) => sum + metricValue(m, "module"), 0);
        const rawValue = mods.length ? modRaw : metricValue(c, "context");
        return { ctx: c, mods, rawValue };
      });
      const grandTotal = ctxRawList.reduce((sum, entry) => sum + entry.rawValue, 0);
      const ctxPct = computeTreemapPercentages(ctxRawList, grandTotal);

      hierarchyData = {
        name: "root",
        isRoot: true,
        children: ctxPct.items.map((entry) => {
          const c = entry.ctx;
          const ctxStyle = lensStyle(c, "context", commit, diff);
          const ctxEntity = { kind: "context", id: c.id, name: c.name || c.id, context: c.id, data: c };
          const modPct = computeTreemapPercentages(
            entry.mods.map((m) => ({ mod: m, rawValue: metricValue(m, "module") })),
            grandTotal
          );
          const modChildren = modPct.items.map((me) => {
            const m = me.mod;
            const ccInfo = formatModuleCC(m);
            const ccSummary = ccInfo.available ? `${ccInfo.sumText} · Max ${ccInfo.maxValue}` : "CC N/A";
            return {
              label: m.short_name || m.module_name,
              rawValue: me.rawValue,
              layoutValue: treemapLayoutValue(me.rawValue),
              pctOfParent: me.pctOfParent,
              pctOfTotal: me.pctOfTotal,
              titleText: `${m.short_name || m.module_name}: ${me.rawValue} ${unit} (${me.pctOfParent}% of ${c.name || c.id}, ${me.pctOfTotal}% total) · ${ccSummary}`,
              style: lensStyle(m, "module", commit, diff),
              entity: { kind: "module", id: m.id, name: m.short_name || m.module_name, module: m.id, context: m.context, data: m },
              drill: () => { state.treemapScope = { context: c.id, module: m.id }; renderTreemap(); },
            };
          });
          if (!modChildren.length) {
            return {
              label: c.name || c.id,
              rawValue: entry.rawValue,
              layoutValue: treemapLayoutValue(entry.rawValue),
              pctOfParent: entry.pctOfParent,
              pctOfTotal: entry.pctOfTotal,
              titleText: `${c.name || c.id}: ${entry.rawValue} ${unit} (${entry.pctOfTotal}% total)`,
              style: ctxStyle,
              entity: ctxEntity,
              drill: () => { state.treemapScope = { context: c.id, module: null }; renderTreemap(); },
            };
          }
          return {
            isGroup: true,
            label: c.name || c.id,
            rawValue: entry.rawValue,
            pctOfParent: entry.pctOfParent,
            pctOfTotal: entry.pctOfTotal,
            headerText: `${c.name || c.id} · ${entry.rawValue} ${unit} (${entry.pctOfTotal}%)`,
            titleText: `${c.name || c.id}: ${entry.rawValue} ${unit} (${entry.pctOfTotal}% of total)`,
            style: ctxStyle,
            entity: ctxEntity,
            drill: () => { state.treemapScope = { context: c.id, module: null }; renderTreemap(); },
            children: modChildren,
          };
        }),
      };
    } else if (!state.treemapScope.module) {
      const ctxMods = visibleMods.filter((m) => normCtx(m.context) === normCtx(state.treemapScope.context));
      const modRawList = ctxMods.map((m) => {
        const syms = [];
        for (const cls of m.classes || []) {
          syms.push({ kind: "class", sym: cls, rawValue: metricValue(cls, "class") });
        }
        for (const fn of m.functions || []) {
          syms.push({ kind: "function", sym: fn, rawValue: metricValue(fn, "function") });
        }
        const rawValue = syms.length && state.treemapMetric !== "churn"
          ? syms.reduce((sum, s) => sum + s.rawValue, 0)
          : metricValue(m, "module");
        return { mod: m, syms, rawValue };
      });
      const grandTotal = modRawList.reduce((sum, entry) => sum + entry.rawValue, 0);
      const modPct = computeTreemapPercentages(modRawList, grandTotal);

      hierarchyData = {
        name: "root",
        isRoot: true,
        children: modPct.items.map((entry) => {
          const m = entry.mod;
          const modStyle = lensStyle(m, "module", commit, diff);
          const modEntity = { kind: "module", id: m.id, name: m.short_name || m.module_name, module: m.id, context: m.context, data: m };
          const modLabel = m.short_name || m.module_name;
          if (!entry.syms.length) {
            return {
              label: modLabel,
              rawValue: entry.rawValue,
              layoutValue: treemapLayoutValue(entry.rawValue),
              pctOfParent: entry.pctOfParent,
              pctOfTotal: entry.pctOfTotal,
              titleText: `${modLabel}: ${entry.rawValue} ${unit} (${entry.pctOfTotal}% of context)`,
              style: modStyle,
              entity: modEntity,
              drill: () => { state.treemapScope.module = m.id; renderTreemap(); },
            };
          }
          const symPct = computeTreemapPercentages(entry.syms, grandTotal);
          return {
            isGroup: true,
            label: modLabel,
            rawValue: entry.rawValue,
            pctOfParent: entry.pctOfParent,
            pctOfTotal: entry.pctOfTotal,
            headerText: `${modLabel} · ${entry.rawValue} ${unit} (${entry.pctOfParent}%)`,
            titleText: `${modLabel}: ${entry.rawValue} ${unit} (${entry.pctOfParent}% of context)`,
            style: modStyle,
            entity: modEntity,
            drill: () => { state.treemapScope.module = m.id; renderTreemap(); },
            children: symPct.items.map((se) => {
              const s = se.sym;
              const isCls = se.kind === "class";
              const name = isCls ? s.name : `${s.name}()`;
              return {
                label: name,
                rawValue: se.rawValue,
                layoutValue: treemapLayoutValue(se.rawValue),
                pctOfParent: se.pctOfParent,
                pctOfTotal: se.pctOfTotal,
                titleText: `${name}: ${se.rawValue} ${unit} (${se.pctOfParent}% of ${modLabel}, ${se.pctOfTotal}% of context)`,
                style: lensStyle(s, se.kind, commit, diff),
                entity: { kind: se.kind, id: s.id, name: s.name, module: m.id, context: m.context, data: s },
              };
            }),
          };
        }),
      };
    } else {
      const mod = visibleMods.find((m) => m.id === state.treemapScope.module);
      if (mod) {
        const clsList = (mod.classes || []).map((cls) => ({
          kind: "class",
          obj: cls,
          methods: cls.methods || [],
          rawValue: metricValue(cls, "class"),
        }));
        const fnList = (mod.functions || []).map((fn) => ({
          kind: "function",
          obj: fn,
          methods: [],
          rawValue: metricValue(fn, "function"),
        }));
        const combined = clsList.concat(fnList);
        const grandTotal = combined.reduce((sum, item) => sum + item.rawValue, 0);
        const topPct = computeTreemapPercentages(combined, grandTotal);

        hierarchyData = {
          name: "root",
          isRoot: true,
          children: topPct.items.map((entry) => {
            if (entry.kind === "class" && entry.methods.length) {
              const cls = entry.obj;
              const mPct = computeTreemapPercentages(
                entry.methods.map((meth) => ({ meth, rawValue: metricValue(meth, "method") })),
                grandTotal
              );
              return {
                isGroup: true,
                label: cls.name,
                rawValue: entry.rawValue,
                pctOfParent: entry.pctOfParent,
                pctOfTotal: entry.pctOfTotal,
                headerText: `${cls.name} · ${entry.rawValue} ${unit} (${entry.pctOfParent}%)`,
                titleText: `${cls.name}: ${entry.rawValue} ${unit} (${entry.pctOfParent}% of module)`,
                style: lensStyle(cls, "class", commit, diff),
                entity: { kind: "class", id: cls.id, name: cls.name, module: mod.id, context: mod.context, data: cls },
                children: mPct.items.map((me) => ({
                  label: `${me.meth.name}()`,
                  rawValue: me.rawValue,
                  layoutValue: treemapLayoutValue(me.rawValue),
                  pctOfParent: me.pctOfParent,
                  pctOfTotal: me.pctOfTotal,
                  titleText: `${me.meth.name}(): ${me.rawValue} ${unit} (${me.pctOfParent}% of ${cls.name}, ${me.pctOfTotal}% of module)`,
                  style: lensStyle(me.meth, "method", commit, diff),
                  entity: { kind: "method", id: me.meth.id, name: me.meth.name, module: mod.id, context: mod.context, data: me.meth },
                })),
              };
            }
            const obj = entry.obj;
            const isCls = entry.kind === "class";
            const label = isCls ? obj.name : `${obj.name}()`;
            return {
              label,
              rawValue: entry.rawValue,
              layoutValue: treemapLayoutValue(entry.rawValue),
              pctOfParent: entry.pctOfParent,
              pctOfTotal: entry.pctOfTotal,
              titleText: `${label}: ${entry.rawValue} ${unit} (${entry.pctOfParent}% of module)`,
              style: lensStyle(obj, entry.kind, commit, diff),
              entity: { kind: entry.kind, id: obj.id, name: obj.name, module: mod.id, context: mod.context, data: obj },
            };
          }),
        };
      }
    }

    if (!hierarchyData || !hierarchyData.children || !hierarchyData.children.length) return;

    const root = d3Lib.hierarchy(hierarchyData)
      .sum((d) => (d.children && d.children.length ? 0 : (d.layoutValue || 0)))
      .sort((a, b) => (b.value || 0) - (a.value || 0));

    // Set paddingOuter before paddingTop so D3 preserves the group header band.
    d3Lib.treemap()
      .tile(d3Lib.treemapSquarify)
      .size([W - 16, H - 16])
      .paddingInner(3)
      .paddingOuter(4)
      .paddingTop((d) => (d.depth === 1 && d.children && d.children.length ? 24 : 0))(root);

    const gRoot = d3Lib.select(svg).append("g").attr("transform", "translate(8,8)");

    // Render nested group containers and clickable header bars.
    const groups = root.descendants().filter((d) => d.depth === 1 && d.children && d.children.length);
    const groupNodes = gRoot.selectAll("g.tm-group").data(groups).join("g")
      .attr("class", "tm-group")
      .attr("transform", (d) => `translate(${d.x0},${d.y0})`);

    groupNodes.append("rect")
      .attr("width", (d) => Math.max(0, d.x1 - d.x0))
      .attr("height", (d) => Math.max(0, d.y1 - d.y0))
      .attr("rx", 6)
      .attr("fill", "rgba(241, 245, 249, 0.72)")
      .attr("stroke", (d) => (d.data.style && d.data.style.stroke) || "#94a3b8")
      .attr("stroke-width", 1.2);

    const headerG = groupNodes.append("g")
      .attr("class", "tm-group-header")
      .attr("data-entity-id", (d) => d.data.entity.id)
      .on("click", (ev, d) => {
        ev.stopPropagation();
        selectEntity(d.data.entity);
        syncTreemapSelectionHighlight(svg, smallContainer);
      })
      .on("dblclick", (ev, d) => {
        ev.stopPropagation();
        if (d.data.drill) d.data.drill();
      });

    headerG.append("rect")
      .attr("width", (d) => Math.max(0, d.x1 - d.x0))
      .attr("height", (d) => Math.min(20, Math.max(0, d.y1 - d.y0)))
      .attr("rx", 5)
      .attr("fill", (d) => (d.data.style && d.data.style.fill) || "#e2e8f0")
      .attr("stroke", (d) => (d.data.style && d.data.style.stroke) || "#94a3b8")
      .attr("stroke-width", 1);

    headerG.append("title").text((d) => d.data.titleText || d.data.headerText || d.data.label);

    headerG.filter((d) => (d.x1 - d.x0) >= 42)
      .append("text")
      .attr("x", 7)
      .attr("y", 13.5)
      .attr("font-size", 10.5)
      .attr("font-weight", 700)
      .attr("fill", (d) => (d.data.style && d.data.style.text) || "#0f172a")
      .text((d) => trunc(d.data.headerText || d.data.label, Math.floor((d.x1 - d.x0 - 12) / 6.0)));

    // Render leaf tiles and collect undersized tiles for pill fallback list.
    const attFilter = state.attentionFilter || "all";
    const tmDepsCount = computeModuleDependentsMap(commit);
    const tmRules = getActiveHotspotRules();
    const smallTiles = [];
    const leaves = root.leaves();
    const cells = gRoot.selectAll("g.tm-cell").data(leaves).join("g")
      .attr("class", (d) => {
        let cls = "svg-node tm-cell";
        if (attFilter !== "all" && d.data.entity && d.data.entity.kind === "module" && d.data.entity.data) {
          const info = classifyModuleHotspotDormancy(
            d.data.entity.data,
            commit,
            tmDepsCount.get(d.data.entity.data.id) || 0,
            tmRules
          );
          if (!moduleMatchesAttentionFilter(info, attFilter)) cls += " is-dimmed-attention";
        }
        return cls;
      })
      .attr("data-entity-id", (d) => d.data.entity.id)
      .attr("transform", (d) => `translate(${d.x0},${d.y0})`)
      .on("click", (ev, d) => {
        ev.stopPropagation();
        selectEntity(d.data.entity);
        syncTreemapSelectionHighlight(svg, smallContainer);
      })
      .on("dblclick", (ev, d) => {
        ev.stopPropagation();
        if (d.data.drill) d.data.drill();
      });

    cells.append("rect")
      .attr("width", (d) => Math.max(0, d.x1 - d.x0))
      .attr("height", (d) => Math.max(0, d.y1 - d.y0))
      .attr("rx", 4)
      .attr("fill", (d) => d.data.style.fill)
      .attr("stroke", (d) => d.data.style.stroke)
      .attr("stroke-width", (d) => (d.data.style && d.data.style.borderWidth) || 1.2)
      .attr("stroke-dasharray", (d) => (d.data.style && (d.data.style.borderStyle === "dashed" || d.data.style.style === "dashed") ? "5,3" : null));

    cells.append("title").text((d) => d.data.titleText || `${d.data.label} (${state.treemapMetric}: ${d.data.rawValue})`);

    cells.each(function (d) {
      const w = d.x1 - d.x0;
      const h = d.y1 - d.y0;
      if (w < 56 || h < 24) {
        smallTiles.push(d.data);
        return;
      }
      const g = d3Lib.select(this);
      const maxChars = Math.max(4, Math.floor((w - 12) / 6.2));
      g.append("text")
        .attr("x", 6)
        .attr("y", 15)
        .attr("font-size", 11)
        .attr("font-weight", 700)
        .attr("fill", d.data.style.text)
        .text(trunc(
          (state.lens === "effects" || state.lens === "config" || state.lens === "persistence" || state.lens === "errors" || state.lens === "concurrency" || state.lens === "ownership" || state.lens === "runtime") && d.data.style && d.data.style.icon
            ? `${d.data.style.icon} ${d.data.label}`
            : d.data.label,
          maxChars
        ));

      if (h >= 38 && w >= 66) {
        const line2 = `${d.data.rawValue} ${unit} · ${d.data.pctOfParent}%`;
        g.append("text")
          .attr("x", 6)
          .attr("y", 29)
          .attr("font-size", 9.5)
          .attr("opacity", 0.86)
          .attr("fill", d.data.style.text)
          .text(trunc(line2, Math.max(4, Math.floor((w - 12) / 5.4))));
      }
      if (h >= 52 && w >= 78) {
        const line3 = `${d.data.pctOfTotal}% total`;
        g.append("text")
          .attr("x", 6)
          .attr("y", 42)
          .attr("font-size", 9)
          .attr("opacity", 0.72)
          .attr("fill", d.data.style.text)
          .text(trunc(line3, Math.max(4, Math.floor((w - 12) / 5.2))));
      }
    });

    if (smallContainer && smallTiles.length) {
      smallContainer.hidden = false;
      smallContainer.appendChild(el("span", {
        className: "tm-small-tiles-label",
        text: `Small tiles (${smallTiles.length}):`,
      }));
      for (const tile of smallTiles) {
        const pill = el("button", {
          type: "button",
          className: "tm-small-pill",
          title: tile.titleText || tile.label,
          text: `${tile.label} · ${tile.rawValue} (${tile.pctOfParent}%)`,
        });
        pill.setAttribute("data-entity-id", tile.entity.id);
        pill.addEventListener("click", () => {
          selectEntity(tile.entity);
          syncTreemapSelectionHighlight(svg, smallContainer);
        });
        if (tile.drill) {
          pill.addEventListener("dblclick", () => tile.drill());
        }
        smallContainer.appendChild(pill);
      }
    }

    renderTreemapA11yTable(leaves, unit);
    syncTreemapSelectionHighlight(svg, smallContainer);
  }

  // ── Tab 3: D3 DSM Dependency Structure Matrix ───────────────────────────────
  function buildDsmModel(commit, options) {
    const opts = options && typeof options === "object" ? options : {};
    const scope = opts.scope === "modules" ? "modules" : "contexts";
    const isCtx = scope === "contexts";
    const contextFilter = opts.contextFilter || "all";
    const sortMode = opts.sort === "alpha" ? "alpha" : "context_layer";
    const cyclesOnly = Boolean(opts.cyclesOnly);
    const violationsOnly = Boolean(opts.violationsOnly);
    const addedSet = opts.addedEdges instanceof Set ? opts.addedEdges : new Set();
    const ruleEval =
      opts.ruleEval ||
      (typeof getRuleEvaluationSummary === "function"
        ? getRuleEvaluationSummary(commit)
        : { hasRules: false, violations: [], missingExpected: [], undeclaredEdges: [], edgeStateMap: new Map() });

    const layerRank = (layer) => {
      const l = String(layer || "").toLowerCase();
      if (l.includes("domain") || l.includes("core") || l.includes("kernel")) return 0;
      if (l.includes("application") || l.includes("service") || l.includes("use_case")) return 1;
      if (l.includes("port") || l.includes("contract") || l.includes("interface") || l.includes("schema")) return 2;
      if (l.includes("infra") || l.includes("adapter") || l.includes("repository") || l.includes("db")) return 3;
      if (l.includes("present") || l.includes("api") || l.includes("cli") || l.includes("ui") || l.includes("web")) return 4;
      if (l.includes("test")) return 5;
      return 6;
    };

    const rawCtxList = Array.isArray(opts.effectiveContexts)
      ? opts.effectiveContexts
      : ((commit && commit.contexts) || []);
    const rawModList = Array.isArray(opts.visibleModules)
      ? opts.visibleModules
      : ((commit && commit.modules) || []);

    const cycleInfo = getCycleEdgeKeySet(commit, isCtx ? 0 : 1);
    let items = isCtx
      ? rawCtxList.slice()
      : rawModList.filter((m) => m && m.is_populated);

    if (!isCtx && contextFilter && contextFilter !== "all") {
      const targetCtx = String(contextFilter).toLowerCase();
      items = items.filter((m) => String(m.context || "").toLowerCase() === targetCtx);
    }

    if (cyclesOnly) {
      items = items.filter((it) => cycleInfo.nodeSet.has(it.id));
    }
    if (violationsOnly) {
      const violNodes = new Set();
      for (const v of ruleEval.violations) {
        if (v.source) violNodes.add(v.source);
        if (v.target) violNodes.add(v.target);
      }
      items = items.filter((it) => violNodes.has(it.id));
    }

    const displayName = (it) => String(isCtx ? (it.name || it.id) : (it.short_name || it.module_name || it.id));
    items.sort((a, b) => {
      if (sortMode === "alpha") {
        return displayName(a).localeCompare(displayName(b));
      }
      if (isCtx) {
        const za = layerRank(a.zone || a.layer || "");
        const zb = layerRank(b.zone || b.layer || "");
        if (za !== zb) return za - zb;
        return displayName(a).localeCompare(displayName(b));
      }
      const ca = String(a.context || "").toLowerCase();
      const cb = String(b.context || "").toLowerCase();
      if (ca !== cb) return ca.localeCompare(cb);
      const la = layerRank(a.layer || "");
      const lb = layerRank(b.layer || "");
      if (la !== lb) return la - lb;
      return displayName(a).localeCompare(displayName(b));
    });

    const itemById = new Map(items.map((it) => [it.id, it]));
    const rawEdges = isCtx
      ? ((commit && commit.edges && commit.edges.context_deps) || [])
      : ((commit && commit.edges && commit.edges.module_deps) || []);

    const edgeMap = new Map();
    const rowTotals = new Map(items.map((it) => [it.id, { outEdges: 0, outWeight: 0 }]));
    const colTotals = new Map(items.map((it) => [it.id, { inEdges: 0, inWeight: 0 }]));
    let maxWeight = 0;

    for (const e of rawEdges) {
      const src = e.source || e[0];
      const dst = e.target || e[1];
      if (!itemById.has(src) || !itemById.has(dst) || src === dst) continue;
      const key = `${src}->${dst}`;
      const evidences = Array.isArray(e.evidences) ? e.evidences : [];
      const weight = Number(e.weight || evidences.length || 1);
      const srcObj = itemById.get(src);
      const dstObj = itemById.get(dst);
      const isInternal = isCtx
        ? false
        : String(srcObj.context || "").toLowerCase() === String(dstObj.context || "").toLowerCase();

      const ruleCls =
        typeof getRuleClassificationForEdge === "function"
          ? getRuleClassificationForEdge(key, ruleEval)
          : { state: "undeclared", ruleName: "", ruleSource: "" };
      edgeMap.set(key, {
        source: src,
        target: dst,
        weight,
        modulePairs: Number(e.module_pairs || e.modulePairs || 0),
        evidences,
        isCycle: cycleInfo.edgeSet.has(key),
        isViolation: ruleCls.state === "forbidden",
        ruleState: ruleCls.state,
        ruleName: ruleCls.ruleName,
        ruleSource: ruleCls.ruleSource,
        isAdded: addedSet.has(key),
        edgeKind: isCtx ? "context" : "module",
        isInternal,
      });

      if (weight > maxWeight) maxWeight = weight;
      const rt = rowTotals.get(src);
      if (rt) {
        rt.outEdges += 1;
        rt.outWeight += weight;
      }
      const ct = colTotals.get(dst);
      if (ct) {
        ct.inEdges += 1;
        ct.inWeight += weight;
      }
    }

    const groupPalette = ["#3b82f6", "#14b8a6", "#a855f7", "#f59e0b", "#22c55e", "#ec4899", "#64748b"];
    const groups = [];
    if (!isCtx && sortMode === "context_layer" && items.length) {
      let currentCtx = null;
      let start = 0;
      let gIdx = 0;
      items.forEach((it, idx) => {
        const ctxKey = String(it.context || "unknown");
        if (ctxKey !== currentCtx) {
          if (currentCtx !== null) {
            groups.push({
              context: currentCtx,
              start,
              end: idx - 1,
              count: idx - start,
              color: groupPalette[gIdx % groupPalette.length],
            });
            gIdx += 1;
          }
          currentCtx = ctxKey;
          start = idx;
        }
      });
      if (currentCtx !== null) {
        groups.push({
          context: currentCtx,
          start,
          end: items.length - 1,
          count: items.length - start,
          color: groupPalette[gIdx % groupPalette.length],
        });
      }
    }

    let emptyReason = "";
    if (!items.length) {
      emptyReason = cyclesOnly
        ? "No dependency cycles detected in this scope."
        : "No dependencies at this commit.";
    }

    return {
      items,
      edgeMap,
      rowTotals,
      colTotals,
      maxWeight,
      groups,
      cycleInfo,
      emptyReason,
    };
  }

  function dsmHeatColor(weight, maxWeight) {
    const ratio = maxWeight > 0 ? clamp(weight / maxWeight, 0, 1) : 0;
    if (ratio <= 0.25) return { fill: "#dbeafe", text: "#1e3a8a" };
    if (ratio <= 0.55) return { fill: "#93c5fd", text: "#0f172a" };
    if (ratio <= 0.8) return { fill: "#3b82f6", text: "#ffffff" };
    return { fill: "#1d4ed8", text: "#ffffff" };
  }

  function syncDsmContextFilter(commit) {
    const sel = document.getElementById("dsm-context-filter");
    if (!sel) return;
    const isCtx = state.dsmScope === "contexts";
    sel.disabled = isCtx;
    sel.hidden = isCtx;
    if (isCtx) return;

    const contexts = getEffectiveContexts(commit);
    const prev = state.dsmContextFilter || "all";
    clear(sel);
    sel.appendChild(el("option", { value: "all", text: "All contexts" }));
    let found = prev === "all";
    for (const c of contexts) {
      sel.appendChild(el("option", { value: c.id, text: c.name || c.id }));
      if (c.id === prev) found = true;
    }
    state.dsmContextFilter = found ? prev : "all";
    sel.value = state.dsmContextFilter;
  }

  function renderDSM() {
    const svg = document.getElementById("dsm-svg");
    const frame = document.getElementById("dsm-frame");
    const infoEl = document.getElementById("dsm-info");
    const cyclePill = document.getElementById("dsm-cycle-pill");
    clear(svg);
    const commit = getActiveCommit();
    if (!commit || !d3Lib) return;
    const diff = computeDiff(getBaseCommit(), commit);

    const isCtx = state.dsmScope === "contexts";
    syncDsmContextFilter(commit);

    const sortSel = document.getElementById("dsm-sort-select");
    if (sortSel) sortSel.value = state.dsmSort;
    const cycChk = document.getElementById("chk-dsm-cycles-only");
    if (cycChk) cycChk.checked = Boolean(state.dsmCyclesOnly);
    const violChk = document.getElementById("chk-dsm-violations-only");
    if (violChk) violChk.checked = Boolean(state.dsmViolationsOnly);

    const model = buildDsmModel(commit, {
      scope: state.dsmScope,
      contextFilter: state.dsmContextFilter,
      sort: state.dsmSort,
      cyclesOnly: state.dsmCyclesOnly,
      violationsOnly: state.dsmViolationsOnly,
      addedEdges: isCtx ? diff.addedContextEdges : diff.addedModuleEdges,
      visibleModules: getVisibleModules(commit),
      effectiveContexts: getEffectiveContexts(commit),
      ruleEval: getRuleEvaluationSummary(commit),
    });

    if (cyclePill) {
      const cycCount = model.cycleInfo.cycles.length;
      if (cycCount === 0) {
        cyclePill.textContent = "0 cycles";
        cyclePill.className = "pill pill-slate";
      } else {
        cyclePill.textContent = `⚠ ${cycCount} cycle${cycCount === 1 ? "" : "s"}`;
        cyclePill.className = "pill pill-rose";
      }
    }

    const items = model.items;
    const n = items.length;
    if (!n) {
      svg.setAttribute("width", "480");
      svg.setAttribute("height", "96");
      svg.appendChild(svgEl("text", {
        x: 20,
        y: 48,
        class: "dsm-empty-state",
      }, model.emptyReason || "No dependencies at this commit."));
      return;
    }

    const labelW = 190;
    const bandW = model.groups.length ? 16 : 0;
    const totalsW = 54;
    const frameW = Math.max(520, (frame && frame.clientWidth) || 840);
    const frameH = Math.max(420, (frame && frame.clientHeight) || 560);
    const available = Math.min(frameW - labelW - bandW - totalsW - 40, frameH - labelW - bandW - totalsW - 40);
    const minCell = isCtx ? 28 : 20;
    const maxCell = isCtx ? 52 : 34;
    const cell = clamp(Math.floor(Math.max(available, minCell * n) / Math.max(1, n)), minCell, maxCell);
    const size = n * cell;
    const originX = labelW + bandW;
    const originY = labelW + bandW;
    const totalW = originX + size + totalsW + 24;
    const totalH = originY + size + totalsW + 24;
    svg.setAttribute("width", String(totalW));
    svg.setAttribute("height", String(totalH));

    const ids = items.map((it) => it.id);
    const band = d3Lib.scaleBand().domain(ids).range([0, size]).padding(0.08);
    const searchQ = (state.dsmSearch || "").toLowerCase();
    const itemName = (it) => String(isCtx ? (it.name || it.id) : (it.short_name || it.module_name || it.id));
    const matchesSearch = (it) => Boolean(searchQ && (itemName(it).toLowerCase().includes(searchQ) || String(it.id).toLowerCase().includes(searchQ)));

    const d3Svg = d3Lib.select(svg);
    const crossRow = d3Svg.append("rect").attr("x", 0).attr("y", 0).attr("width", totalW).attr("height", band.bandwidth())
      .attr("fill", "rgba(59,130,246,0.10)").style("visibility", "hidden");
    const crossCol = d3Svg.append("rect").attr("x", 0).attr("y", 0).attr("width", band.bandwidth()).attr("height", totalH)
      .attr("fill", "rgba(59,130,246,0.10)").style("visibility", "hidden");

    // Render colored context group bands and separators for grouped Module DSM.
    if (model.groups.length) {
      const groupG = d3Svg.append("g");
      for (const grp of model.groups) {
        const startOffset = grp.start * cell;
        const spanLen = grp.count * cell;
        groupG.append("rect")
          .attr("class", "dsm-group-band")
          .attr("x", originX - bandW)
          .attr("y", originY + startOffset)
          .attr("width", bandW - 3)
          .attr("height", Math.max(0, spanLen - 2))
          .attr("rx", 3)
          .attr("fill", grp.color)
          .append("title").text(`Context: ${grp.context} (${grp.count} modules)`);

        groupG.append("rect")
          .attr("class", "dsm-group-band")
          .attr("x", originX + startOffset)
          .attr("y", originY - bandW)
          .attr("width", Math.max(0, spanLen - 2))
          .attr("height", bandW - 3)
          .attr("rx", 3)
          .attr("fill", grp.color)
          .append("title").text(`Context: ${grp.context} (${grp.count} modules)`);

        if (grp.start > 0) {
          groupG.append("line")
            .attr("x1", originX - bandW)
            .attr("x2", originX + size + totalsW)
            .attr("y1", originY + startOffset - 1)
            .attr("y2", originY + startOffset - 1)
            .attr("stroke", "#475569")
            .attr("stroke-width", 1.2);
          groupG.append("line")
            .attr("x1", originX + startOffset - 1)
            .attr("x2", originX + startOffset - 1)
            .attr("y1", originY - bandW)
            .attr("y2", originY + size + totalsW)
            .attr("stroke", "#475569")
            .attr("stroke-width", 1.2);
        }
      }
    }

    const selectDsmItem = (item) => {
      state.selectedDsmCellKey = null;
      state.selectedEdge = null;
      selectEntity({
        kind: isCtx ? "context" : "module",
        id: item.id,
        name: itemName(item),
        module: isCtx ? null : item.id,
        context: isCtx ? item.id : item.context,
        data: item,
      });
    };

    const labelsG = d3Svg.append("g");
    items.forEach((it) => {
      const label = trunc(itemName(it), 24);
      const pos = (band(it.id) || 0) + band.bandwidth() / 2;
      const hit = matchesSearch(it);

      if (hit) {
        labelsG.append("rect")
          .attr("x", 4)
          .attr("y", originY + (band(it.id) || 0))
          .attr("width", originX - bandW - 8)
          .attr("height", band.bandwidth())
          .attr("rx", 3)
          .attr("fill", "rgba(59,130,246,0.12)");
      }

      labelsG.append("text")
        .attr("x", labelW - 8)
        .attr("y", originY + pos + 3.5)
        .attr("text-anchor", "end")
        .attr("font-size", 10.5)
        .attr("font-weight", hit ? 800 : 600)
        .attr("fill", hit ? "#1d4ed8" : "#334155")
        .attr("class", hit ? "dsm-label-match" : "")
        .style("cursor", "pointer")
        .on("click", () => selectDsmItem(it))
        .text(label);

      labelsG.append("text")
        .attr("transform", `translate(${originX + pos + 3},${labelW - 8}) rotate(-55)`)
        .attr("font-size", 10.5)
        .attr("font-weight", hit ? 800 : 600)
        .attr("fill", hit ? "#1d4ed8" : "#334155")
        .attr("class", hit ? "dsm-label-match" : "")
        .style("cursor", "pointer")
        .on("click", () => selectDsmItem(it))
        .text(label);
    });

    // Margin headers and totals for Out (row) and In (column).
    const totalsG = d3Svg.append("g");
    totalsG.append("text")
      .attr("x", originX + size + 10)
      .attr("y", originY - 8)
      .attr("class", "dsm-total-label")
      .text("Out");
    totalsG.append("text")
      .attr("x", originX - 8)
      .attr("y", originY + size + 18)
      .attr("text-anchor", "end")
      .attr("class", "dsm-total-label")
      .text("In");

    items.forEach((it) => {
      const pos = (band(it.id) || 0) + band.bandwidth() / 2;
      const rt = model.rowTotals.get(it.id) || { outEdges: 0, outWeight: 0 };
      const ct = model.colTotals.get(it.id) || { inEdges: 0, inWeight: 0 };
      totalsG.append("text")
        .attr("x", originX + size + 10)
        .attr("y", originY + pos + 3.5)
        .attr("class", "dsm-total-label")
        .text(rt.outWeight ? String(rt.outWeight) : "0")
        .append("title").text(`${itemName(it)} outgoing: ${rt.outEdges} deps (${rt.outWeight} imports)`);

      totalsG.append("text")
        .attr("x", originX + pos)
        .attr("y", originY + size + 18)
        .attr("text-anchor", "middle")
        .attr("class", "dsm-total-label")
        .text(ct.inWeight ? String(ct.inWeight) : "0")
        .append("title").text(`${itemName(it)} incoming: ${ct.inEdges} deps (${ct.inWeight} imports)`);
    });

    const cellsData = [];
    items.forEach((rowItem, r) => {
      items.forEach((colItem, c) => {
        const key = `${rowItem.id}->${colItem.id}`;
        const edge = model.edgeMap.get(key) || null;
        cellsData.push({
          key,
          rowItem,
          colItem,
          isDiag: r === c,
          edge,
          isMatch: matchesSearch(rowItem) || matchesSearch(colItem),
        });
      });
    });

    const matrixG = d3Svg.append("g").attr("transform", `translate(${originX},${originY})`);
    const cellG = matrixG.selectAll("g.dsm-cell").data(cellsData).join("g")
      .attr("class", "dsm-cell")
      .attr("transform", (d) => `translate(${band(d.colItem.id) || 0},${band(d.rowItem.id) || 0})`)
      .style("cursor", "pointer")
      .on("pointerenter", (_ev, d) => {
        crossRow.attr("y", originY + (band(d.rowItem.id) || 0)).style("visibility", "visible");
        crossCol.attr("x", originX + (band(d.colItem.id) || 0)).style("visibility", "visible");
      })
      .on("click", (_ev, d) => {
        if (d.isDiag) {
          selectDsmItem(d.rowItem);
          return;
        }
        if (d.edge) {
          state.selectedDsmCellKey = d.key;
          state.activeDocId = null;
          state.docReturnState = null;
          state.showCyclesInInspector = false;
          state.selectedEdge = {
            id: d.key,
            source: d.edge.source,
            target: d.edge.target,
            edgeKind: d.edge.edgeKind,
            weight: d.edge.weight,
            modulePairs: d.edge.modulePairs,
            evidences: d.edge.evidences,
            isCycle: d.edge.isCycle,
            isInternal: d.edge.isInternal,
            label: String(d.edge.weight),
          };
          if (!state.inspectorOpen) toggleInspector(true);
          renderInspector();
          renderDSM();
          return;
        }
        state.selectedDsmCellKey = null;
        state.selectedEdge = null;
        if (infoEl) {
          infoEl.textContent = `No direct dependency: ${itemName(d.rowItem)} does not import ${itemName(d.colItem)}`;
        }
        renderInspector();
        renderDSM();
      });

    cellG.append("rect")
      .attr("width", band.bandwidth())
      .attr("height", band.bandwidth())
      .attr("rx", 3)
      .attr("class", (d) => {
        const cls = [];
        if (d.edge && d.edge.isCycle) cls.push("dsm-cycle-cell");
        if (d.edge && d.edge.isViolation) cls.push("dsm-violation-cell");
        if (state.selectedDsmCellKey && d.key === state.selectedDsmCellKey) cls.push("dsm-cell-selected");
        return cls.join(" ");
      })
      .attr("fill", (d) => {
        if (d.isDiag) return "#e2e8f0";
        if (d.edge) {
          if (d.edge.isViolation) return "#ffe4e6";
          if (d.edge.isCycle) return "#ffe4e6";
          if (d.edge.isAdded) return "#22c55e";
          return dsmHeatColor(d.edge.weight, model.maxWeight).fill;
        }
        return d.isMatch ? "#f8fafc" : "#ffffff";
      })
      .attr("stroke", (d) => {
        if (state.selectedDsmCellKey && d.key === state.selectedDsmCellKey) return "#0f172a";
        if (d.edge && (d.edge.isViolation || d.edge.isCycle)) return "#be123c";
        return "#cbd5e1";
      })
      .attr("stroke-width", (d) => {
        if (state.selectedDsmCellKey && d.key === state.selectedDsmCellKey) return 2.6;
        if (d.edge && (d.edge.isViolation || d.edge.isCycle)) return 2.2;
        return 0.7;
      });

    cellG.filter((d) => Boolean(d.edge) && band.bandwidth() >= 20)
      .append("text")
      .attr("x", band.bandwidth() / 2)
      .attr("y", band.bandwidth() / 2 + 3.5)
      .attr("text-anchor", "middle")
      .attr("font-size", band.bandwidth() >= 26 ? 10 : 8.5)
      .attr("font-weight", 700)
      .attr("pointer-events", "none")
      .attr("fill", (d) => {
        if (d.edge.isViolation || d.edge.isCycle) return "#881337";
        if (d.edge.isAdded) return "#052e16";
        return dsmHeatColor(d.edge.weight, model.maxWeight).text;
      })
      .text((d) => (d.edge.isViolation ? `✕${d.edge.weight}` : (d.edge.isCycle ? `↻${d.edge.weight}` : String(d.edge.weight))));

    cellG.append("title").text((d) => {
      if (d.isDiag) return `Self (diagonal): ${itemName(d.rowItem)}`;
      if (d.edge) {
        const flags = [];
        if (d.edge.isCycle) flags.push("CYCLE");
        if (d.edge.isAdded) flags.push("NEW in diff");
        const suffix = flags.length ? ` [${flags.join(", ")}]` : "";
        return `${itemName(d.rowItem)} → ${itemName(d.colItem)}: ${d.edge.weight} import(s)${suffix} · Click to inspect evidences`;
      }
      return `${itemName(d.rowItem)} → ${itemName(d.colItem)}: no direct dependency`;
    });

    d3Svg.on("pointerleave", () => {
      crossRow.style("visibility", "hidden");
      crossCol.style("visibility", "hidden");
    });

    renderDsmA11yTable(model, itemName);
  }

  // ── Pure Wave 18a Helpers: Highlighting & Operational Dormancy ──────────────
  function appendHighlightedText(parent, text, query) {
    const raw = String(text == null ? "" : text);
    const q = String(query || "").trim();
    if (!q) {
      parent.appendChild(document.createTextNode(raw));
      return;
    }

    const lowerRaw = raw.toLowerCase();
    const lowerQ = q.toLowerCase();
    let cursor = 0;

    while (cursor < raw.length) {
      const idx = lowerRaw.indexOf(lowerQ, cursor);
      if (idx === -1) {
        parent.appendChild(document.createTextNode(raw.slice(cursor)));
        break;
      }
      if (idx > cursor) {
        parent.appendChild(document.createTextNode(raw.slice(cursor, idx)));
      }
      const mark = document.createElement("mark");
      mark.className = "tree-match";
      mark.textContent = raw.slice(idx, idx + q.length);
      parent.appendChild(mark);
      cursor = idx + q.length;
    }
  }

  function classifyModuleHotspotDormancy(mod, commit, dependentsCount, rules) {
    const m = mod || {};
    const c = commit || {};
    const cfg = Object.assign({
      windowMode: "commits",
      windowValue: 20,
      minAgeCommits: 5,
      hotspotMinRecentChurn: 3,
      highCC: 10,
      highLoc: 200,
      goodDocCov: 0.5,
    }, rules || {});

    const deps = Number(dependentsCount || 0);
    const cc = Number(m.complexity_max || 0);
    const loc = Number(m.loc || 0);
    const docCov = Number(m.docstring_coverage || 0);
    const commitIdx = typeof c.index === "number" ? c.index : null;
    const commitTs = typeof c.ts === "number" ? c.ts : null;

    const predicates = [];
    let caveat = "";
    let hasRecency = false;
    let recentChurn = 0;
    let usedFallback = false;

    // Resolve recent churn deterministically from touch_indices / touch_timestamps.
    if (cfg.windowMode === "days" && Array.isArray(m.touch_timestamps) && commitTs !== null) {
      hasRecency = true;
      const cutoff = commitTs - cfg.windowValue * 86400;
      const seen = new Set();
      for (const ts of m.touch_timestamps) {
        if (typeof ts === "number" && ts >= cutoff && ts <= commitTs) seen.add(ts);
      }
      recentChurn = seen.size;
      predicates.push(`recentChurn(${cfg.windowValue}d)=${recentChurn}`);
    } else if (Array.isArray(m.touch_indices) && commitIdx !== null) {
      hasRecency = true;
      const cutoff = commitIdx - cfg.windowValue + 1;
      const seen = new Set();
      for (const ti of m.touch_indices) {
        if (typeof ti === "number" && ti >= cutoff && ti <= commitIdx) seen.add(ti);
      }
      recentChurn = seen.size;
      predicates.push(`recentChurn(${cfg.windowValue}c)=${recentChurn}`);
    } else if (
      cfg.windowMode === "commits" &&
      cfg.windowValue === 20 &&
      typeof m.recent_churn_20 === "number"
    ) {
      hasRecency = true;
      recentChurn = m.recent_churn_20;
      predicates.push(`recentChurn(20c)=${recentChurn}`);
    } else {
      usedFallback = true;
      recentChurn = typeof m.churn === "number" ? m.churn : 0;
      caveat = "All-time churn fallback (rebuild for recency)";
      predicates.push(`allTimeChurn=${recentChurn}`);
    }

    const ageCommits = typeof m.age_commits === "number" ? m.age_commits : null;
    const lastTouchIdx = typeof m.last_touch_index === "number" ? m.last_touch_index : null;
    const commitsSinceTouch = lastTouchIdx !== null && commitIdx !== null
      ? Math.max(0, commitIdx - lastTouchIdx)
      : (typeof m.commits_since_last_touch === "number" ? m.commits_since_last_touch : null);

    if (ageCommits !== null) predicates.push(`age=${ageCommits}c`);
    if (commitsSinceTouch !== null) predicates.push(`idle=${commitsSinceTouch}c`);
    predicates.push(`CC=${cc}`);
    predicates.push(`LOC=${loc}`);
    predicates.push(`deps=${deps}`);

    // 1. Explicitly declared frozen code takes highest precedence.
    if (m.declared_frozen === true) {
      return {
        category: "declared_frozen",
        label: "Declared Frozen",
        badge: "[FROZEN]",
        predicates: ["declared_frozen=true"].concat(predicates),
        caveat: caveat || "Explicitly marked frozen in repository metadata.",
        recentChurn,
        ageCommits,
        commitsSinceTouch,
        dependentsCount: deps,
      };
    }

    // 2. Hotspot candidate: high recent churn paired with high CC or LOC.
    const isHighComplexityOrSize = cc >= cfg.highCC || loc >= cfg.highLoc;
    if (recentChurn >= cfg.hotspotMinRecentChurn && isHighComplexityOrSize) {
      return {
        category: "hotspot_candidate",
        label: "Hotspot",
        badge: "[HOT]",
        predicates: [`churn>=${cfg.hotspotMinRecentChurn}`, `CC>=${cfg.highCC} or LOC>=${cfg.highLoc}`].concat(predicates),
        caveat,
        recentChurn,
        ageCommits,
        commitsSinceTouch,
        dependentsCount: deps,
      };
    }

    // Refuse dormancy classification when recency metadata is missing.
    const hasDormancyBasis = lastTouchIdx !== null || ageCommits !== null;
    if (usedFallback && !hasDormancyBasis) {
      return {
        category: "active_normal",
        label: "Active",
        badge: "",
        predicates,
        caveat,
        recentChurn,
        ageCommits,
        commitsSinceTouch,
        dependentsCount: deps,
      };
    }

    // New-module guard: modules younger than minAgeCommits are never dormant.
    if (ageCommits !== null && ageCommits < cfg.minAgeCommits) {
      return {
        category: "active_normal",
        label: "Active",
        badge: "",
        predicates: [`newModule(age<${cfg.minAgeCommits})`].concat(predicates),
        caveat,
        recentChurn,
        ageCommits,
        commitsSinceTouch,
        dependentsCount: deps,
      };
    }

    const isDormantWindow = hasRecency
      ? (cfg.windowMode === "days"
        ? recentChurn === 0
        : (commitsSinceTouch !== null ? commitsSinceTouch >= cfg.windowValue : recentChurn === 0))
      : false;

    if (isDormantWindow) {
      // 3. Risk dormancy: mature, untouched, high CC/LOC.
      if (isHighComplexityOrSize) {
        return {
          category: "risk_dormancy_candidate",
          label: "Risk Dormancy",
          badge: "[RISK-DORM]",
          predicates: ["mature", "untouched", `CC>=${cfg.highCC} or LOC>=${cfg.highLoc}`].concat(predicates),
          caveat,
          recentChurn,
          ageCommits,
          commitsSinceTouch,
          dependentsCount: deps,
        };
      }

      // 4. Structural orphan: mature, untouched, zero resolved static dependents.
      if (deps === 0) {
        return {
          category: "structural_orphan_candidate",
          label: "Structural Orphan",
          badge: "[ORPHAN]",
          predicates: ["mature", "untouched", "dependents=0"].concat(predicates),
          caveat: "No resolved static dependents; does not prove dead code (dynamic, CLI, or external entry points may exist).",
          recentChurn,
          ageCommits,
          commitsSinceTouch,
          dependentsCount: deps,
        };
      }

      // 5. Stable foundation: mature, untouched, depended upon, low CC, good docs.
      if (deps > 0 && cc < cfg.highCC && docCov >= cfg.goodDocCov) {
        return {
          category: "stable_foundation_candidate",
          label: "Stable Foundation",
          badge: "[STABLE]",
          predicates: ["mature", "untouched", "dependents>0", `doc>=${Math.round(cfg.goodDocCov * 100)}%`].concat(predicates),
          caveat,
          recentChurn,
          ageCommits,
          commitsSinceTouch,
          dependentsCount: deps,
        };
      }

      // 6. Other mature untouched modules.
      return {
        category: "dormant_other",
        label: "Dormant (Other)",
        badge: "[DORMANT]",
        predicates: ["mature", "untouched"].concat(predicates),
        caveat,
        recentChurn,
        ageCommits,
        commitsSinceTouch,
        dependentsCount: deps,
      };
    }

    return {
      category: "active_normal",
      label: "Active",
      badge: "",
      predicates,
      caveat,
      recentChurn,
      ageCommits,
      commitsSinceTouch,
      dependentsCount: deps,
    };
  }

  function getActiveHotspotRules() {
    const raw = String(state.hotspotWindow || "commits:20");
    const parts = raw.split(":");
    const windowMode = parts[0] === "days" ? "days" : "commits";
    const windowValue = Math.max(1, Number(parts[1]) || 20);
    return {
      windowMode,
      windowValue,
      minAgeCommits: 5,
      hotspotMinRecentChurn: 3,
      highCC: 10,
      highLoc: 200,
      goodDocCov: 0.5,
    };
  }

  function computeModuleDependentsMap(commit) {
    const map = new Map();
    if (!commit || !commit.edges) return map;
    for (const e of commit.edges.module_deps || []) {
      const s = e.source || e[0];
      const t = e.target || e[1];
      if (!s || !t || s === t) continue;
      map.set(t, (map.get(t) || 0) + 1);
    }
    return map;
  }

  function moduleMatchesAttentionFilter(classification, filterValue) {
    if (!filterValue || filterValue === "all") return true;
    const cat = classification && classification.category;
    if (filterValue === "hotspots") return cat === "hotspot_candidate";
    if (filterValue === "dormant") {
      return (
        cat === "risk_dormancy_candidate" ||
        cat === "stable_foundation_candidate" ||
        cat === "structural_orphan_candidate" ||
        cat === "dormant_other"
      );
    }
    if (filterValue === "risk_dormancy") return cat === "risk_dormancy_candidate";
    if (filterValue === "orphans") return cat === "structural_orphan_candidate";
    if (filterValue === "hide_frozen") return cat !== "declared_frozen";
    return true;
  }

  function hotspotCategoryStyle(category) {
    if (category === "hotspot_candidate") return { fill: "#fee2e2", stroke: "#dc2626", pill: "pill-rose" };
    if (category === "risk_dormancy_candidate") return { fill: "#fef3c7", stroke: "#d97706", pill: "pill-amber" };
    if (category === "stable_foundation_candidate") return { fill: "#dcfce7", stroke: "#16a34a", pill: "pill-green" };
    if (category === "structural_orphan_candidate") return { fill: "#f3e8ff", stroke: "#9333ea", pill: "pill-purple" };
    if (category === "declared_frozen") return { fill: "#e2e8f0", stroke: "#475569", pill: "pill-slate" };
    if (category === "dormant_other") return { fill: "#f1f5f9", stroke: "#64748b", pill: "pill-slate" };
    return { fill: "#dbeafe", stroke: "#2563eb", pill: "pill-blue" };
  }

  // ── Tab 4: Forest-to-Leaf Tree (accessible HTML/DOM) ────────────────────────
  function renderTree() {
    const container = document.getElementById("tree-container");
    clear(container);
    const commit = getActiveCommit();
    if (!commit) return;
    const diff = computeDiff(getBaseCommit(), commit);
    const q = state.treeFilter;
    const kindFilter = state.treeKindFilter || "all";
    const sortBy = state.treeSort || "name";
    const attFilter = state.attentionFilter || "all";
    const churnState = getCommitChurnState(commit);
    const depsCountMap = computeModuleDependentsMap(commit);
    const activeRules = getActiveHotspotRules();
    const isFiltered = Boolean(q) || kindFilter !== "all";
    let visibleNodes = 0;
    let directMatches = 0;

    const textHit = (s) => !q || String(s || "").toLowerCase().includes(q);
    const kindHit = (k) => kindFilter === "all" || kindFilter === k;

    const sortItems = (arr, metricsFn) => {
      return arr.slice().sort((a, b) => {
        const ma = metricsFn(a);
        const mb = metricsFn(b);
        if (sortBy === "loc") return mb.loc - ma.loc || ma.name.localeCompare(mb.name);
        if (sortBy === "cc") return mb.cc - ma.cc || ma.name.localeCompare(mb.name);
        if (sortBy === "churn") return mb.churn - ma.churn || ma.name.localeCompare(mb.name);
        return ma.name.localeCompare(mb.name);
      });
    };

    const rootUl = el("ul", { className: "tree-root", role: "tree" });

    const visibleContexts = sortItems(getEffectiveContexts(commit), (c) => ({
      name: String(c.name || c.id || ""),
      loc: Number(c.loc || 0),
      cc: Number(c.complexity_sum || 0),
      churn: Number(c.churn || 0),
    }));
    const visibleMods = getVisibleModules(commit);

    for (const ctx of visibleContexts) {
      const ctxMods = sortItems(
        visibleMods.filter((m) => normCtx(m.context) === normCtx(ctx.id)),
        (m) => ({
          name: String(m.short_name || m.module_name || m.id || ""),
          loc: Number(m.loc || 0),
          cc: Number(m.complexity_max || 0),
          churn: Number(m.churn || 0),
        })
      );
      const ctxKey = `ctx:${ctx.id}`;
      const ctxDirectHit = isFiltered && kindHit("context") && (textHit(ctx.id) || textHit(ctx.name));
      const childLis = [];

      for (const mod of ctxMods) {
        const modKey = `mod:${mod.id}`;
        const modDirectHit = isFiltered && kindHit("module") && (textHit(mod.module_name) || textHit(mod.short_name) || textHit(mod.repo_path));
        const modTextAllowChildren = !q || textHit(ctx.id) || textHit(ctx.name) || textHit(mod.module_name) || textHit(mod.repo_path);
        const symLis = [];

        const sortedClasses = sortItems(mod.classes || [], (c) => ({
          name: String(c.name || ""),
          loc: Number(c.loc || 0),
          cc: Number(c.complexity || c.complexity_max || 0),
          churn: 0,
        }));
        for (const cls of sortedClasses) {
          const clsDirectHit = isFiltered && kindHit("class") && (textHit(cls.name) || modTextAllowChildren);
          const clsTextAllowMethods = !q || modTextAllowChildren || textHit(cls.name);
          const methLis = [];
          const sortedMethods = sortItems(cls.methods || [], (m) => ({
            name: String(m.name || ""),
            loc: Number(m.loc || 0),
            cc: Number(m.complexity || 1),
            churn: 0,
          }));
          for (const meth of sortedMethods) {
            const methDirect = kindHit("method") && (q ? (textHit(meth.name) || clsTextAllowMethods) : true);
            if (!isFiltered || methDirect) {
              visibleNodes += 1;
              if (isFiltered && methDirect) directMatches += 1;
              methLis.push(buildTreeLeaf(`${meth.name}()`, "method", meth.id, mod.id, ctx.id, meth, [
                el("span", { className: "pill pill-blue", text: `CC ${meth.complexity || 1}` }),
              ], q));
            }
          }
          const showCls = !isFiltered || clsDirectHit || methLis.length > 0;
          if (showCls) {
            visibleNodes += 1;
            if (isFiltered && clsDirectHit) directMatches += 1;
            const clsKey = `cls:${cls.id}`;
            const exp = isFiltered || state.treeExpanded.has(clsKey);
            symLis.push(buildTreeBranch(cls.name, "class", cls.id, mod.id, ctx.id, cls, clsKey, exp, methLis, [
              el("span", { className: "pill pill-purple", text: `${(cls.fields || []).length}f/${(cls.methods || []).length}m` }),
            ], q));
          }
        }

        const sortedFns = sortItems(mod.functions || [], (f) => ({
          name: String(f.name || ""),
          loc: Number(f.loc || 0),
          cc: Number(f.complexity || 1),
          churn: 0,
        }));
        for (const fn of sortedFns) {
          const fnDirect = kindHit("function") && (q ? (textHit(fn.name) || modTextAllowChildren) : true);
          if (!isFiltered || fnDirect) {
            visibleNodes += 1;
            if (isFiltered && fnDirect) directMatches += 1;
            symLis.push(buildTreeLeaf(`${fn.name}()`, "function", fn.id, mod.id, ctx.id, fn, [
              el("span", { className: "pill pill-teal", text: `CC ${fn.complexity || 1}` }),
            ], q));
          }
        }

        if (!isFiltered || modDirectHit || symLis.length > 0) {
          visibleNodes += 1;
          if (isFiltered && modDirectHit) directMatches += 1;
          const st = diff.moduleStatus.get(mod.id);
          const badges = [];
          const hdCls = classifyModuleHotspotDormancy(mod, commit, depsCountMap.get(mod.id) || 0, activeRules);
          const dimmed = attFilter !== "all" && !moduleMatchesAttentionFilter(hdCls, attFilter);
          if (hdCls.badge && (attFilter !== "all" || state.lens === "hotspots")) {
            badges.push(el("span", { className: `attention-badge pill ${hotspotCategoryStyle(hdCls.category).pill}`, text: hdCls.badge }));
          }
          if (st === "added") badges.push(el("span", { className: "pill pill-green", text: "+" }));
          else if (st === "modified") badges.push(el("span", { className: "pill pill-amber", text: "~" }));
          if (state.includeGenerated && isModuleGenerated(mod)) {
            badges.push(el("span", { className: "pill pill-amber", text: "Asset/Gen" }));
          }
          badges.push(el("span", { className: "pill pill-slate", text: `${mod.loc || 0} LOC` }));
          const ccInfo = formatModuleCC(mod);
          badges.push(el("span", { className: "pill pill-blue", title: ccInfo.sumText, text: ccInfo.maxText }));
          if (churnState.available && typeof mod.churn === "number") {
            badges.push(el("span", { className: "pill pill-amber", title: `Reachable churn: ${mod.churn}`, text: `${mod.churn} ch` }));
          }
          badges.push(el("span", { className: "pill pill-slate", text: `${Math.round((mod.docstring_coverage || 0) * 100)}% doc` }));
          if ((mod.mapped_tests || []).length) {
            badges.push(el("span", { className: "pill pill-green", text: `${mod.mapped_tests.length} tst` }));
          }
          const exp = isFiltered || state.treeExpanded.has(modKey);
          childLis.push(buildTreeBranch(mod.short_name || mod.module_name, "module", mod.id, mod.id, ctx.id, mod, modKey, exp, symLis, badges, q, dimmed));
        }
      }

      if (!isFiltered || ctxDirectHit || childLis.length > 0) {
        visibleNodes += 1;
        if (isFiltered && ctxDirectHit) directMatches += 1;
        const exp = isFiltered || state.treeExpanded.has(ctxKey) || (commit.contexts || []).length <= 6;
        rootUl.appendChild(buildTreeBranch(ctx.name || ctx.id, "context", ctx.id, null, ctx.id, ctx, ctxKey, exp, childLis, [
          el("span", { className: "pill pill-amber", text: `${ctx.populated_files || 0}/${ctx.files || 0} files` }),
          el("span", { className: "pill pill-slate", text: `${ctx.loc || 0} LOC` }),
        ], q));
      }
    }

    container.appendChild(rootUl);
    const treeCountEl = document.getElementById("tree-count");
    treeCountEl.textContent = isFiltered
      ? `${directMatches} matches · ${visibleNodes} visible (incl. ancestors)`
      : `${visibleNodes} nodes`;
    treeCountEl.title = `${visibleNodes} visible nodes`;
  }

  const TREE_BADGE_TITLES = {
    CON: "Context (bounded domain package)",
    MOD: "Module (source file)",
    CLS: "Class / Interface / Struct",
    FN: "Function",
    MTH: "Method",
  };

  function buildTreeBranch(label, kind, id, modId, ctxId, data, key, expanded, children, badges, query, dimmed) {
    const isSel = state.selected && state.selected.id === id;
    const badgeCode = kind.slice(0, 3).toUpperCase();
    const toggleBtn = el("button", {
      type: "button",
      className: "tree-toggle",
      "aria-label": expanded ? `Collapse ${label}` : `Expand ${label}`,
      text: children.length ? (expanded ? "▼" : "▶") : "·",
      onClick: (e) => {
        e.stopPropagation();
        if (state.treeExpanded.has(key)) state.treeExpanded.delete(key);
        else state.treeExpanded.add(key);
        renderTree();
      },
    });
    const nameSpan = el("span", { className: "tree-name" });
    appendHighlightedText(nameSpan, label, query);
    const row = el("div", {
      className: `tree-row${isSel ? " is-selected" : ""}${dimmed ? " is-dimmed-attention" : ""}`,
      onClick: () => selectEntity({ kind, id, name: label, module: modId, context: ctxId, data }),
    }, toggleBtn, el("span", { className: "pill pill-slate", title: TREE_BADGE_TITLES[badgeCode] || kind, text: badgeCode }), nameSpan, el("span", { className: "tree-badges" }, badges));
    const li = el("li", { role: "treeitem", "aria-expanded": String(expanded) }, row);
    if (expanded && children.length) li.appendChild(el("ul", { className: "tree-children", role: "group" }, children));
    return li;
  }

  function buildTreeLeaf(label, kind, id, modId, ctxId, data, badges, query) {
    const isSel = state.selected && state.selected.id === id;
    const badgeCode = kind === "method" ? "MTH" : (kind === "function" ? "FN" : kind.slice(0, 3).toUpperCase());
    const nameSpan = el("span", { className: "tree-name" });
    appendHighlightedText(nameSpan, label, query);
    return el("li", { role: "treeitem" },
      el("div", {
        className: `tree-row${isSel ? " is-selected" : ""}`,
        onClick: () => selectEntity({ kind, id, name: label, module: modId, context: ctxId, data }),
      }, el("span", { className: "tree-toggle", text: "•" }), el("span", { className: "pill pill-slate", title: TREE_BADGE_TITLES[badgeCode] || kind, text: badgeCode }), nameSpan, el("span", { className: "tree-badges" }, badges))
    );
  }

  // ── Tab 5: D3 Analytics & Symbol Lineage ────────────────────────────────────
  function renderAnalytics() {
    renderEvolutionChart();
    renderHotspotScatter();
    renderLineageTable();
    renderCommitsList();
  }

  function renderCommitsList() {
    const listEl = document.getElementById("commits-list");
    const countEl = document.getElementById("commits-result-count");
    const authorSel = document.getElementById("commits-author-filter");
    if (!listEl) return;
    clear(listEl);

    const activeIndices = getActiveBranchIndices();
    const branchCommits = activeIndices
      .map((globalIdx, pos) => ({ commit: commits[globalIdx], globalIdx, pos }))
      .filter((entry) => Boolean(entry.commit));

    if (authorSel) {
      const prevAuthor = state.commitsAuthorFilter || "all";
      const authors = Array.from(
        new Set(branchCommits.map((e) => String(e.commit.author || e.commit.author_name || "Unknown")))
      ).sort((a, b) => a.localeCompare(b));
      clear(authorSel);
      authorSel.appendChild(el("option", { value: "all", text: "All authors" }));
      for (const a of authors) {
        authorSel.appendChild(el("option", { value: a, text: a }));
      }
      state.commitsAuthorFilter = authors.includes(prevAuthor) ? prevAuthor : "all";
      authorSel.value = state.commitsAuthorFilter;
    }

    const filteredSet = new Set(
      filterCommitsList(
        branchCommits.map((e) => e.commit),
        state.commitsFilter,
        state.commitsAuthorFilter
      )
    );
    const matchedEntries = branchCommits.filter((e) => filteredSet.has(e.commit)).reverse();

    if (countEl) {
      countEl.textContent = `${matchedEntries.length} of ${branchCommits.length} commits`;
    }
    if (!matchedEntries.length) {
      listEl.appendChild(el("div", {
        className: "empty-state",
        text: "No commits match the current filter.",
      }));
      return;
    }

    for (const entry of matchedEntries) {
      const c = entry.commit;
      const author = String(c.author || c.author_name || "Unknown");
      const sha = String(c.short_sha || (c.sha || "").slice(0, 7));
      const dateStr = formatHumanDate(c.iso_date, c.file_ts);
      const refs = Array.isArray(c.refs) ? c.refs : [];
      const waveTag = typeof detectCommitWave === "function" ? detectCommitWave(c) : "";
      const delta = getCommitDeltaCounts(c);
      const files = getCommitChangedFiles(c);
      const isActive = entry.globalIdx === state.commitIndex;

      const jumpToSnapshot = (targetModPath) => {
        state.branchPos = entry.pos;
        state.commitIndex = entry.globalIdx;
        state.diffCache = null;
        if (targetModPath) {
          const mods = (c && c.modules) || [];
          const found = mods.find(
            (m) => m.repo_path === targetModPath || m.id === targetModPath || m.module_name === targetModPath
          );
          if (found) {
            state.showRulesInInspector = false;
            state.showCyclesInInspector = false;
            state.selectedEdge = null;
            state.selected = {
              kind: "module",
              id: found.id,
              name: found.short_name || found.module_name || found.id,
              module: found.id,
              context: found.context,
              data: found,
            };
            if (!state.inspectorOpen) toggleInspector(true);
          }
        }
        renderAll();
      };

      const pills = [
        el("span", { className: isActive ? "pill pill-dark" : "pill pill-slate", text: `#${entry.pos + 1}` }),
        el("code", { className: "pill pill-slate", text: sha }),
        dateStr ? el("span", { className: "commit-ts", text: dateStr }) : null,
        el("span", { className: "commit-row-author", text: author }),
        waveTag && waveTag !== "M" ? el("span", { className: "pill pill-blue", text: waveTag }) : null,
        ...refs.map((r) => el("span", { className: "pill pill-purple", text: String(r) })),
        el("span", { className: "commit-delta", text: `+${delta.added} / ~${delta.modified} / -${delta.removed}` }),
      ];

      const header = el("div", { className: "commit-row-header" },
        el("div", { className: "commit-row-meta" }, pills),
        el("button", {
          type: "button",
          className: isActive ? "btn btn-sm btn-active" : "btn btn-sm",
          text: "Jump to snapshot",
          onClick: () => jumpToSnapshot(null),
        })
      );

      const children = [
        header,
        el("div", { className: "commit-row-subject", text: c.subject || "(no subject)" }),
      ];

      if (files.length > 0) {
        const fileItems = files.map((f) => {
          const badgeCls = `change-badge change-badge-${f.status.toLowerCase()}`;
          const labelNode = f.isSource
            ? el("button", {
                type: "button",
                className: "commit-file-btn",
                text: f.path,
                onClick: () => jumpToSnapshot(f.path),
              })
            : el("span", { className: "mono", text: f.path });
          return el("li", { className: "commit-file-item" },
            el("span", { className: badgeCls, text: f.status }),
            labelNode
          );
        });
        children.push(
          el("details", { className: "commit-files-details" },
            el("summary", { text: `Changed Files (${files.length})` }),
            el("ul", { className: "commit-files-list" }, fileItems)
          )
        );
      }

      listEl.appendChild(el("article", { className: `commit-row${isActive ? " is-active" : ""}` }, children));
    }
  }

  function renderEvolutionChart() {
    const svg = document.getElementById("evolution-svg");
    clear(svg);
    const activeIndices = getActiveBranchIndices();
    const branchCommits = activeIndices.map((idx) => commits[idx]).filter(Boolean);
    if (!branchCommits.length || !d3Lib) return;
    const W = 600;
    const H = 265;
    const m = { top: 30, right: 54, bottom: 38, left: 50 };
    const pw = W - m.left - m.right;
    const ph = H - m.top - m.bottom;
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);

    const x = d3Lib.scaleBand().domain(branchCommits.map((c) => String(c.index))).range([0, pw]).padding(0.25);
    const ySym = d3Lib.scaleLinear().domain([0, Math.max(1, d3Lib.max(branchCommits, (c) => (c.metrics && c.metrics.total_symbols) || 0) || 1)]).nice().range([ph, 0]);
    const yLoc = d3Lib.scaleLinear().domain([0, Math.max(1, d3Lib.max(branchCommits, (c) => (c.metrics && c.metrics.total_loc) || 0) || 1)]).nice().range([ph, 0]);
    const yTst = d3Lib.scaleLinear().domain([0, Math.max(1, d3Lib.max(branchCommits, (c) => (c.metrics && c.metrics.total_tests) || 0) || 1)]).nice().range([ph, 0]);

    const jumpToCommit = (c) => {
      const pos = activeIndices.indexOf(c.index);
      if (pos >= 0) {
        state.branchPos = pos;
        state.commitIndex = c.index;
        state.diffCache = null;
        renderAll();
      }
    };

    const g = d3Lib.select(svg).append("g").attr("transform", `translate(${m.left},${m.top})`);
    g.append("g").call(d3Lib.axisLeft(ySym).ticks(5)).selectAll("text").attr("font-size", 10);
    g.append("g").attr("transform", `translate(${pw},0)`).call(d3Lib.axisRight(yLoc).ticks(5)).selectAll("text").attr("font-size", 10).attr("fill", "#3b82f6");

    // Explicit axis titles.
    g.append("text").attr("x", pw / 2).attr("y", ph + 30).attr("text-anchor", "middle").attr("font-size", 10.5).attr("fill", "#475569").text("Commit #");
    g.append("text").attr("transform", `translate(-38,${ph / 2}) rotate(-90)`).attr("text-anchor", "middle").attr("font-size", 10.5).attr("fill", "#475569").text("Symbols");
    g.append("text").attr("transform", `translate(${pw + 42},${ph / 2}) rotate(90)`).attr("text-anchor", "middle").attr("font-size", 10.5).attr("fill", "#3b82f6").text("LOC");

    g.selectAll("rect.evo-bar").data(branchCommits).join("rect")
      .attr("class", "evo-bar")
      .attr("x", (c) => x(String(c.index)) || 0)
      .attr("y", (c) => ySym((c.metrics && c.metrics.total_symbols) || 0))
      .attr("width", x.bandwidth())
      .attr("height", (c) => Math.max(0, ph - ySym((c.metrics && c.metrics.total_symbols) || 0)))
      .attr("rx", 3)
      .attr("fill", (c) => c.index === state.commitIndex ? "#1e293b" : "#cbd5e1")
      .style("cursor", "pointer")
      .on("click", (_ev, c) => jumpToCommit(c))
      .append("title").text((c) => {
        const pos = activeIndices.indexOf(c.index);
        return `#${pos + 1} ${c.short_sha}: ${(c.metrics && c.metrics.total_symbols) || 0} sym, ${(c.metrics && c.metrics.total_tests) || 0} tests, ${(c.metrics && c.metrics.total_loc) || 0} LOC`;
      });

    // Vertical dashed milestone annotations for Wave N and ADR-NNNN subjects.
    const milestoneRe = /\b(Wave\s+\d+|ADR-\d{3,4})\b/i;
    const seenMilestones = new Set();
    let lastLabelX = -999;
    for (const c of branchCommits) {
      const mHit = String(c.subject || "").match(milestoneRe);
      if (!mHit) continue;
      const label = mHit[1].replace(/\s+/g, " ");
      if (seenMilestones.has(label.toUpperCase())) continue;
      seenMilestones.add(label.toUpperCase());
      const cx = (x(String(c.index)) || 0) + x.bandwidth() / 2;
      const mg = g.append("g").style("cursor", "pointer").on("click", () => jumpToCommit(c));
      mg.append("line")
        .attr("x1", cx)
        .attr("x2", cx)
        .attr("y1", 0)
        .attr("y2", ph)
        .attr("stroke", "#6366f1")
        .attr("stroke-width", 1)
        .attr("stroke-dasharray", "3 3")
        .attr("opacity", 0.75);
      if (cx - lastLabelX >= 48) {
        mg.append("text")
          .attr("x", cx)
          .attr("y", -8)
          .attr("text-anchor", "middle")
          .attr("font-size", 9)
          .attr("font-weight", 700)
          .attr("fill", "#4338ca")
          .text(label);
        lastLabelX = cx;
      }
      mg.append("title").text(`${label} · ${c.short_sha}: ${c.subject || ""}`);
    }

    const tstLine = d3Lib.line().x((c) => (x(String(c.index)) || 0) + x.bandwidth() / 2).y((c) => yTst((c.metrics && c.metrics.total_tests) || 0));
    const locLine = d3Lib.line().x((c) => (x(String(c.index)) || 0) + x.bandwidth() / 2).y((c) => yLoc((c.metrics && c.metrics.total_loc) || 0));
    g.append("path").datum(branchCommits).attr("fill", "none").attr("stroke", "#22c55e").attr("stroke-width", 2.2).attr("d", tstLine);
    g.append("path").datum(branchCommits).attr("fill", "none").attr("stroke", "#3b82f6").attr("stroke-width", 2.0).attr("stroke-dasharray", "5 3").attr("d", locLine);
    renderEvolutionA11yTable(branchCommits, activeIndices);
  }

  function renderHotspotScatter() {
    const svg = document.getElementById("hotspot-svg");
    const emptyEl = document.getElementById("hotspot-empty");
    const candEl = document.getElementById("hotspot-candidates");
    const ruleSummaryEl = document.getElementById("hotspot-rule-summary");
    clear(svg);
    if (emptyEl) clear(emptyEl);
    if (candEl) clear(candEl);
    const commit = getActiveCommit();
    if (!commit || !d3Lib) return;
    const rules = getActiveHotspotRules();
    if (ruleSummaryEl) {
      ruleSummaryEl.textContent = `Rules: Window ${rules.windowValue} ${rules.windowMode} · Min age ${rules.minAgeCommits} commits (younger never dormant) · Hotspot ≥${rules.hotspotMinRecentChurn} touches & (CC ≥${rules.highCC} or LOC ≥${rules.highLoc}) · Good doc ≥${Math.round(rules.goodDocCov * 100)}%`;
    }
    const churnState = getCommitChurnState(commit);
    if (!churnState.available) {
      svg.hidden = true;
      if (emptyEl) {
        emptyEl.appendChild(el("p", { className: "hotspot-empty-msg", text: churnState.reason }));
        if (workspaceState.serverMode && workspaceState.activeRepoPath) {
          emptyEl.appendChild(el("button", {
            type: "button",
            className: "btn btn-sm",
            text: "Rebuild Index",
            onClick: () => { void loadWorkspaceProject(workspaceState.activeRepoPath, true); },
          }));
        }
        emptyEl.hidden = false;
      }
      return;
    }
    svg.hidden = false;
    if (emptyEl) emptyEl.hidden = true;

    const depsCountMap = computeModuleDependentsMap(commit);
    const catFilter = state.hotspotCategoryFilter || "all";
    const classified = getVisibleModules(commit)
      .filter((mod) => mod.is_populated)
      .map((mod) => ({
        mod,
        cls: classifyModuleHotspotDormancy(mod, commit, depsCountMap.get(mod.id) || 0, rules),
      }))
      .filter((item) => {
        if (state.hotspotHideFrozen && item.cls.category === "declared_frozen") return false;
        if (catFilter !== "all" && item.cls.category !== catFilter) return false;
        return true;
      });
    renderHotspotA11yTable(classified);

    const W = 560;
    const H = 260;
    const m = { top: 24, right: 28, bottom: 38, left: 52 };
    const pw = W - m.left - m.right;
    const ph = H - m.top - m.bottom;
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);

    const maxChurn = Math.max(1, d3Lib.max(classified, (d) => d.cls.recentChurn) || 1);
    const maxCC = Math.max(1, d3Lib.max(classified, (d) => d.mod.complexity_max || 1) || 1);
    const maxLoc = Math.max(1, d3Lib.max(classified, (d) => d.mod.loc || 1) || 1);
    const padY = Math.max(0.5, maxCC * 0.18);
    const x = d3Lib.scaleLinear().domain([0, Math.max(2, Math.ceil(maxChurn * 1.15))]).range([0, pw]);
    const y = d3Lib.scaleLinear().domain([0, maxCC + padY]).range([ph, 0]);
    const rScale = d3Lib.scaleSqrt().domain([0, maxLoc]).range([5, 19]);

    const g = d3Lib.select(svg).append("g").attr("transform", `translate(${m.left},${m.top})`);
    g.append("g").attr("transform", `translate(0,${ph})`).call(d3Lib.axisBottom(x).ticks(Math.min(maxChurn, 6)).tickFormat(d3Lib.format("d"))).selectAll("text").attr("font-size", 10);
    g.append("g").call(d3Lib.axisLeft(y).ticks(5)).selectAll("text").attr("font-size", 10);
    g.append("text").attr("x", pw / 2).attr("y", ph + 30).attr("text-anchor", "middle").attr("font-size", 10.5).attr("fill", "#475569").text("Recent Churn (window touches)");
    g.append("text").attr("transform", `translate(-38,${ph / 2}) rotate(-90)`).attr("text-anchor", "middle").attr("font-size", 10.5).attr("fill", "#475569").text("Max CC");

    g.selectAll("circle").data(classified).join("circle")
      .attr("cx", (d) => x(d.cls.recentChurn))
      .attr("cy", (d) => y(d.mod.complexity_max || 0))
      .attr("r", (d) => rScale(d.mod.loc || 1))
      .attr("fill", (d) => hotspotCategoryStyle(d.cls.category).fill)
      .attr("stroke", (d) => hotspotCategoryStyle(d.cls.category).stroke)
      .attr("stroke-width", 1.8)
      .attr("stroke-dasharray", (d) => {
        const missingDocs = (d.mod.docstring_coverage || 0) < 0.01;
        const missingTests = !(d.mod.mapped_tests && d.mod.mapped_tests.length);
        return (missingDocs || missingTests) ? "4 2" : "none";
      })
      .attr("opacity", 0.9)
      .style("cursor", "pointer")
      .on("click", (_ev, d) => selectEntity({ kind: "module", id: d.mod.id, name: d.mod.short_name || d.mod.module_name, module: d.mod.id, context: d.mod.context, data: d.mod }))
      .append("title").text((d) => {
        const ccInfo = formatModuleCC(d.mod);
        const ccDesc = ccInfo.available ? `${ccInfo.sumText}, ${ccInfo.maxText}` : "CC N/A";
        const caveatPart = d.cls.caveat ? ` | ${d.cls.caveat}` : "";
        return `${d.mod.module_name} [${d.cls.label}]: ${d.cls.predicates.join(", ")}, ${ccDesc}${caveatPart}`;
      });

    if (candEl) {
      const catRank = {
        hotspot_candidate: 0,
        risk_dormancy_candidate: 1,
        structural_orphan_candidate: 2,
        stable_foundation_candidate: 3,
        dormant_other: 4,
        declared_frozen: 5,
        active_normal: 6,
      };
      const ranked = classified.slice().sort((a, b) => {
        const ra = catRank[a.cls.category] !== undefined ? catRank[a.cls.category] : 9;
        const rb = catRank[b.cls.category] !== undefined ? catRank[b.cls.category] : 9;
        if (ra !== rb) return ra - rb;
        const sa = a.cls.recentChurn * Math.max(1, a.mod.complexity_max || 1);
        const sb = b.cls.recentChurn * Math.max(1, b.mod.complexity_max || 1);
        return sb - sa;
      });

      if (!ranked.length) {
        candEl.appendChild(el("p", { className: "hotspot-empty-msg", text: "No modules match the active category filter." }));
      } else {
        for (const item of ranked.slice(0, 40)) {
          const st = hotspotCategoryStyle(item.cls.category);
          const attForCat = item.cls.category === "hotspot_candidate"
            ? "hotspots"
            : item.cls.category === "risk_dormancy_candidate"
              ? "risk_dormancy"
              : item.cls.category === "structural_orphan_candidate"
                ? "orphans"
                : "all";
          candEl.appendChild(el("div", { className: "hotspot-candidate-card" },
            el("div", { className: "hotspot-candidate-head" },
              el("span", { className: "hotspot-candidate-name", text: item.mod.short_name || item.mod.module_name }),
              el("span", { className: `pill ${st.pill}`, text: item.cls.badge || item.cls.label })
            ),
            el("div", { className: "hotspot-candidate-metrics" },
              el("span", { className: "pill pill-slate", text: `Recent ${item.cls.recentChurn}` }),
              el("span", { className: "pill pill-blue", text: `CC ${item.mod.complexity_max || 0}` }),
              el("span", { className: "pill pill-slate", text: `${item.mod.loc || 0} LOC` }),
              el("span", { className: "pill pill-slate", text: `${item.cls.dependentsCount} deps` })
            ),
            el("div", { className: "hotspot-candidate-predicates", text: item.cls.predicates.join(" · ") }),
            item.cls.caveat ? el("div", { className: "hotspot-candidate-caveat", text: item.cls.caveat }) : null,
            el("div", { className: "hotspot-candidate-actions" },
              el("button", {
                type: "button",
                className: "btn btn-sm",
                text: "View in Blueprint",
                onClick: () => {
                  state.scope = { context: item.mod.context || null, module: null, cls: null };
                  state.zoomLevel = 1;
                  state.lens = "hotspots";
                  state.attentionFilter = attForCat;
                  const lensSel = document.getElementById("lens-select");
                  if (lensSel) lensSel.value = "hotspots";
                  const attSel = document.getElementById("attention-filter-select");
                  if (attSel) attSel.value = attForCat;
                  document.querySelectorAll(".zoom-btn").forEach((b) => {
                    b.setAttribute("aria-pressed", String(Number(b.dataset.zoom) === 1));
                  });
                  activateTab("panel-graph");
                  selectEntity({
                    kind: "module",
                    id: item.mod.id,
                    name: item.mod.short_name || item.mod.module_name,
                    module: item.mod.id,
                    context: item.mod.context,
                    data: item.mod,
                  });
                },
              })
            )
          ));
        }
      }
    }
  }

  function renderLineageTable() {
    const tbody = document.getElementById("lineage-tbody");
    const summaryEl = document.getElementById("lineage-scope-summary");
    const resultCountEl = document.getElementById("lineage-result-count");
    const paginationEl = document.getElementById("lineage-pagination");
    clear(tbody);
    const q = state.lineageFilter;
    const stFilter = state.lineageState;
    const activeIndices = getActiveBranchIndices();
    const activeSet = new Set(activeIndices);
    const allEntries = Object.values(lineageMap);
    const allBranchesTotal = allEntries.length;
    let branchActive = 0;
    let branchRemoved = 0;
    let branchRenamed = 0;
    const rows = [];

    for (const item of allEntries) {
      const history = Array.isArray(item.history) ? item.history : [];
      const matching = history.filter((h) => activeSet.has(h.index));
      if (!matching.length) continue;

      const firstEv = matching[0];
      const lastEv = matching[matching.length - 1];
      const rawChange = String(lastEv.change || "").toLowerCase();
      const st = rawChange === "removed" ? "removed" : (rawChange === "renamed" ? "renamed" : "active");
      if (st === "removed") branchRemoved += 1;
      else if (st === "renamed") branchRenamed += 1;
      else branchActive += 1;

      if (stFilter !== "all" && st !== stFilter) continue;

      const summaryText = lastEv.subject || lastEv.change || item.summary || item.last_subject || "";
      if (q && !`${item.module} ${item.kind} ${item.symbol} ${summaryText}`.toLowerCase().includes(q)) continue;

      rows.push({
        item,
        firstEv,
        lastEv,
        st,
        summaryText,
        firstDate: formatHumanDate(firstEv.iso_date, firstEv.ts) || "",
        lastDate: formatHumanDate(lastEv.iso_date, lastEv.ts) || "",
      });
    }

    const col = state.lineageSortCol || "last";
    const dir = state.lineageSortDir === "asc" ? 1 : -1;
    rows.sort((a, b) => {
      if (col === "module") return dir * String(a.item.module || "").localeCompare(String(b.item.module || ""));
      if (col === "kind") return dir * String(a.item.kind || "").localeCompare(String(b.item.kind || ""));
      if (col === "symbol") return dir * String(a.item.symbol || "").localeCompare(String(b.item.symbol || ""));
      if (col === "state") return dir * a.st.localeCompare(b.st);
      if (col === "created") return dir * ((a.firstEv.index || 0) - (b.firstEv.index || 0));
      return dir * ((a.lastEv.index || 0) - (b.lastEv.index || 0));
    });

    const filteredTotal = rows.length;
    const limit = state.lineageLimit || 100;
    const visibleRows = rows.slice(0, limit);

    for (const r of visibleRows) {
      const badgeCls = r.st === "removed" ? "pill-rose" : (r.st === "renamed" ? "pill-purple" : "pill-green");
      const firstSha = r.firstEv.sha ? String(r.firstEv.sha).slice(0, 7) : "";
      const lastSha = r.lastEv.sha ? String(r.lastEv.sha).slice(0, 7) : "";
      const firstCell = r.firstDate && firstSha ? `${r.firstDate} · ${firstSha}` : (r.firstDate || firstSha);
      const lastCell = r.lastDate && lastSha ? `${r.lastDate} · ${lastSha}` : (r.lastDate || lastSha);
      tbody.appendChild(el("tr", { onClick: () => jumpToLineageItem(r.item, r.lastEv.index) },
        el("td", { className: "mono", text: r.item.module || "" }),
        el("td", {}, el("span", { className: "pill pill-slate", text: r.item.kind || "" })),
        el("td", { className: "mono", text: r.item.symbol || "" }),
        el("td", {}, el("span", { className: `pill ${badgeCls}`, text: r.st })),
        el("td", { className: "mono", text: firstCell }),
        el("td", { className: "mono", text: lastCell }),
        el("td", { text: trunc(r.summaryText, 60) })
      ));
    }

    document.querySelectorAll("#lineage-table thead th[data-sort]").forEach((th) => {
      const active = th.dataset.sort === col;
      th.setAttribute("aria-sort", active ? (dir === 1 ? "ascending" : "descending") : "none");
    });

    if (resultCountEl) {
      resultCountEl.textContent = `Showing ${visibleRows.length} of ${filteredTotal} matches`;
    }
    if (paginationEl) {
      paginationEl.hidden = filteredTotal <= visibleRows.length;
      const moreBtn = document.getElementById("btn-lineage-show-more");
      if (moreBtn && filteredTotal > visibleRows.length) {
        moreBtn.textContent = `Show more (${filteredTotal - visibleRows.length} remaining)`;
      }
    }

    if (summaryEl) {
      clear(summaryEl);
      const activeCommit = getActiveCommit();
      const snapshotSym = (activeCommit && activeCommit.metrics && activeCommit.metrics.total_symbols) || 0;
      const branchTotal = branchActive + branchRemoved + branchRenamed;
      summaryEl.appendChild(el("span", {
        className: "pill pill-blue",
        title: "Active classes, methods, functions, and type aliases in this commit snapshot",
        text: `Snapshot: ${snapshotSym} callables/types`,
      }));
      summaryEl.appendChild(el("span", {
        className: "pill pill-green",
        title: "Includes classes, methods, functions, fields, and constants across active branch history",
        text: `Branch (${state.activeBranch}): ${branchTotal} tracked (${branchActive} active · ${branchRemoved} removed · ${branchRenamed} renamed)`,
      }));
      summaryEl.appendChild(el("span", {
        className: "pill pill-slate",
        text: `All branches: ${allBranchesTotal} lineage entries`,
      }));
    }
  }

  function jumpToLineageItem(item, targetIndex) {
    const idx = typeof targetIndex === "number" ? targetIndex : item.last_index;
    const activeIndices = getActiveBranchIndices();
    const pos = activeIndices.indexOf(idx);
    if (pos >= 0) {
      state.branchPos = pos;
      state.commitIndex = idx;
      state.diffCache = null;
      renderTimeBar();
    } else if (typeof idx === "number" && idx >= 0 && idx < commits.length) {
      state.commitIndex = idx;
      state.diffCache = null;
      renderTimeBar();
    }
    const c = getActiveCommit();
    if (!c) return;
    const mod = (c.modules || []).find((m) => m.module_name === item.module || m.id === item.module);
    if (mod) selectEntity({ kind: "module", id: mod.id, name: mod.short_name || mod.module_name, module: mod.id, context: mod.context, data: mod });
  }

  // ── Right-Hand Zoom-4 Leaf Inspector ────────────────────────────────────────
  function getBlastCounts(targetId) {
    if (cyInstance) {
      const node = cyInstance.getElementById(targetId);
      if (node && node.length) {
        return { up: node.predecessors("node[!isGroup]").length, down: node.successors("node[!isGroup]").length };
      }
    }
    const c = getActiveCommit();
    if (!c) return { up: 0, down: 0 };
    const edges = [];
    for (const k of ["context_deps", "module_deps", "class_relations", "call_edges", "raise_edges"]) {
      for (const e of ((c.edges && c.edges[k]) || [])) edges.push([e.source || e[0], e.target || e[1]]);
    }
    let up = 0;
    let down = 0;
    for (const [s, t] of edges) {
      if (t === targetId) up += 1;
      if (s === targetId) down += 1;
    }
    return { up, down };
  }

  function renderDocumentReaderPanel(body, docId) {
    const resolved = resolveDocRecord(docId);
    const doc = resolved.doc;
    const isHighlightingThis = state.lens === "adr" && normalizeDocId(state.adrRef) === resolved.docId;

    const headerActions = el("div", { className: "doc-reader-header" },
      el("button", {
        type: "button",
        id: "btn-doc-back",
        className: "btn btn-sm",
        text: "← Back",
        onClick: () => closeDocumentReader(),
      }),
      el("button", {
        type: "button",
        id: "btn-doc-highlight-lens",
        className: `btn btn-sm${isHighlightingThis ? " btn-active" : ""}`,
        "aria-pressed": String(isHighlightingThis),
        text: isHighlightingThis ? "Clear ADR Lens" : "Highlight on Graph (ADR Lens)",
        onClick: () => {
          if (isHighlightingThis) {
            state.lens = (state.docReturnState && state.docReturnState.lens) || "architecture";
            state.adrRef = (state.docReturnState && state.docReturnState.adrRef) || "";
            const lensSel = document.getElementById("lens-select");
            const adrSel = document.getElementById("adr-select");
            const adrLabel = document.getElementById("adr-select-label");
            const adrReaderBtn = document.getElementById("btn-open-adr-reader");
            const showAdr = state.lens === "adr";
            if (lensSel) lensSel.value = state.lens;
            if (adrSel) adrSel.hidden = !showAdr;
            if (adrLabel) adrLabel.hidden = !showAdr;
            if (adrReaderBtn) adrReaderBtn.hidden = !showAdr || !state.adrRef;
            renderActivePanel();
            renderInspector();
          } else {
            openDocumentReader(resolved.docId, { highlightInLens: true });
          }
        },
      })
    );

    const safeDocHref = buildSafeEditorHref(repoRoot, doc && doc.path, 1, getConfiguredEditorUriTemplate());
    if (safeDocHref) {
      headerActions.appendChild(el("a", {
        className: "btn btn-sm insp-link",
        href: safeDocHref,
        text: "Open Source",
      }));
    }
    headerActions.appendChild(el("button", {
      type: "button",
      className: "btn btn-sm",
      text: "Pin to Notebook",
      onClick: () => {
        pinToInvestigationNotebook({
          kind: "ref",
          id: resolved.docId,
          label: `${resolved.docId}${doc && doc.title ? ` — ${doc.title}` : ""}`,
          path: doc && doc.path ? String(doc.path) : "",
        });
      },
    }));
    body.appendChild(headerActions);

    const kindLabel = resolved.docId.startsWith("SPEC-") ? "SPEC" : "ADR";
    body.appendChild(el("div", { className: "doc-reader-meta" },
      el("div", { className: "pill-list" },
        el("span", { className: "pill pill-purple", text: kindLabel }),
        el("span", { className: "pill pill-dark mono", text: resolved.docId }),
        doc && doc.status ? el("span", { className: "pill pill-green", text: String(doc.status) }) : null,
        doc && doc.date ? el("span", { className: "pill pill-slate", text: formatHumanDate(doc.date, 0) || String(doc.date) }) : null
      ),
      doc && doc.title ? el("h3", { className: "doc-reader-meta-title", text: String(doc.title) }) : null,
      resolved.expectedPath ? el("div", { className: "doc-reader-meta-path", text: resolved.expectedPath }) : null
    ));

    if (!doc || !doc.body) {
      const rebuildBtn = (workspaceState.serverMode && workspaceState.activeRepoPath)
        ? el("button", {
            type: "button",
            className: "btn btn-sm btn-active",
            text: "Rebuild Index",
            onClick: () => { void loadWorkspaceProject(workspaceState.activeRepoPath, true); },
          })
        : null;
      body.appendChild(el("div", { className: "doc-unavailable-card" },
        el("strong", { text: "Document body unavailable in this cached snapshot" }),
        resolved.expectedPath ? el("span", { className: "mono", text: `Expected path: ${resolved.expectedPath}` }) : null,
        el("span", { text: `Document content unavailable for ${resolved.docId}. Rebuild index to embed ADR/SPEC documents in the atlas payload.` }),
        rebuildBtn
      ));
    }

    if (resolved.linkedContexts.length || resolved.linkedModules.length) {
      const linksList = el("div", { className: "pill-list" });
      for (const ctx of resolved.linkedContexts) {
        linksList.appendChild(el("button", {
          type: "button",
          className: "pill pill-blue pill-btn",
          text: `ctx: ${ctx.name || ctx.id}`,
          onClick: () => selectEntity({ kind: "context", id: ctx.id, name: ctx.name || ctx.id, context: ctx.id, module: null, data: ctx }),
        }));
      }
      for (const mod of resolved.linkedModules) {
        linksList.appendChild(el("button", {
          type: "button",
          className: "pill pill-teal pill-btn",
          text: `mod: ${mod.short_name || mod.module_name || mod.id}`,
          onClick: () => selectEntity({ kind: "module", id: mod.id, name: mod.short_name || mod.module_name || mod.id, module: mod.id, context: mod.context, data: mod }),
        }));
      }
      body.appendChild(el("div", { className: "insp-section" },
        el("h4", { className: "insp-section-title", text: "Linked Contexts & Modules" }),
        linksList
      ));
    }

    if (resolved.linkedCommits.length) {
      const commitUl = el("ul", { className: "history-list" });
      for (const c of resolved.linkedCommits.slice().reverse().slice(0, 8)) {
        commitUl.appendChild(el("li", {}, el("button", {
          type: "button",
          className: "btn history-btn",
          onClick: () => {
            const pos = getActiveBranchIndices().indexOf(c.index);
            if (pos >= 0) {
              state.branchPos = pos;
              state.commitIndex = c.index;
              state.diffCache = null;
              renderAll();
            }
          },
        },
        el("span", { className: "pill pill-slate mono", text: c.short_sha || String(c.sha || "").slice(0, 7) }),
        el("span", { className: "commit-subj", text: c.subject || "" }))));
      }
      body.appendChild(el("div", { className: "insp-section" },
        el("h4", { className: "insp-section-title", text: "Linked Commits" }),
        commitUl
      ));
    }

    if (doc && doc.body) {
      body.appendChild(renderSafeMarkdown(doc.body));
    }
  }

  function collectCallersForSymbol(commit, sel) {
    if (!commit || !sel) return [];
    const byId = new Map();
    const indexRecord = (rec) => {
      if (rec && rec.id) byId.set(rec.id, rec);
    };
    const allCallables = [];
    for (const m of commit.modules || []) {
      for (const cls of m.classes || []) {
        indexRecord({ id: cls.id, name: cls.name, module: m.id, context: m.context, kind: "class", data: cls });
        for (const meth of cls.methods || []) {
          const rec = { id: meth.id, name: `${cls.name}.${meth.name}`, shortName: meth.name, module: m.id, context: m.context, kind: "method", data: meth };
          indexRecord(rec);
          allCallables.push(rec);
        }
      }
      for (const fn of m.functions || []) {
        const rec = { id: fn.id, name: fn.name, shortName: fn.name, module: m.id, context: m.context, kind: "function", data: fn };
        indexRecord(rec);
        allCallables.push(rec);
      }
    }

    const callers = new Map();
    const edges = (commit.edges && commit.edges.call_edges) || [];
    for (const e of edges) {
      const s = e.source || e[0];
      const t = e.target || e[1];
      if (t === sel.id && s !== sel.id) {
        const rec = byId.get(s);
        if (rec) callers.set(rec.id, rec);
      }
    }

    const targetShort = String(sel.name || "").split(".").pop();
    if (targetShort) {
      for (const rec of allCallables) {
        if (rec.id === sel.id || callers.has(rec.id)) continue;
        const calls = (rec.data && Array.isArray(rec.data.calls)) ? rec.data.calls : [];
        if (calls.some((cal) => String(cal || "").split(".").pop() === targetShort)) {
          callers.set(rec.id, rec);
        }
      }
    }
    return Array.from(callers.values());
  }

  function classifySymbolCalls(commit, rawCalls) {
    const resolved = [];
    const external = [];
    const declared = new Map();
    for (const m of (commit && commit.modules) || []) {
      for (const cls of m.classes || []) {
        declared.set(cls.name, { kind: "class", id: cls.id, name: cls.name, module: m.id, context: m.context, data: cls });
        for (const meth of cls.methods || []) {
          declared.set(meth.name, { kind: "method", id: meth.id, name: meth.name, module: m.id, context: m.context, data: meth });
          declared.set(`${cls.name}.${meth.name}`, { kind: "method", id: meth.id, name: meth.name, module: m.id, context: m.context, data: meth });
        }
      }
      for (const fn of m.functions || []) {
        declared.set(fn.name, { kind: "function", id: fn.id, name: fn.name, module: m.id, context: m.context, data: fn });
      }
    }
    const seen = new Set();
    for (const raw of rawCalls || []) {
      const name = String(raw || "").trim();
      if (!name || seen.has(name)) continue;
      seen.add(name);
      const short = name.split(".").pop();
      const target = declared.get(name) || declared.get(short);
      if (target) resolved.push({ name, target });
      else external.push(name);
    }
    return { resolved, external };
  }

  function buildEmptyInspectorGuidance() {
    const guidance = {
      "panel-graph": {
        title: "Blueprint Graph Inspector",
        copy: "Click any Context, Module, Class, or Function node to inspect contracts, dependencies, and source. Double-click a node to drill down to the next Z-level.",
      },
      "panel-treemap": {
        title: "Treemap Inspector",
        copy: "Click a tile to inspect its metrics and dependencies, or drill down through Context → Module → Symbol scopes.",
      },
      "panel-dsm": {
        title: "DSM Matrix Inspector",
        copy: "Hover cells for row/column crosshairs and click any matrix cell to inspect that Context or Module and its dependency structure.",
      },
      "panel-tree": {
        title: "Forest-to-Leaf Tree Inspector",
        copy: "Click any tree item (CON, MOD, CLS, FN, MTH) to inspect its contracts, callers, callees, mapped tests, and source code.",
      },
      "panel-analytics": {
        title: "Analytics & Lineage Inspector",
        copy: "Click a commit bar in Evolution, a hotspot scatter bubble, or a row in the Symbol Lineage Ledger to inspect details and history.",
      },
    };
    const info = guidance[state.activeTab] || {
      title: "Select a node or symbol",
      copy: "Click any Context, Module, Class, Method, or Function across Blueprint Graph, Treemap, DSM Matrix, Tree, or Lineage to inspect its contracts, blast radius, commit history, and source code.",
    };
    return el("div", { className: "empty-state" },
      el("p", { className: "empty-title", text: info.title }),
      el("p", { className: "empty-copy", text: info.copy })
    );
  }

  function formatDocFieldText(val) {
    if (Array.isArray(val)) return val.map((x) => String(x)).filter(Boolean).join(" · ");
    return String(val || "").trim();
  }

  function renderEdgeInspector(body, edgeData, commit) {
    if (!edgeData) return;
    const modById = new Map(((commit && commit.modules) || []).map((m) => [m.id, m]));
    const ctxById = new Map(((commit && commit.contexts) || []).map((c) => [c.id, c]));
    const resolveLabel = (id) => {
      if (ctxById.has(id)) return ctxById.get(id).name || id;
      if (modById.has(id)) return modById.get(id).short_name || modById.get(id).module_name || id;
      return String(id || "");
    };
    const sourceName = resolveLabel(edgeData.source);
    const targetName = resolveLabel(edgeData.target);
    const evidences = Array.isArray(edgeData.evidences) ? edgeData.evidences : [];
    const weight = Number(edgeData.weight || evidences.length || 1);
    const modPairs = Number(edgeData.modulePairs || 0);

    const ruleEval = getRuleEvaluationSummary(commit);
    const edgeKey = `${edgeData.source}->${edgeData.target}`;
    const ruleCls = getRuleClassificationForEdge(edgeKey, ruleEval);
    const headPills = [
      el("span", { className: "pill pill-dark", text: "EDGE" }),
      el("span", { className: "pill pill-blue", text: edgeData.edgeKind || "dependency" }),
      el("span", { className: `pill ${ruleCls.pillClass}`, text: ruleCls.label }),
      edgeData.isCycle ? el("span", { className: "pill pill-rose", text: "CYCLE PARTICIPANT" }) : null,
      edgeData.isInternal === true ? el("span", { className: "pill pill-slate", text: "Internal" }) : null,
      edgeData.isInternal === false ? el("span", { className: "pill pill-blue", text: "Cross-context" }) : null,
    ];

    const summaryLine = edgeData.edgeKind === "context" && modPairs > 0
      ? `${weight} concrete imports across ${modPairs} module pairs`
      : `${weight} concrete import record${weight === 1 ? "" : "s"}`;

    const actionRow = el("div", { className: "insp-actions" },
      el("button", {
        type: "button",
        className: "btn btn-sm",
        text: "← Back to node",
        onClick: () => {
          state.selectedEdge = null;
          renderScopeControls();
          renderInspector();
        },
      }),
      el("button", {
        type: "button",
        className: "btn btn-sm",
        text: `Inspect ${trunc(sourceName, 16)}`,
        onClick: () => {
          const isCtx = ctxById.has(edgeData.source);
          const rec = isCtx ? ctxById.get(edgeData.source) : modById.get(edgeData.source);
          if (rec) {
            selectEntity({
              kind: isCtx ? "context" : "module",
              id: rec.id,
              name: resolveLabel(rec.id),
              module: isCtx ? null : rec.id,
              context: isCtx ? rec.id : rec.context,
              data: rec,
            });
          }
        },
      }),
      el("button", {
        type: "button",
        className: "btn btn-sm",
        text: `Inspect ${trunc(targetName, 16)}`,
        onClick: () => {
          const isCtx = ctxById.has(edgeData.target);
          const rec = isCtx ? ctxById.get(edgeData.target) : modById.get(edgeData.target);
          if (rec) {
            selectEntity({
              kind: isCtx ? "context" : "module",
              id: rec.id,
              name: resolveLabel(rec.id),
              module: isCtx ? null : rec.id,
              context: isCtx ? rec.id : rec.context,
              data: rec,
            });
          }
        },
      })
    );

    if (edgeData.edgeKind === "context") {
      actionRow.appendChild(el("button", {
        type: "button",
        className: "btn btn-sm btn-active",
        text: "Open producing modules in Z1",
        onClick: () => {
          state.scope = { context: edgeData.source, module: null, cls: null };
          state.selectedEdge = null;
          setSemanticZoom(1);
        },
      }));
    }
    actionRow.appendChild(el("button", {
      type: "button",
      className: "btn btn-sm",
      text: "Simulate Cut",
      onClick: () => {
        const edgeScope = edgeData.edgeKind === "context" ? "contexts" : "modules";
        state.simScope = edgeScope;
        state.simOp = "cut_edge";
        state.simEdgeSource = String(edgeData.source || "");
        state.simEdgeTarget = String(edgeData.target || "");
        state.investigateMode = "simulate";
        const invTab = document.getElementById("tab-investigate");
        if (invTab) activateTab(invTab);
      },
    }));
    actionRow.appendChild(el("button", {
      type: "button",
      className: "btn btn-sm",
      text: "Pin to Notebook",
      onClick: () => {
        pinToInvestigationNotebook({
          kind: "edge",
          source: String(edgeData.source || ""),
          target: String(edgeData.target || ""),
          scope: edgeData.edgeKind === "context" ? "contexts" : "modules",
          label: `${sourceName} → ${targetName}`,
          weight,
        });
      },
    }));

    body.appendChild(el("div", { className: "insp-head-card" },
      el("div", { className: "pill-list" }, headPills),
      el("h3", { className: "insp-name", text: `${sourceName} → ${targetName}` }),
      el("div", { className: "insp-meta", text: `${sourceName} imports / depends on ${targetName} · ${summaryLine}` }),
      ruleCls.ruleName
        ? el("div", { className: "rule-item-meta", text: `Rule: ${ruleCls.ruleName}${ruleCls.ruleSource ? ` (${ruleCls.ruleSource})` : ""}` })
        : null,
      actionRow
    ));

    const listEl = el("div", { className: "edge-evidence-list" });
    if (!evidences.length) {
      listEl.appendChild(el("div", {
        className: "ctx-doc-card is-undeclared",
        text: "No line-level import evidence recorded for this edge.",
      }));
    } else {
      for (const ev of evidences) {
        const sp = String(ev.source_path || "");
        const ln = Number(ev.lineno || 1);
        const safeHref = buildSafeEditorHref(repoRoot, sp, ln, getConfiguredEditorUriTemplate());
        const pathLabel = sp ? `${sp}:${ln}` : `${ev.source_module || ""}:${ln}`;
        const copyBtn = el("button", {
          type: "button",
          className: "btn btn-sm",
          text: "Copy path",
          onClick: () => copyTextToClipboard(pathLabel, copyBtn),
        });
        const syms = Array.isArray(ev.symbols) ? ev.symbols : [];
        const res = String(ev.resolution || "resolved");
        const resCls = res === "resolved" ? "pill-green" : (res === "external" ? "pill-slate" : "pill-amber");
        listEl.appendChild(el("div", { className: "edge-evidence-card" },
          el("div", { className: "edge-evidence-head" },
            safeHref
              ? el("a", { className: "edge-evidence-path", href: safeHref, text: pathLabel })
              : el("span", { className: "mono", text: pathLabel }),
            el("span", { className: "pill-list" },
              el("span", { className: `pill ${resCls}`, text: res }),
              copyBtn
            )
          ),
          syms.length
            ? el("div", { className: "pill-list" }, syms.map((sym) => el("span", { className: "pill pill-purple mono", text: sym })))
            : el("div", { className: "insp-meta", text: `Module import (${ev.kind || "import"})` })
        ));
      }
    }

    body.appendChild(el("div", { className: "insp-section" },
      el("h4", { className: "insp-section-title", text: `Concrete Evidences (${evidences.length})` }),
      listEl
    ));
  }

  function renderCyclesInspector(body, commit) {
    const info = getCycleEdgeKeySet(commit, state.zoomLevel);
    const levelLabel = state.zoomLevel === 0 ? "Contexts (Z0)" : "Modules (Z1)";
    body.appendChild(el("div", { className: "insp-head-card" },
      el("div", { className: "pill-list" },
        el("span", { className: "pill pill-rose", text: "CYCLES" }),
        el("span", { className: "pill pill-slate", text: levelLabel })
      ),
      el("h3", { className: "insp-name", text: `${info.cycles.length} Dependency Cycle${info.cycles.length === 1 ? "" : "s"}` }),
      el("div", { className: "insp-actions" },
        el("button", {
          type: "button",
          className: "btn btn-sm",
          text: "Close",
          onClick: () => {
            state.showCyclesInInspector = false;
            renderInspector();
          },
        }),
        state.zoomLevel === 1
          ? el("button", {
              type: "button",
              className: "btn btn-sm btn-active",
              text: "Filter: Cycles only",
              onClick: () => {
                state.z1DepFilter = "cycles";
                renderBlueprintGraph();
              },
            })
          : null
      )
    ));
    const list = el("div", { className: "edge-evidence-list" });
    if (!info.cycles.length) {
      list.appendChild(el("div", { className: "ctx-doc-card", text: "No cycles detected at this zoom level." }));
    } else {
      info.cycles.forEach((cyc, idx) => {
        list.appendChild(el("div", { className: "edge-evidence-card" },
          el("strong", { text: `Cycle #${idx + 1}` }),
          el("span", { className: "mono", text: cyc.join(" → ") })
        ));
      });
    }
    body.appendChild(el("div", { className: "insp-section" },
      el("h4", { className: "insp-section-title", text: "Detected Strongly Connected Cycles" }),
      list
    ));
  }

  function renderDeclaredContextDoc(body, data, commit) {
    const doc = data && data.doc;
    const section = el("div", { className: "insp-section" },
      el("h4", { className: "insp-section-title", text: "Declared Documentation" })
    );
    if (!doc || doc.status === "undeclared") {
      const rootPkg = payload.root_pkg ? `${payload.root_pkg}/` : "";
      const expectedPath = (doc && doc.source_path) || `src/${rootPkg}${data.name || data.id}/__init__.py`;
      section.appendChild(el("div", { className: "ctx-doc-card is-undeclared" },
        el("strong", { text: "No structured description declared for this context." }),
        el("span", {
          className: "ctx-doc-provenance",
          text: `Expected package docstring in ${expectedPath} (Responsibility, Start here if, Entry points, Inputs, Outputs, Non-responsibilities).`,
        })
      ));
      body.appendChild(section);
      return;
    }

    const card = el("div", { className: "ctx-doc-card" });
    if (doc.summary) card.appendChild(el("div", { title: String(doc.summary) }, el("strong", { text: "Summary: " }), doc.summary));
    if (doc.responsibility) {
      const text = formatDocFieldText(doc.responsibility);
      card.appendChild(el("div", { title: text }, el("strong", { text: "Responsibility: " }), text));
    }
    if (doc.start_here_if) {
      const text = formatDocFieldText(doc.start_here_if);
      card.appendChild(el("div", { title: text }, el("strong", { text: "Start here if: " }), text));
    }
    if (doc.inputs) {
      const text = formatDocFieldText(doc.inputs);
      card.appendChild(el("div", { title: text }, el("strong", { text: "Inputs: " }), text));
    }
    if (doc.outputs) {
      const text = formatDocFieldText(doc.outputs);
      card.appendChild(el("div", { title: text }, el("strong", { text: "Outputs: " }), text));
    }
    if (doc.non_responsibilities) {
      const text = formatDocFieldText(doc.non_responsibilities);
      card.appendChild(el("div", { title: text }, el("strong", { text: "Non-responsibilities: " }), text));
    }

    const eps = Array.isArray(doc.entry_points) ? doc.entry_points : [];
    if (eps.length) {
      const epRow = el("div", { className: "pill-list" });
      for (const ep of eps) {
        if (ep.status === "broken") {
          epRow.appendChild(el("span", {
            className: "pill pill-rose mono",
            text: `Broken ref: ${ep.ref}`,
          }));
        } else {
          epRow.appendChild(el("button", {
            type: "button",
            className: "pill pill-green pill-btn mono",
            text: ep.ref,
            onClick: () => {
              const targetId = ep.target_id || "";
              const kind = ep.target_kind || "module";
              if (!commit) return;
              for (const m of commit.modules || []) {
                if (kind === "module" && m.id === targetId) {
                  return selectEntity({ kind: "module", id: m.id, name: m.short_name || m.module_name, module: m.id, context: m.context, data: m });
                }
                for (const cls of m.classes || []) {
                  if (kind === "class" && cls.id === targetId) {
                    return selectEntity({ kind: "class", id: cls.id, name: cls.name, module: m.id, context: m.context, data: cls });
                  }
                }
                for (const fn of m.functions || []) {
                  if (kind === "function" && fn.id === targetId) {
                    return selectEntity({ kind: "function", id: fn.id, name: fn.name, module: m.id, context: m.context, data: fn });
                  }
                }
              }
            },
          }));
        }
      }
      card.appendChild(el("div", {}, el("strong", { text: "Entry points:" }), epRow));
    }

    const seeAlso = Array.isArray(doc.see_also) ? doc.see_also : [];
    if (seeAlso.length) {
      card.appendChild(el("div", { className: "pill-list" },
        el("strong", { text: "See also:" }),
        seeAlso.map((ref) => el("button", {
          type: "button",
          className: "pill pill-purple pill-btn",
          text: normalizeDocId(ref),
          onClick: () => openDocumentReader(ref),
        }))
      ));
    }

    if (doc.source_path) {
      card.appendChild(el("div", {
        className: "ctx-doc-provenance",
        text: `Source: ${doc.source_path}:${doc.source_line || 1}`,
      }));
    }
    section.appendChild(card);
    body.appendChild(section);
  }

  function renderMultiSelectBlastSummary(body, commit) {
    const union = computeUnionBlastRadius(commit, state.selectedIds, state.zoomLevel);
    const modById = new Map(((commit && commit.modules) || []).map((m) => [m.id, m]));
    const ctxById = new Map(((commit && commit.contexts) || []).map((c) => [c.id, c]));
    const labelOf = (id) => {
      if (ctxById.has(id)) return ctxById.get(id).name || id;
      if (modById.has(id)) return modById.get(id).short_name || modById.get(id).module_name || id;
      return String(id).split(".").pop() || id;
    };

    const chips = el("div", { className: "blast-chip-row" });
    for (const sid of state.selectedIds) {
      chips.appendChild(el("button", {
        type: "button",
        className: "pill pill-dark pill-btn",
        title: "Remove from multi-select",
        text: `${labelOf(sid)} ×`,
        onClick: () => {
          state.selectedIds = state.selectedIds.filter((x) => x !== sid);
          if (state.selectedIds.length === 0) {
            state.selected = null;
            state.blastRadius = false;
            state.blastScope = null;
          } else {
            const nextId = state.selectedIds[state.selectedIds.length - 1];
            const node = cyInstance && cyInstance.getElementById(nextId);
            if (node && node.length && node.data("entity")) state.selected = node.data("entity");
          }
          renderScopeControls();
          renderInspector();
          applyBlastRadiusToCy();
        },
      }));
    }
    chips.appendChild(el("button", {
      type: "button",
      className: "btn btn-sm",
      text: "Clear all",
      onClick: () => {
        state.selectedIds = [];
        state.selected = null;
        state.blastRadius = false;
        state.blastScope = null;
        renderScopeControls();
        renderInspector();
        applyBlastRadiusToCy();
      },
    }));

    body.appendChild(el("div", { className: "insp-head-card" },
      el("div", { className: "pill-list" },
        el("span", { className: "pill pill-dark", text: "MULTI-SELECT UNION" }),
        el("span", { className: "pill pill-blue", text: `${state.selectedIds.length} boxes` })
      ),
      el("h3", { className: "insp-name", text: "Union Blast Radius" }),
      chips
    ));

    body.appendChild(el("div", { className: "insp-section" },
      el("h4", { className: "insp-section-title", text: "Exact Set-Union Counts" }),
      el("div", { className: "blast-summary-grid" },
        el("div", { className: "blast-stat-card is-up" }, el("span", { text: "Unique Dependents (↑)" }), el("strong", { text: String(union.totalUp) }), el("span", { text: `${union.directUp} direct · ${union.transitiveUp} transitive` })),
        el("div", { className: "blast-stat-card is-down" }, el("span", { text: "Unique Dependencies (↓)" }), el("strong", { text: String(union.totalDown) }), el("span", { text: `${union.directDown} direct · ${union.transitiveDown} transitive` })),
        el("div", { className: "blast-stat-card" }, el("span", { text: "Shared by >= 2 boxes" }), el("strong", { text: String(union.sharedIds.size) })),
        el("div", { className: "blast-stat-card is-both" }, el("span", { text: "Both (↑↓)" }), el("strong", { text: String(union.bothIds.size) }))
      )
    ));

    if (union.internalSelectedCycles.length) {
      body.appendChild(el("div", { className: "insp-section" },
        el("h4", { className: "insp-section-title", text: `Cycles Between Selected (${union.internalSelectedCycles.length})` }),
        el("div", { className: "edge-evidence-list" },
          union.internalSelectedCycles.map((cyc) => el("div", { className: "edge-evidence-card mono", text: cyc.map(labelOf).join(" → ") }))
        )
      ));
    }
  }

  function renderRelationalSummary(body, sel, commit) {
    if (!commit || (sel.kind !== "module" && sel.kind !== "context")) return;
    const zLevel = sel.kind === "context" ? 0 : 1;
    const union = computeUnionBlastRadius(commit, [sel.id], zLevel);
    const modById = new Map(((commit && commit.modules) || []).map((m) => [m.id, m]));
    const ctxById = new Map(((commit && commit.contexts) || []).map((c) => [c.id, c]));
    const labelOf = (id) => {
      if (ctxById.has(id)) return ctxById.get(id).name || id;
      if (modById.has(id)) return modById.get(id).short_name || modById.get(id).module_name || id;
      return String(id || "");
    };

    const modeBar = el("div", { className: "blast-mode-bar" },
      [
        ["all", "All"],
        ["direct", "Direct"],
        ["upstream", "Dependents (↑)"],
        ["downstream", "Dependencies (↓)"],
      ].map(([mode, label]) => el("button", {
        type: "button",
        className: `btn btn-sm${state.blastMode === mode ? " btn-active" : ""}`,
        "aria-pressed": String(state.blastMode === mode),
        title: mode === "upstream"
          ? "Entities that import/reach selected"
          : (mode === "downstream" ? "Entities that selected imports/relies on" : label),
        text: label,
        onClick: () => {
          state.blastMode = mode;
          renderInspector();
          if (state.activeTab === "panel-graph") applyBlastRadiusToCy();
        },
      }))
    );

    const filterDecl = `Assets ${state.includeGenerated ? "included" : "excluded"} · Stubs ${state.showStubs ? "shown" : "hidden"}`;
    const section = el("div", { className: "insp-section" },
      el("h4", { className: "insp-section-title", text: "Relational Summary" }),
      el("div", { className: "blast-summary-grid" },
        el("div", { className: "blast-stat-card is-down" }, el("span", { text: `Direct dependencies: ${union.directDown}` }), el("span", { text: `Additional transitive dependencies: ${union.transitiveDown}` })),
        el("div", { className: "blast-stat-card is-up" }, el("span", { text: `Direct dependents: ${union.directUp}` }), el("span", { text: `Additional transitive dependents: ${union.transitiveUp}` }))
      ),
      el("div", { className: "insp-meta", text: `Total Blast Radius: ↑${union.totalUp} / ↓${union.totalDown} · ${filterDecl}` }),
      modeBar
    );

    const addRelList = (title, mapObj, pillClass) => {
      if (!mapObj.size) return;
      const entries = Array.from(mapObj.entries()).sort((a, b) => a[1].minDist - b[1].minDist || a[0].localeCompare(b[0]));
      const rows = entries.slice(0, 14).map(([nid, info]) => el("div", { className: "edge-evidence-card" },
        el("button", {
          type: "button",
          className: `pill ${pillClass} pill-btn`,
          text: `${info.minDist === 1 ? "Direct" : `Hop ${info.minDist}`} · ${labelOf(nid)}`,
          onClick: () => {
            const isCtx = ctxById.has(nid);
            const rec = isCtx ? ctxById.get(nid) : modById.get(nid);
            if (rec) {
              selectEntity({
                kind: isCtx ? "context" : "module",
                id: rec.id,
                name: labelOf(rec.id),
                module: isCtx ? null : rec.id,
                context: isCtx ? rec.id : rec.context,
                data: rec,
              });
            }
          },
        }),
        info.minDist >= 2 && info.paths.length
          ? el("span", { className: "blast-path-note", text: `Path: ${info.paths[0].map(labelOf).join(" → ")}` })
          : null
      ));
      section.appendChild(el("div", { className: "edge-evidence-list" }, el("strong", { text: title }), rows));
    };

    if (state.blastMode === "all" || state.blastMode === "upstream" || state.blastMode === "direct") {
      addRelList("Dependents (↑) — Entities that import/reach selected", union.upstreamMap, "pill-amber");
    }
    if (state.blastMode === "all" || state.blastMode === "downstream" || state.blastMode === "direct") {
      addRelList("Dependencies (↓) — Entities that selected imports/relies on", union.downstreamMap, "pill-blue");
    }
    body.appendChild(section);
  }

  function renderArchitectureRulesInspector(body, commit) {
    const summary = getRuleEvaluationSummary(commit);
    const modById = new Map(((commit && commit.modules) || []).map((m) => [m.id, m]));
    const ctxById = new Map(((commit && commit.contexts) || []).map((c) => [c.id, c]));
    const resolveLabel = (id) => {
      if (ctxById.has(id)) return ctxById.get(id).name || id;
      if (modById.has(id)) return modById.get(id).short_name || modById.get(id).module_name || id;
      return String(id || "");
    };

    const jumpToEdge = (source, target) => {
      const isCtx = ctxById.has(source) || ctxById.has(target);
      state.showRulesInInspector = false;
      state.showCyclesInInspector = false;
      state.selectedEdge = {
        id: `${source}->${target}`,
        source,
        target,
        edgeKind: isCtx ? "context" : "module",
        weight: 1,
        evidences: [],
      };
      const graphTab = document.getElementById("tab-graph");
      if (graphTab) activateTab(graphTab);
      setSemanticZoom(isCtx ? 0 : 1);
      renderInspector();
    };

    body.appendChild(el("div", { className: "insp-head-card" },
      el("div", { className: "pill-list" },
        el("span", { className: "pill pill-dark", text: "ARCHITECTURE RULES" }),
        el("span", { className: summary.violations.length ? "pill pill-rose" : "pill pill-green", text: `${summary.violations.length} violations` }),
        el("span", { className: summary.missingExpected.length ? "pill pill-purple" : "pill pill-slate", text: `${summary.missingExpected.length} missing` }),
        el("span", { className: "pill pill-slate", text: `${summary.undeclaredEdges.length} undeclared` })
      ),
      el("h3", { className: "insp-name", text: "Intended vs Actual Rules" }),
      el("div", {
        className: "insp-meta",
        text: summary.hasRules
          ? `Sources: ${summary.sources.join(", ") || "declared contracts"}`
          : "No .atl-rules.json or pyproject.toml Import Linter contracts declared.",
      }),
      el("div", { className: "insp-actions" },
        el("button", {
          type: "button",
          className: "btn btn-sm",
          text: "← Back",
          onClick: () => {
            state.showRulesInInspector = false;
            renderInspector();
          },
        })
      )
    ));

    const violSec = el("div", { className: "insp-section rules-inspector-section" },
      el("h4", { className: "insp-section-title", text: `Violations (${summary.violations.length})` })
    );
    if (!summary.violations.length) {
      violSec.appendChild(el("div", { className: "rule-item-meta", text: "No forbidden rule violations detected." }));
    } else {
      for (const v of summary.violations) {
        const evidences = Array.isArray(v.evidences) ? v.evidences : [];
        const evNodes = evidences.map((ev) => {
          const sp = String(ev.source_path || "");
          const ln = Number(ev.lineno || 1);
          const lbl = sp ? `${sp}:${ln}` : `${ev.source_module || ""}:${ln}`;
          const safeHref = buildSafeEditorHref(repoRoot, sp, ln, getConfiguredEditorUriTemplate());
          return safeHref
            ? el("a", { className: "edge-evidence-path", href: safeHref, text: lbl })
            : el("span", { className: "mono", text: lbl });
        });
        violSec.appendChild(el("div", { className: "rule-item-card is-violation" },
          el("div", { className: "rule-item-head" },
            el("strong", { text: `${resolveLabel(v.source)} → ${resolveLabel(v.target)}` }),
            el("button", {
              type: "button",
              className: "btn btn-sm",
              text: "Jump to edge",
              onClick: () => jumpToEdge(v.source, v.target),
            })
          ),
          el("div", { className: "rule-item-meta", text: `Rule: ${v.rule_name || v.rule || "forbidden"} · Source: ${v.rule_source || v.source_file || "rules"}` }),
          evNodes.length ? el("div", { className: "pill-list" }, evNodes) : null
        ));
      }
    }
    body.appendChild(violSec);

    const missSec = el("div", { className: "insp-section rules-inspector-section" },
      el("h4", { className: "insp-section-title", text: `Missing Expected (${summary.missingExpected.length})` })
    );
    if (!summary.missingExpected.length) {
      missSec.appendChild(el("div", { className: "rule-item-meta", text: "No missing expected dependencies." }));
    } else {
      for (const m of summary.missingExpected) {
        missSec.appendChild(el("div", { className: "rule-item-card is-missing" },
          el("strong", { text: `${resolveLabel(m.source)} → ${resolveLabel(m.target)}` }),
          el("div", { className: "rule-item-meta", text: `Rule: ${m.rule_name || m.rule || "expected"} · Source: ${m.rule_source || m.source_file || "rules"}` })
        ));
      }
    }
    body.appendChild(missSec);

    const undSec = el("div", { className: "insp-section rules-inspector-section" },
      el("h4", { className: "insp-section-title", text: `Undeclared (${summary.undeclaredEdges.length})` })
    );
    if (!summary.undeclaredEdges.length) {
      undSec.appendChild(el("div", { className: "rule-item-meta", text: "No undeclared edges reported." }));
    } else {
      for (const u of summary.undeclaredEdges.slice(0, 60)) {
        const src = typeof u === "string" ? u.split("->")[0] : (u.source || "");
        const dst = typeof u === "string" ? u.split("->")[1] : (u.target || "");
        undSec.appendChild(el("div", { className: "rule-item-card is-undeclared" },
          el("div", { className: "rule-item-head" },
            el("span", { text: `${resolveLabel(src)} → ${resolveLabel(dst)}` }),
            el("span", { className: "pill pill-slate", text: "No rule declared" })
          )
        ));
      }
    }
    body.appendChild(undSec);
  }

  function renderInspector() {
    syncInspectorCompareButton();
    const titleEl = document.getElementById("inspector-title");
    const body = document.getElementById("inspector-body");
    const nextEntityKey = state.activeDocId
      ? `doc:${state.activeDocId}`
      : state.activeProjectDocKey
        ? `pdoc:${state.activeProjectDocKey}`
        : state.selected
          ? `ent:${state.selected.id}`
          : "home";
    const entityChanged = state.lastInspectorEntityId !== nextEntityKey;
    state.lastInspectorEntityId = nextEntityKey;
    clear(body);
    if (entityChanged && body) body.scrollTop = 0;
    if (state.activeDocId) {
      if (titleEl) titleEl.textContent = "Document Reader";
      renderDocumentReaderPanel(body, state.activeDocId);
      return;
    }
    const commit = getActiveCommit();
    if (state.activeProjectDocKey && commit) {
      if (titleEl) titleEl.textContent = "Project Document";
      renderProjectDocPreviewPanel(body, state.activeProjectDocKey, commit);
      return;
    }
    if (state.showRulesInInspector && commit) {
      if (titleEl) titleEl.textContent = "Architecture Rules";
      renderArchitectureRulesInspector(body, commit);
      return;
    }
    if (state.showCyclesInInspector && commit) {
      if (titleEl) titleEl.textContent = "Dependency Cycles";
      renderCyclesInspector(body, commit);
      return;
    }
    if (state.selectedEdge && commit) {
      if (titleEl) titleEl.textContent = "Edge Evidence";
      renderEdgeInspector(body, state.selectedEdge, commit);
      return;
    }
    if (state.selectedIds.length > 1 && commit) {
      if (titleEl) titleEl.textContent = "Multi-Select Blast";
      renderMultiSelectBlastSummary(body, commit);
      return;
    }
    const sel = state.selected;
    if (!sel) {
      if (titleEl) titleEl.textContent = "Project Home";
      renderProjectHomeInspector(body, commit);
      return;
    }
    if (titleEl) titleEl.textContent = "Leaf Inspector";
    if (!isEntityPresentInCurrentView(sel, commit)) {
      const zLabels = ["Z0 Territories", "Z1 Modules", "Z2 Types", "Z3 Calls"];
      const viewLabel =
        state.activeTab === "panel-graph"
          ? `${zLabels[state.zoomLevel] || "Blueprint"} (scoped view)`
          : state.activeTab === "panel-treemap"
            ? "current Treemap scope"
            : state.activeTab === "panel-dsm"
              ? `DSM (${state.dsmScope})`
              : "current view";
      const kindLabel = sel.kind.charAt(0).toUpperCase() + sel.kind.slice(1);
      const noticeActions = [
        el("button", {
          type: "button",
          className: "btn btn-sm",
          text: "Clear selection",
          onClick: () => {
            state.selected = null;
            state.blastRadius = false;
            state.blastScope = null;
            if (state.activeTab === "panel-graph") applyBlastRadiusToCy();
            renderInspector();
          },
        }),
      ];
      if (state.activeTab === "panel-graph" && state.zoomLevel > 0) {
        noticeActions.unshift(
          el("button", {
            type: "button",
            className: "btn btn-sm",
            text: "Return to Z0",
            onClick: () => {
              state.scope = { context: null, module: null, cls: null };
              setSemanticZoom(0);
            },
          })
        );
      }
      body.appendChild(
        el(
          "div",
          { className: "insp-context-notice", role: "status" },
          el("div", {
            text: `${kindLabel} '${sel.name || sel.id}' is not plotted directly in ${viewLabel}. Select another entity or return to its parent view.`,
          }),
          el("div", { className: "insp-context-notice-actions" }, noticeActions)
        )
      );
    }

    const data = sel.data || {};
    const blast = getBlastCounts(sel.id);
    const modObj = sel.kind === "module" ? data : (commit && (commit.modules || []).find((m) => m.id === sel.module || m.module_name === sel.module)) || null;
    const repoPath = data.repo_path || (modObj && modObj.repo_path) || "";
    const lineno = data.lineno || 1;
    const endLineno = data.end_lineno || "";
    const lineLabel = endLineno ? `L${lineno}-L${endLineno}` : `L${lineno}`;

    const actions = el("div", { className: "insp-actions" },
      el("span", {
        className: "pill pill-slate insp-reach-summary",
        title: "Active lens fill remains intact; node reach is shown via canvas outlines and directional counts",
        text: `Reach: ↑${blast.up} / ↓${blast.down}`,
      })
    );
    if (repoPath) {
      const copyBtn = el("button", {
        type: "button",
        className: "btn btn-sm",
        text: "Copy path",
        onClick: () => copyTextToClipboard(`${repoPath}:${lineno}`, copyBtn),
      });
      actions.appendChild(copyBtn);
    }
    const safeEditorHref = buildSafeEditorHref(repoRoot, repoPath, lineno, getConfiguredEditorUriTemplate());
    if (safeEditorHref) {
      actions.appendChild(el("a", {
        className: "btn btn-sm insp-link",
        href: safeEditorHref,
        text: "Open in Editor",
      }));
    }
    actions.appendChild(el("button", {
      type: "button",
      className: "btn btn-sm",
      text: "Find Path",
      onClick: () => {
        const scope = sel.kind === "context" ? "contexts" : (sel.kind === "module" ? "modules" : "calls");
        state.pathScope = scope;
        state.pathSourceId = sel.id;
        state.investigateMode = "paths";
        const invTab = document.getElementById("tab-investigate");
        if (invTab) activateTab(invTab);
      },
    }));
    if (sel.kind === "context" || sel.kind === "module") {
      actions.appendChild(el("button", {
        type: "button",
        className: "btn btn-sm",
        text: "Simulate Cut",
        onClick: () => {
          state.simScope = sel.kind === "context" ? "contexts" : "modules";
          state.simOp = "remove_node";
          state.simNodeId = sel.id;
          state.investigateMode = "simulate";
          const invTab = document.getElementById("tab-investigate");
          if (invTab) activateTab(invTab);
        },
      }));
    }
    actions.appendChild(el("button", {
      type: "button",
      className: "btn btn-sm",
      text: "Pin to Notebook",
      onClick: () => {
        const metricSnap = {};
        if (typeof data.loc === "number") metricSnap.loc = data.loc;
        if (typeof data.complexity_max === "number") metricSnap.complexity_max = data.complexity_max;
        if (typeof data.churn === "number") metricSnap.churn = data.churn;
        pinToInvestigationNotebook({
          kind: "entity",
          entityKind: sel.kind,
          id: sel.id,
          label: `${sel.kind}: ${data.qualified_name || sel.name || sel.id}`,
          metrics: metricSnap,
        });
      },
    }));

    const headBadges = [
      el("span", { className: "pill pill-dark", text: sel.kind.toUpperCase() }),
      data.is_async ? el("span", { className: "pill pill-teal", text: "ASYNC" }) : null,
      sel.kind === "context" && data.zone ? el("span", { className: "pill pill-amber", text: String(data.zone) }) : null,
      sel.kind === "module" && repoPath ? el("span", { className: "pill pill-teal", text: inferLanguageFromPath(repoPath) }) : null,
      sel.kind === "module" && (data.layer || data.zone) ? el("span", { className: "pill pill-blue", text: String(data.layer || data.zone) }) : null,
      state.includeGenerated && sel.kind === "module" && isModuleGenerated(data)
        ? el("span", { className: "pill pill-amber", text: "Asset/Gen" })
        : null,
    ];

    body.appendChild(el("div", { className: "insp-head-card" },
      el("div", { className: "pill-list" }, headBadges),
      el("h3", { className: "insp-name", text: data.qualified_name || sel.name || sel.id }),
      repoPath ? el("div", { className: "insp-meta", text: `${repoPath} · ${lineLabel}` }) : null,
      data.signature ? el("pre", { className: "insp-sig-strip", text: String(data.signature) }) : null,
      actions
    ));

    const buildMetricsTable = (rows) => {
      const tbody = el("tbody");
      for (const [label, value, detail] of rows) {
        const cleanDetail = detail ? String(detail).trim() : "";
        const rowAttrs = cleanDetail
          ? { "data-hover-detail": cleanDetail, tabindex: "0" }
          : {};
        const valCell = value && typeof value === "object" && value.nodeType
          ? el("td", {}, value)
          : el("td", { text: String(value) });
        tbody.appendChild(el("tr", rowAttrs,
          el("th", { scope: "row", text: label }),
          valCell
        ));
      }
      return el("table", { className: "insp-metrics-table" }, tbody);
    };

    // Wave 35: Resolve callable owner dict to live entity and navigate preserving history.
    const navigateToCallableOwner = (owner) => {
      if (!owner || !commit) return;
      const targetModKey = owner.module || "";
      const targetFile = owner.file || "";
      const targetSym = String(owner.symbol || "");
      const targetShort = targetSym.split(".").pop();
      const targetLine = typeof owner.line === "number" ? owner.line : null;
      const modules = commit.modules || [];
      const mod = modules.find((m) =>
        (targetModKey && (m.id === targetModKey || m.module_name === targetModKey))
        || (targetFile && m.repo_path === targetFile)
      ) || null;
      if (mod) {
        for (const cls of mod.classes || []) {
          if (cls.name === targetSym || cls.qualified_name === targetSym) {
            selectEntity({ kind: "class", id: cls.id, name: cls.name, module: mod.id, context: mod.context, data: cls });
            return;
          }
          for (const meth of cls.methods || []) {
            const matchesName = meth.qualified_name === targetSym
              || `${cls.name}.${meth.name}` === targetSym
              || meth.name === targetShort;
            if (matchesName && (targetLine === null || meth.lineno === targetLine || !targetLine)) {
              selectEntity({ kind: "method", id: meth.id, name: meth.name, module: mod.id, context: mod.context, data: meth });
              return;
            }
          }
        }
        for (const fn of mod.functions || []) {
          const matchesFn = fn.qualified_name === targetSym || fn.name === targetShort;
          if (matchesFn && (targetLine === null || fn.lineno === targetLine || !targetLine)) {
            selectEntity({ kind: "function", id: fn.id, name: fn.name, module: mod.id, context: mod.context, data: fn });
            return;
          }
        }
        selectEntity({
          kind: "module",
          id: mod.id,
          name: mod.short_name || mod.module_name || mod.id,
          module: mod.id,
          context: mod.context,
          data: mod,
        });
        return;
      }
      if (targetSym) jumpBySymbolName(targetSym);
    };

    // Wave 35: Build clickable Max CC owner control preserving return path in nav history.
    const buildOwnerLink = (owner) => {
      const label = formatMaxCcOwnerDetail(owner) || formatMaxCcOwner(owner);
      if (!label) return null;
      return el("button", {
        type: "button",
        className: "insp-owner-link",
        text: label,
        onClick: () => navigateToCallableOwner(owner),
      });
    };

    // Wave 35: Build neutral Movement & Time metric rows anchored to snapshot timestamp.
    const buildMovementRows = (entityData) => {
      const rows = [];
      const hasTemporal = entityData.age_days_at_snapshot !== undefined
        || entityData.last_touch_days_at_snapshot !== undefined
        || entityData.median_days_between_changes !== undefined
        || entityData.max_silence_days !== undefined
        || entityData.history_completeness !== undefined;
      if (!hasTemporal) return rows;

      rows.push([
        "Age at snapshot",
        formatSnapshotDays(entityData.age_days_at_snapshot),
        entityData.birth_date
          ? `Elapsed days from first touch (${entityData.birth_date}) to snapshot commit timestamp`
          : "Elapsed days from earliest touch to snapshot commit timestamp (never wall-clock now)",
      ]);

      const lastTouchDays = formatSnapshotDays(entityData.last_touch_days_at_snapshot);
      const lastTouchText = entityData.last_touch_date && lastTouchDays !== "N/A"
        ? `${lastTouchDays} (${entityData.last_touch_date})`
        : (entityData.last_touch_date ? String(entityData.last_touch_date) : lastTouchDays);
      rows.push([
        "Last touch",
        lastTouchText,
        "Days between the most recent touch and snapshot commit timestamp",
      ]);

      rows.push([
        "Median change interval",
        formatTemporalInterval(entityData.median_days_between_changes, entityData.change_interval_count),
        "Median elapsed days between consecutive commits touching this entity (requires >= 2 touches)",
      ]);

      const maxSilenceText = (entityData.change_interval_count || 0) < 1 && (entityData.max_silence_days === null || entityData.max_silence_days === undefined)
        ? "N/A (< 2 touches)"
        : formatSnapshotDays(entityData.max_silence_days);
      rows.push([
        "Max silence",
        maxSilenceText,
        "Longest gap in days between consecutive commits touching this entity",
      ]);

      rows.push([
        "History completeness",
        formatHistoryCompleteness(entityData.history_completeness),
        entityData.history_completeness === "partial"
          ? "Partial history: dormancy badges are blocked until backfill finishes"
          : "Indicates whether full ancestor commit history is available for temporal intervals",
      ]);
      return rows;
    };

    // Wave 35: Build neutral direct/transitive Fan and Instability metric rows.
    const buildFanRows = (entityData) => {
      const rows = [];
      const hasFan = entityData.fan_in_direct !== undefined
        || entityData.fan_out_direct !== undefined
        || entityData.instability !== undefined;
      if (!hasFan) return rows;

      const fiD = Number(entityData.fan_in_direct || 0);
      const fiT = Number(entityData.fan_in_transitive || 0);
      const foD = Number(entityData.fan_out_direct || 0);
      const foT = Number(entityData.fan_out_transitive || 0);
      rows.push([
        "Dependents (Fan-In)",
        `${fiD} direct · ${fiT} transitive`,
        "Distinct entities depending on this entity directly or transitively (reverse reach)",
      ]);
      rows.push([
        "Dependencies (Fan-Out)",
        `${foD} direct · ${foT} transitive`,
        "Distinct entities this entity depends on directly or transitively (forward reach)",
      ]);
      rows.push([
        "Instability",
        formatInstability(entityData.instability),
        "Structural ratio fan_out_direct / (fan_in_direct + fan_out_direct). Neutral dependency balance metric, never a quality score.",
      ]);
      return rows;
    };

    // Wave 35: Render CC buckets and clickable Top CC Functions list inside Inspector.
    const renderCcDistributionSection = (parent, entityData) => {
      const hasBuckets = entityData.cc_buckets && typeof entityData.cc_buckets === "object";
      const topList = Array.isArray(entityData.top_cc_functions) ? entityData.top_cc_functions.slice(0, 5) : [];
      if (!hasBuckets && !topList.length) return;

      const sec = el("div", { className: "insp-section" },
        el("h4", { className: "insp-section-title", text: "CC Distribution & Top Functions" })
      );

      if (hasBuckets) {
        const defs = [
          ["1_5", "1–5"],
          ["6_10", "6–10"],
          ["11_20", "11–20"],
          ["21_30", "21–30"],
          ["gt_30", ">30"],
        ];
        sec.appendChild(el("div", {
          className: "insp-cc-buckets",
          "data-hover-detail": formatCcBucketsSummary(entityData.cc_buckets),
          tabindex: "0",
        }, defs.map(([key, label]) => {
          const val = Number(entityData.cc_buckets[key] || 0);
          return el("span", {
            className: "insp-cc-bucket-chip",
            text: `${label}: ${val}`,
          });
        })));
      }

      if (topList.length) {
        sec.appendChild(el("div", { className: "insp-top-cc-list" }, topList.map((item) => {
          const metaParts = [`CC ${item.cc ?? "N/A"}`];
          if (typeof item.max_nesting_depth === "number") metaParts.push(`nesting ${item.max_nesting_depth}`);
          if (typeof item.loc === "number") metaParts.push(`LOC ${item.loc}`);
          if (typeof item.churn === "number") metaParts.push(`churn ${item.churn}`);
          if (item.last_touch_date) metaParts.push(String(item.last_touch_date));
          return el("button", {
            type: "button",
            className: "insp-top-cc-row",
            "data-hover-detail": `${item.module || ""} · ${item.file || ""}:${item.line || 1}`,
            onClick: () => navigateToCallableOwner(item),
          },
          el("span", { className: "insp-top-cc-symbol mono", text: String(item.symbol || "unknown") }),
          el("span", { className: "insp-top-cc-meta", text: metaParts.join(" · ") }));
        })));
      }

      parent.appendChild(sec);
    };

    // Wave 35: Render Movement & Time + Fan/Instability section with partial-history guard.
    const renderMovementAndFanSection = (parent, entityData) => {
      const mRows = buildMovementRows(entityData);
      const fRows = buildFanRows(entityData);
      if (!mRows.length && !fRows.length) return;
      const isPartial = String(entityData.history_completeness || "").toLowerCase() === "partial";
      parent.appendChild(el("div", { className: "insp-section" },
        el("h4", { className: "insp-section-title", text: "Movement, Time & Fan" }),
        buildMetricsTable([...mRows, ...fRows]),
        isPartial
          ? el("div", {
              className: "insp-history-notice",
              role: "note",
              text: "Partial history: dormancy badges are blocked until backfill completes.",
            })
          : null
      ));
    };

    const churnState = getCommitChurnState(commit);
    if (sel.kind === "context" && commit) {
      renderDeclaredContextDoc(body, data, commit);
      renderRelationalSummary(body, sel, commit);
      const ctxMods = getVisibleModules(commit).filter((m) => normCtx(m.context) === normCtx(sel.id));
      const popMods = ctxMods.filter((m) => m.is_populated);
      const stubCount = ctxMods.length - popMods.length;
      const totalFiles = Number(data.files !== undefined ? data.files : ctxMods.length);
      const populatedFiles = Number(data.populated_files !== undefined ? data.populated_files : popMods.length);
      const ctxDocWeighted = ctxMods.reduce((acc, m) => acc + Number(m.docstring_coverage || 0), 0);
      const ctxDocLabel = formatMetricWithDenominator(Math.round(ctxDocWeighted * 100) / 100, ctxMods.length, "modules", 2);
      const ctxFilesLabel = formatMetricWithDenominator(populatedFiles, totalFiles, "files");
      const testCount = data.test_count !== undefined
        ? Number(data.test_count)
        : ctxMods.reduce((acc, m) => acc + ((m.mapped_tests || []).length || 0), 0);

      const ctxMaxCc = getHotspotMaxCc(data, "context");
      const ctxOwnerLink = buildOwnerLink(data.max_cc_owner);
      const ctxCallableCount = typeof data.callable_count === "number" && Number.isFinite(data.callable_count)
        ? data.callable_count
        : null;
      const ctxCcMeanText = data.cc_mean !== undefined && data.cc_mean !== null && Number.isFinite(Number(data.cc_mean))
        ? (ctxCallableCount !== null ? `${Number(data.cc_mean).toFixed(2)} (${ctxCallableCount} callables)` : Number(data.cc_mean).toFixed(2))
        : (ctxCallableCount !== null ? `N/A (${ctxCallableCount} callables)` : null);
      const ctxMetricRows = [
        ["Populated files", ctxFilesLabel, `${populatedFiles} files with extracted symbols out of ${totalFiles} total files`],
        ["LOC", String(data.loc || 0), "Lines of code"],
        ["Max CC", String(ctxMaxCc), "True maximum single-callable cyclomatic complexity in this territory"],
        ["CC sum", String(data.complexity_sum || 0), "Sum of cyclomatic complexity across modules"],
      ];
      if (ctxCcMeanText !== null) {
        ctxMetricRows.push(["CC mean", ctxCcMeanText, "Mean cyclomatic complexity across callables in this territory"]);
      }
      ctxMetricRows.push(
        ["Churn", churnState.available ? String(data.churn || 0) : "N/A", churnState.available ? "Distinct reachable commits touching this territory" : churnState.reason],
        ["Tests", String(testCount), "Mapped tests"],
        ["Docstring coverage", ctxDocLabel, `Docstring coverage across ${ctxMods.length} visible modules`]
      );
      if (ctxOwnerLink) {
        ctxMetricRows.push(["Max CC owner", ctxOwnerLink, "Click to navigate to callable owning peak cyclomatic complexity"]);
      }
      const ctxBucketBadges = [];
      if (populatedFiles < 2) {
        ctxBucketBadges.push(el("span", { className: "pill pill-slate", text: "Insufficient mass (< 2 populated modules)" }));
      }
      body.appendChild(el("div", { className: "insp-section" },
        el("h4", { className: "insp-section-title", text: "Overview & Metrics" }),
        buildMetricsTable(ctxMetricRows),
        ctxBucketBadges.length ? el("div", { className: "pill-list" }, ctxBucketBadges) : null
      ));
      renderCcDistributionSection(body, data);
      renderMovementAndFanSection(body, data);

      const ctxById = new Map((commit.contexts || []).map((c) => [c.id, c]));
      const outgoing = [];
      const incoming = [];
      for (const e of (commit.edges && commit.edges.context_deps) || []) {
        const s = e.source || e[0];
        const t = e.target || e[1];
        const w = e.weight ? ` (${e.weight})` : "";
        if (s === sel.id && t !== sel.id) outgoing.push({ id: t, label: `${t}${w}` });
        if (t === sel.id && s !== sel.id) incoming.push({ id: s, label: `${s}${w}` });
      }
      if (outgoing.length) {
        body.appendChild(el("div", { className: "insp-section" },
          el("h4", { className: "insp-section-title", text: `Depends On (Outgoing · ${outgoing.length})` }),
          el("div", { className: "pill-list" }, outgoing.map((dep) => el("button", {
            type: "button",
            className: "pill pill-blue pill-btn",
            text: dep.label,
            onClick: () => {
              const target = ctxById.get(dep.id);
              selectEntity({ kind: "context", id: dep.id, name: (target && target.name) || dep.id, context: dep.id, data: target || {} });
            },
          })))
        ));
      }
      if (incoming.length) {
        body.appendChild(el("div", { className: "insp-section" },
          el("h4", { className: "insp-section-title", text: `Used By (Incoming · ${incoming.length})` }),
          el("div", { className: "pill-list" }, incoming.map((dep) => el("button", {
            type: "button",
            className: "pill pill-amber pill-btn",
            text: dep.label,
            onClick: () => {
              const target = ctxById.get(dep.id);
              selectEntity({ kind: "context", id: dep.id, name: (target && target.name) || dep.id, context: dep.id, data: target || {} });
            },
          })))
        ));
      }

      const modRows = ctxMods.map((m) => {
        const ccInfo = formatModuleCC(m);
        return el("button", {
          type: "button",
          className: "insp-module-row",
          onClick: () => selectEntity({
            kind: "module",
            id: m.id,
            name: m.short_name || m.module_name || m.id,
            module: m.id,
            context: m.context,
            data: m,
          }),
        },
        el("span", { className: "insp-module-row-name", text: m.short_name || m.module_name || m.id }),
        el("span", { className: "insp-module-row-meta" },
          el("span", { className: "pill pill-slate", text: `${m.loc || 0} LOC` }),
          el("span", { className: "pill pill-blue", text: ccInfo.available ? `CC ${ccInfo.maxValue}` : "CC N/A" }),
          (m.mapped_tests || []).length ? el("span", { className: "pill pill-green", text: `${m.mapped_tests.length} tst` }) : null
        ));
      });
      body.appendChild(el("div", { className: "insp-section" },
        el("h4", { className: "insp-section-title", text: `Modules in Context (${ctxMods.length})` }),
        el("div", { className: "insp-module-list" }, modRows),
        stubCount > 0 ? el("div", { className: "insp-meta", text: `${stubCount} stub/empty files` }) : null
      ));

      renderEffectsInspectorSection(body, sel, commit, repoRoot);
      renderOwnershipInspectorSection(body, sel, commit, repoRoot);

      renderRefEvidencesSection(body, sel, commit, repoRoot);
      return;
    }

    const metricPills = [];
    if (data.loc !== undefined) metricPills.push(el("span", { className: "pill pill-slate", text: `LOC ${data.loc}` }));
    if (sel.kind === "module") {
      const ccInfo = formatModuleCC(data);
      if (ccInfo.available) {
        metricPills.push(el("span", { className: "pill pill-blue", text: ccInfo.sumText }));
        metricPills.push(el("span", { className: "pill pill-blue", text: ccInfo.maxText }));
      } else {
        metricPills.push(el("span", { className: "pill pill-slate", text: "CC N/A" }));
      }
    } else {
      if (data.complexity !== undefined) metricPills.push(el("span", { className: "pill pill-blue", text: `CC ${data.complexity}` }));
      if (data.complexity_max !== undefined) metricPills.push(el("span", { className: "pill pill-blue", text: `Max CC ${data.complexity_max}` }));
    }
    if (data.churn !== undefined) {
      if (!churnState.available) {
        metricPills.push(el("span", {
          className: "pill pill-slate",
          title: churnState.reason,
          text: "Churn N/A",
        }));
      } else {
        metricPills.push(el("span", {
          className: "pill pill-amber",
          title: "Distinct reachable commits touching this entity up to the selected snapshot",
          text: `Churn ${data.churn}`,
        }));
      }
    }
    if (data.docstring_coverage !== undefined) {
      const docDen = sel.kind === "module" && (data.is_stub || !data.is_populated) ? 0 : 1;
      const docLabel = formatMetricWithDenominator(
        docDen > 0 ? Math.round(Number(data.docstring_coverage || 0) * 100) / 100 : 0,
        docDen,
        "module"
      );
      metricPills.push(el("span", {
        className: docDen > 0 ? "pill pill-purple" : "pill pill-slate",
        title: docDen > 0 ? "Module docstring coverage ratio" : "No populated symbols for docstring denominator",
        text: `Doc ${docLabel}`,
      }));
    }
    if (Array.isArray(data.mapped_tests)) metricPills.push(el("span", { className: "pill pill-green", text: `Tests ${data.mapped_tests.length}` }));
    if (sel.kind === "module") {
      const rules = getQualityRules(commit);
      const docPct = Math.round(rules.docstring_threshold * 100);
      const covMeta = getCoverageMetadata(commit);
      const sourceLabel = getCoverageSourceLabel(covMeta);
      const visMods = getVisibleModules(commit);
      const popMods = visMods.filter((m) => m.is_populated && !m.is_stub && !m.is_generated);
      const completeMods = popMods.filter((m) => classifyModuleQualityState(m, commit).state === "complete");
      const qState = classifyModuleQualityState(data, commit);
      const qEvidenceText = qState.state === "complete"
        ? `Complete (${completeMods.length}/${popMods.length} · >= ${docPct}% · ${sourceLabel})`
        : qState.label;
      metricPills.push(el("span", {
        className: `pill quality-state-pill ${qState.pillClass}`,
        title: `Rule: ${rules.complete_rule} · ${completeMods.length}/${popMods.length} complete · source: ${sourceLabel}`,
        text: qEvidenceText,
      }));
      const hs = computeHotspotScore(data, "module");
      const hLoc = Number(data.loc || 0);
      const hStub = Boolean(data.is_stub) || !data.is_populated;
      const hBand = classifyHotspotBand(hs.churn, hs.maxCc, hLoc, hStub, Math.max(1, hs.score));
      metricPills.push(el("span", {
        className: hBand === "zero_cc_or_low_mass" ? "pill pill-slate" : "pill pill-amber",
        title: `Window: ${hs.windowLabel} · Min-mass rule: LOC >= 10, Max CC >= 1 (zero-CC/low-mass/stubs never Critical)`,
        text: `Hotspot Score = ${hs.churn} × ${hs.maxCc} = ${hs.score}${hs.isFallback ? " [all-time fallback]" : ""}${hBand === "zero_cc_or_low_mass" ? " (zero_cc_or_low_mass)" : ""}`,
      }));
      const modOwnerLink = buildOwnerLink(data.max_cc_owner);
      const rawLineCov = getModuleCoveragePct(data, rules);
      if (rawLineCov !== null && Number.isFinite(rawLineCov)) {
        const pct = Math.round(rawLineCov);
        metricPills.push(el("span", { className: "pill pill-teal", title: `${covMeta.noteText} · threshold >= ${Math.round(rules.coverage_threshold_pct)}%`, text: `Line Coverage: ${pct}%` }));
      } else {
        metricPills.push(el("span", { className: "pill pill-slate", title: covMeta.noteText, text: "Coverage: not measured" }));
      }
      if (data.cc_mean !== undefined || data.callable_count !== undefined) {
        const modCallables = typeof data.callable_count === "number" && Number.isFinite(data.callable_count)
          ? data.callable_count
          : null;
        const modCcMeanText = data.cc_mean !== undefined && data.cc_mean !== null && Number.isFinite(Number(data.cc_mean))
          ? (modCallables !== null ? `${Number(data.cc_mean).toFixed(2)} (${modCallables} callables)` : Number(data.cc_mean).toFixed(2))
          : (modCallables !== null ? `N/A (${modCallables} callables)` : "N/A");
        metricPills.push(el("span", {
          className: "pill pill-blue",
          title: "Mean cyclomatic complexity across callables in this module",
          text: `CC mean: ${modCcMeanText}`,
        }));
      }
      if (modOwnerLink) {
        metricPills.push({ __w35Row: ["Max CC owner", modOwnerLink, "Click to navigate to callable owning peak cyclomatic complexity"] });
      }
    }
    if (metricPills.length) {
      const mRows = metricPills.map((p) => {
        if (p && p.__w35Row) return p.__w35Row;
        const txt = String((p && p.textContent) || "").trim();
        const sepIdx = txt.indexOf(":");
        if (sepIdx > 0) return [txt.slice(0, sepIdx).trim(), txt.slice(sepIdx + 1).trim(), p.title || ""];
        const eqIdx = txt.indexOf("=");
        if (eqIdx > 0) return [txt.slice(0, eqIdx).trim(), txt.slice(eqIdx + 1).trim(), p.title || ""];
        const spIdx = txt.indexOf(" ");
        if (spIdx > 0) return [txt.slice(0, spIdx).trim(), txt.slice(spIdx + 1).trim(), p.title || ""];
        return ["Status", txt, p.title || ""];
      });
      body.appendChild(el("div", { className: "insp-section" }, el("h4", { className: "insp-section-title", text: "Metrics" }), buildMetricsTable(mRows)));
    }
    if (sel.kind === "module") {
      renderCcDistributionSection(body, data);
    }
    if (sel.kind === "module" || sel.kind === "class" || sel.kind === "function" || sel.kind === "method") {
      renderMovementAndFanSection(body, data);
    }

    // Wave 35: Z2 Class Structural Cohesion connected components with neutral N/A guards.
    if (sel.kind === "class" && data.cohesion && typeof data.cohesion === "object") {
      const coh = data.cohesion;
      const cohStatus = String(coh.status || "");
      const statusLabel = formatCohesionStatusLabel(cohStatus);
      const isMeasured = cohStatus === "measured";
      const isPartialDynamic = cohStatus === "partial_dynamic";
      const isNa = cohStatus.startsWith("na_") || (!isMeasured && !isPartialDynamic);
      const cohSec = el("div", { className: "insp-section insp-cohesion-section" },
        el("h4", { className: "insp-section-title", text: "Cohesion" })
      );
      if (isNa || isPartialDynamic) {
        cohSec.appendChild(el("div", { className: "pill-list" },
          el("span", {
            className: "pill pill-slate insp-cohesion-badge-neutral",
            "data-hover-detail": isPartialDynamic
              ? "Dynamic self attribute access (getattr/setattr/delattr) detected; static components shown below when observed."
              : "Attribute-sharing cohesion is structurally not applicable for this class. Neutral indicator, never a quality alert.",
            tabindex: "0",
            text: statusLabel,
          })
        ));
      } else {
        const cohRows = [
          ["Status", statusLabel, "Connected components of eligible instance methods sharing self.<attr>"],
          ["Components", coh.component_count !== null && coh.component_count !== undefined ? String(coh.component_count) : "N/A", "Number of connected method groups"],
          ["Methods counted", String(coh.methods_counted ?? 0), "Eligible instance methods analyzed"],
          ["Attributes counted", String(coh.attributes_counted ?? 0), "Distinct self.<attr> attributes accessed"],
          ["Methods without attrs", String(coh.methods_without_attributes ?? 0), "Eligible instance methods accessing zero instance attributes"],
        ];
        cohSec.appendChild(buildMetricsTable(cohRows));
      }
      const comps = Array.isArray(coh.components) ? coh.components : [];
      if ((isMeasured || isPartialDynamic) && comps.length) {
        const methodByName = new Map((Array.isArray(data.methods) ? data.methods : []).map((m) => [m.name, m]));
        cohSec.appendChild(el("div", { className: "insp-cohesion-groups" }, comps.map((comp, idx) => {
          const methods = Array.isArray(comp.methods) ? comp.methods : [];
          const attrs = Array.isArray(comp.shared_attributes) ? comp.shared_attributes : [];
          return el("div", { className: "insp-cohesion-group" },
            el("div", { className: "insp-cohesion-group-head", text: `Component ${idx + 1} (${methods.length} ${methods.length === 1 ? "method" : "methods"})` }),
            el("div", { className: "pill-list" }, methods.map((mName) => {
              const target = methodByName.get(mName);
              return target
                ? el("button", {
                    type: "button",
                    className: "pill pill-blue pill-btn mono",
                    text: `${mName}()`,
                    onClick: () => selectEntity({
                      kind: "method",
                      id: target.id,
                      name: target.name,
                      module: sel.module,
                      context: sel.context,
                      data: target,
                    }),
                  })
                : el("span", { className: "pill pill-slate mono", text: `${mName}()` });
            })),
            attrs.length
              ? el("div", { className: "insp-cohesion-attrs", text: `Shared attributes: ${attrs.join(", ")}` })
              : el("div", { className: "insp-cohesion-attrs", text: "Shared attributes: none" })
          );
        })));
      }
      body.appendChild(cohSec);
    }

    if ((sel.kind === "module" || sel.kind === "function" || sel.kind === "method") && commit) {
      renderEffectsInspectorSection(body, sel, commit, repoRoot);
      renderOwnershipInspectorSection(body, sel, commit, repoRoot);
    }

    if (sel.kind === "module" && commit) {
      renderConfigInspectorSection(body, sel, commit, repoRoot);
      renderConcurrencyInspectorSection(body, sel, commit, repoRoot);
      renderOwnershipInspectorSection(body, sel, commit, repoRoot);
    }

    if ((sel.kind === "module" || sel.kind === "function" || sel.kind === "method") && commit) {
      renderErrorPropagationInspectorSection(body, sel, commit, repoRoot);
    }

    if (sel.kind === "module" && commit) {
      renderRelationalSummary(body, sel, commit);
      const modById = new Map((commit.modules || []).map((m) => [m.id, m]));
      const modByName = new Map((commit.modules || []).map((m) => [m.module_name, m]));
      const rawImports = Array.isArray(data.imports) ? data.imports : [];
      const internalImports = [];
      const externalImports = [];
      for (const imp of rawImports) {
        const target = modById.get(imp) || modByName.get(imp);
        if (target) internalImports.push(target);
        else externalImports.push(String(imp));
      }
      const importedBy = [];
      for (const e of (commit.edges && commit.edges.module_deps) || []) {
        const s = e.source || e[0];
        const t = e.target || e[1];
        if (t === sel.id && s !== sel.id) {
          const srcMod = modById.get(s) || modByName.get(s);
          if (srcMod) importedBy.push(srcMod);
        }
      }
      if (internalImports.length) {
        body.appendChild(el("div", { className: "insp-section" },
          el("h4", { className: "insp-section-title", text: `Internal Imports (${internalImports.length})` }),
          el("div", { className: "pill-list" }, internalImports.map((m) => el("button", {
            type: "button",
            className: "pill pill-blue pill-btn",
            text: m.short_name || m.module_name || m.id,
            onClick: () => selectEntity({ kind: "module", id: m.id, name: m.short_name || m.module_name || m.id, module: m.id, context: m.context, data: m }),
          })))
        ));
      }
      if (externalImports.length) {
        body.appendChild(el("div", { className: "insp-section" },
          el("h4", { className: "insp-section-title", text: `External Imports (${externalImports.length})` }),
          el("div", { className: "pill-list" }, externalImports.slice(0, 24).map((imp) => el("span", { className: "pill pill-slate mono", text: imp })))
        ));
      }
      if (importedBy.length) {
        body.appendChild(el("div", { className: "insp-section" },
          el("h4", { className: "insp-section-title", text: `Direct Importers (${importedBy.length})` }),
          el("div", { className: "pill-list" }, importedBy.map((m) => el("button", {
            type: "button",
            className: "pill pill-amber pill-btn",
            text: m.short_name || m.module_name || m.id,
            onClick: () => selectEntity({ kind: "module", id: m.id, name: m.short_name || m.module_name || m.id, module: m.id, context: m.context, data: m }),
          })))
        ));
      }
      const clsList = Array.isArray(data.classes) ? data.classes : [];
      const fnList = Array.isArray(data.functions) ? data.functions : [];
      if (clsList.length || fnList.length) {
        body.appendChild(el("div", { className: "insp-section" },
          el("h4", { className: "insp-section-title", text: `Declared Symbols (${clsList.length} cls · ${fnList.length} fn)` }),
          el("div", { className: "pill-list" }, [
            ...clsList.map((cls) => el("button", {
              type: "button",
              className: "pill pill-purple pill-btn",
              text: cls.name,
              onClick: () => selectEntity({ kind: "class", id: cls.id, name: cls.name, module: data.id, context: data.context, data: cls }),
            })),
            ...fnList.map((fn) => el("button", {
              type: "button",
              className: "pill pill-teal pill-btn",
              text: `${fn.name}()`,
              onClick: () => selectEntity({ kind: "function", id: fn.id, name: fn.name, module: data.id, context: data.context, data: fn }),
            })),
          ])
        ));
      }
      renderRefEvidencesSection(body, sel, commit, repoRoot);
    }

    if (data.doc_summary || data.doc) body.appendChild(el("div", { className: "insp-section" }, el("h4", { className: "insp-section-title", text: "Summary" }), el("div", { className: "kv-val", text: data.doc_summary || data.doc })));
    if (data.doc_args && Object.keys(data.doc_args).length) body.appendChild(buildKVSection("Args", data.doc_args));
    if (data.doc_attributes && Object.keys(data.doc_attributes).length) body.appendChild(buildKVSection("Attributes", data.doc_attributes));
    if (data.doc_returns) body.appendChild(el("div", { className: "insp-section" }, el("h4", { className: "insp-section-title", text: "Returns" }), el("div", { className: "kv-val", text: data.doc_returns })));
    if (data.doc_raises && Object.keys(data.doc_raises).length) body.appendChild(buildKVSection("Raises", data.doc_raises));

    if (Array.isArray(data.decorators) && data.decorators.length) body.appendChild(el("div", { className: "insp-section" }, el("h4", { className: "insp-section-title", text: "Decorators" }), el("div", { className: "pill-list" }, data.decorators.map((d) => el("span", { className: "pill pill-amber mono", text: String(d).startsWith("@") ? String(d) : `@${d}` })))));
    if (Array.isArray(data.fields) && data.fields.length) {
      const fMap = {};
      for (const f of data.fields) fMap[f.name] = `${f.annotation || "Any"}${f.default ? ` = ${f.default}` : ""}`;
      body.appendChild(buildKVSection("Fields", fMap));
    }
    if (Array.isArray(data.enum_members) && data.enum_members.length) {
      const eMap = {};
      for (const em of data.enum_members) eMap[em.name] = String(em.value ?? "");
      body.appendChild(buildKVSection("Enum Members", eMap));
    }
    if (Array.isArray(data.compositions) && data.compositions.length) {
      const cMap = {};
      for (const cp of data.compositions) cMap[cp.field] = cp.target;
      body.appendChild(buildKVSection("Compositions", cMap));
    }

    if ((sel.kind === "class" || sel.kind === "method" || sel.kind === "function") && commit) {
      // Wave 35: Display categorized calls_resolved and occurrence/distinct counts for Z3 callables.
      if ((sel.kind === "method" || sel.kind === "function") && data.calls_resolved && typeof data.calls_resolved === "object") {
        const cr = data.calls_resolved;
        const projCalls = Array.isArray(cr.project) ? cr.project : [];
        const extCalls = Array.isArray(cr.external) ? cr.external : [];
        const biCalls = Array.isArray(cr.builtin) ? cr.builtin : [];
        const dynCalls = Array.isArray(cr.dynamic) ? cr.dynamic : [];
        const occ = typeof data.call_occurrences === "number" ? data.call_occurrences : null;
        const dist = typeof data.distinct_call_targets === "number"
          ? data.distinct_call_targets
          : (projCalls.length + extCalls.length + biCalls.length + dynCalls.length);
        const crSummaryRows = [];
        if (occ !== null) {
          crSummaryRows.push(["Call occurrences", String(occ), "Total static call sites inside callable body"]);
        }
        crSummaryRows.push(["Distinct call targets", String(dist), "Unique resolved call targets across project, external, builtin, and dynamic buckets"]);
        if (typeof data.fan_in_callers === "number") {
          crSummaryRows.push(["Fan-in callers", String(data.fan_in_callers), "Distinct project callables whose resolved project calls target this callable"]);
        }
        const crSec = el("div", { className: "insp-section" },
          el("h4", { className: "insp-section-title", text: "Resolved Calls" }),
          buildMetricsTable(crSummaryRows)
        );
        const appendBucket = (label, items, clsName, clickable) => {
          if (!items.length) return;
          crSec.appendChild(el("details", { className: "insp-details", open: clickable ? true : undefined },
            el("summary", { text: `${label} (${items.length})` }),
            el("div", { className: "pill-list" }, items.slice(0, 32).map((item) => clickable
              ? el("button", { type: "button", className: `pill ${clsName} pill-btn mono`, text: String(item), onClick: () => jumpBySymbolName(String(item)) })
              : el("span", { className: `pill ${clsName} mono`, text: String(item) })
            ))
          ));
        };
        appendBucket("Project", projCalls, "pill-blue", true);
        appendBucket("External", extCalls, "pill-slate", false);
        appendBucket("Builtin", biCalls, "pill-teal", false);
        appendBucket("Dynamic", dynCalls, "pill-amber", false);
        body.appendChild(crSec);
      }

      const callers = collectCallersForSymbol(commit, sel);
      if (callers.length) {
        body.appendChild(el("div", { className: "insp-section" },
          el("h4", { className: "insp-section-title", text: `Callers (${callers.length})` }),
          el("div", { className: "pill-list" }, callers.slice(0, 24).map((caller) => el("button", {
            type: "button",
            className: "pill pill-amber pill-btn",
            text: caller.name,
            onClick: () => selectEntity(caller),
          })))
        ));
      }
      if (Array.isArray(data.calls) && data.calls.length) {
        const grouped = classifySymbolCalls(commit, data.calls);
        if (grouped.resolved.length) {
          body.appendChild(el("div", { className: "insp-section" },
            el("h4", { className: "insp-section-title", text: `Project Calls (Resolved · ${grouped.resolved.length})` }),
            el("div", { className: "pill-list" }, grouped.resolved.slice(0, 24).map((item) => el("button", {
              type: "button",
              className: "pill pill-blue pill-btn",
              text: item.name,
              onClick: () => selectEntity(item.target),
            })))
          ));
        }
        if (grouped.external.length) {
          body.appendChild(el("div", { className: "insp-section" },
            el("details", { className: "insp-details" },
              el("summary", { text: `External & Builtin Calls (${grouped.external.length})` }),
              el("div", { className: "pill-list" }, grouped.external.slice(0, 32).map((ext) => el("span", { className: "pill pill-slate mono", text: ext })))
            )
          ));
        }
      }
    } else if (Array.isArray(data.calls) && data.calls.length) {
      body.appendChild(el("div", { className: "insp-section" }, el("h4", { className: "insp-section-title", text: "Calls" }), el("div", { className: "pill-list" }, data.calls.slice(0, 24).map((cal) => el("button", { type: "button", className: "pill pill-blue pill-btn", text: cal, onClick: () => jumpBySymbolName(cal) })))));
    }

    if (Array.isArray(data.raises) && data.raises.length) body.appendChild(el("div", { className: "insp-section" }, el("h4", { className: "insp-section-title", text: "Raises" }), el("div", { className: "pill-list" }, data.raises.map((rz) => el("span", { className: "pill pill-rose mono", text: rz })))));
    if (Array.isArray(data.comments) && data.comments.length) body.appendChild(el("div", { className: "insp-section" }, el("h4", { className: "insp-section-title", text: "Inline Comments" }), el("ul", { className: "kv-list" }, data.comments.slice(0, 12).map((cm) => el("li", { className: "kv-val", text: cm })))));
    if (Array.isArray(data.mapped_tests) && data.mapped_tests.length) body.appendChild(el("div", { className: "insp-section" }, el("h4", { className: "insp-section-title", text: "Mapped Tests" }), el("div", { className: "pill-list" }, data.mapped_tests.map((t) => el("span", { className: "pill pill-green mono", text: `${t.path.split("/").pop()} (${t.count || 0})` })))));

    const linKey = `${sel.module || ""}::${sel.kind}::${sel.name}`;
    const lin = lineageMap[linKey] || Object.values(lineageMap).find((x) => x.symbol === sel.name);
    if (lin && Array.isArray(lin.history) && lin.history.length) {
      const activeIndices = getActiveBranchIndices();
      const activeSet = new Set(activeIndices);
      const branchHistory = lin.history.filter((h) => activeSet.has(h.index));
      const displayHistory = branchHistory.length ? branchHistory : lin.history;
      const crossBranch = branchHistory.length === 0;
      body.appendChild(el("div", { className: "insp-section" },
        el("h4", { className: "insp-section-title", text: crossBranch ? "Commit History (All Branches)" : "Commit History" }),
        el("ul", { className: "history-list" }, displayHistory.slice().reverse().slice(0, 12).map((h) => {
          const histCommit = typeof h.index === "number" ? commits[h.index] : null;
          const branchTag = crossBranch && histCommit && Array.isArray(histCommit.branches) && histCommit.branches.length
            ? histCommit.branches[0]
            : null;
          return el("li", {}, el("button", {
            type: "button",
            className: "btn history-btn",
            onClick: () => {
              if (typeof h.index !== "number" || h.index < 0 || h.index >= commits.length) return;
              const pos = getActiveBranchIndices().indexOf(h.index);
              if (pos >= 0) {
                state.branchPos = pos;
                state.commitIndex = h.index;
                state.diffCache = null;
                renderAll();
                return;
              }
              const targetBranch = branches.find((b) => b.commit_indices.includes(h.index));
              if (targetBranch) {
                state.activeBranch = targetBranch.name;
                const newPos = targetBranch.commit_indices.indexOf(h.index);
                state.branchPos = newPos >= 0 ? newPos : 0;
                state.commitIndex = h.index;
                populateBranchSelect();
                syncSliderBounds();
                populateDiffPickers();
                state.diffCache = null;
                renderAll();
                announce(`Switched to branch ${targetBranch.name} for commit ${String(h.sha || "").slice(0, 7)}`);
              }
            },
          },
          el("span", { className: "pill pill-slate mono", text: String(h.sha || "").slice(0, 7) }),
          branchTag ? el("span", { className: "pill pill-purple mono", text: branchTag }) : null,
          el("span", { className: "commit-subj", text: h.subject || h.change || "" })));
        }))
      ));
    }

    const snippet = data.snippet || "";
    if (snippet || state.mode === "diff") {
      const codeSection = el("div", { className: "insp-section" });
      if (state.mode === "diff") {
        codeSection.appendChild(el("h4", { className: "insp-section-title", text: "Unified Diff (Base A → Target B)" }));
        codeSection.appendChild(renderUnifiedDiff(findSnippetInCommit(getBaseCommit(), sel.id) || "", snippet));
      } else {
        codeSection.appendChild(el("h4", { className: "insp-section-title", text: "Source Snippet" }));
        codeSection.appendChild(renderHighlightedPython(snippet));
      }
      body.appendChild(codeSection);
    }

    if (sel.kind === "module") {
      renderSourcePreview(body, data, repoPath);
    }
  }

  function buildKVSection(title, obj) {
    return el("div", { className: "insp-section" },
      el("h4", { className: "insp-section-title", text: title }),
      el("div", { className: "kv-list" }, Object.entries(obj).map(([k, v]) =>
        el("div", { className: "kv-row" }, el("span", { className: "kv-key", text: k }), el("span", { className: "kv-val", text: String(v) }))
      ))
    );
  }

  function findSnippetInCommit(commit, targetId) {
    if (!commit || !targetId) return "";
    for (const m of commit.modules || []) {
      for (const cls of m.classes || []) {
        for (const meth of cls.methods || []) if (meth.id === targetId) return meth.snippet || "";
      }
      for (const fn of m.functions || []) if (fn.id === targetId) return fn.snippet || "";
    }
    return "";
  }

  function jumpBySymbolName(name) {
    const c = getActiveCommit();
    if (!c) return;
    const clean = name.split(".").pop();
    for (const m of c.modules || []) {
      for (const cls of m.classes || []) {
        if (cls.name === clean) return selectEntity({ kind: "class", id: cls.id, name: cls.name, module: m.id, context: m.context, data: cls });
        for (const meth of cls.methods || []) if (meth.name === clean) return selectEntity({ kind: "method", id: meth.id, name: meth.name, module: m.id, context: m.context, data: meth });
      }
      for (const fn of m.functions || []) if (fn.name === clean) return selectEntity({ kind: "function", id: fn.id, name: fn.name, module: m.id, context: m.context, data: fn });
    }
  }

  // Python Syntax Highlighter & LCS Unified Diff
  const PY_KEYWORDS = new Set([
    "def", "class", "async", "await", "return", "if", "elif", "else", "for", "while",
    "try", "except", "finally", "with", "as", "import", "from", "raise", "pass",
    "break", "continue", "yield", "lambda", "and", "or", "not", "in", "is", "None",
    "True", "False", "match", "case", "assert",
  ]);
  const PY_TOKEN_RE = /(#.*$|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|@\w+|\b\d+(?:\.\d+)?\b|\b[A-Za-z_]\w*\b)/gm;

  function renderHighlightedPython(code) {
    const pre = el("pre", { className: "code-block" });
    let last = 0;
    const src = String(code || "");
    PY_TOKEN_RE.lastIndex = 0;
    let m;
    while ((m = PY_TOKEN_RE.exec(src)) !== null) {
      if (m.index > last) pre.appendChild(document.createTextNode(src.slice(last, m.index)));
      const tok = m[0];
      let cls = "";
      if (tok.startsWith("#")) cls = "tok-com";
      else if (tok.startsWith('"') || tok.startsWith("'")) cls = "tok-str";
      else if (tok.startsWith("@")) cls = "tok-dec";
      else if (/^\d/.test(tok)) cls = "tok-num";
      else if (PY_KEYWORDS.has(tok)) cls = "tok-kw";
      else if (/^[A-Z][A-Za-z0-9_]*$/.test(tok)) cls = "tok-type";
      pre.appendChild(cls ? el("span", { className: cls, text: tok }) : document.createTextNode(tok));
      last = PY_TOKEN_RE.lastIndex;
    }
    if (last < src.length) pre.appendChild(document.createTextNode(src.slice(last)));
    return pre;
  }

  function renderUnifiedDiff(oldText, newText) {
    const pre = el("pre", { className: "code-block" });
    const a = String(oldText || "").split("\n");
    const b = String(newText || "").split("\n");
    const m = Math.min(a.length, 200);
    const n = Math.min(b.length, 200);
    const dp = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
    for (let i = m - 1; i >= 0; i--) {
      for (let j = n - 1; j >= 0; j--) {
        dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
      }
    }
    let i = 0;
    let j = 0;
    while (i < m && j < n) {
      if (a[i] === b[j]) { pre.appendChild(el("span", { className: "diff-line diff-ctx", text: `  ${a[i]}` })); i += 1; j += 1; }
      else if (dp[i + 1][j] >= dp[i][j + 1]) { pre.appendChild(el("span", { className: "diff-line diff-del", text: `- ${a[i]}` })); i += 1; }
      else { pre.appendChild(el("span", { className: "diff-line diff-add", text: `+ ${b[j]}` })); j += 1; }
    }
    while (i < m) pre.appendChild(el("span", { className: "diff-line diff-del", text: `- ${a[i++]}` }));
    while (j < n) pre.appendChild(el("span", { className: "diff-line diff-add", text: `+ ${b[j++]}` }));
    return pre;
  }

  // ── Native Modal Quick Search Dialog (Ctrl+K / /) ───────────────────────────
  let searchItems = [];

  function initSearchDialog() {
    const dialog = document.getElementById("search-dialog");
    const input = document.getElementById("search-input");
    document.getElementById("btn-open-search").addEventListener("click", openSearchDialog);
    input.addEventListener("input", () => renderSearchResults(input.value.trim().toLowerCase()));
    input.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        if (dialog.open) dialog.close();
        return;
      }
      const rows = Array.from(document.querySelectorAll("#search-results .search-item"));
      if (!rows.length) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        state.searchActiveIdx = (state.searchActiveIdx + 1) % rows.length;
        updateSearchHighlight(rows);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        state.searchActiveIdx = (state.searchActiveIdx - 1 + rows.length) % rows.length;
        updateSearchHighlight(rows);
      } else if (e.key === "Home") {
        e.preventDefault();
        state.searchActiveIdx = 0;
        updateSearchHighlight(rows);
      } else if (e.key === "End") {
        e.preventDefault();
        state.searchActiveIdx = rows.length - 1;
        updateSearchHighlight(rows);
      } else if (e.key === "Enter") {
        e.preventDefault();
        rows[state.searchActiveIdx]?.click();
      }
    });
    dialog.addEventListener("close", () => { dialog.returnValue = ""; });
    if (!("closedBy" in HTMLDialogElement.prototype)) {
      dialog.addEventListener("click", (event) => {
        if (event.target !== dialog) return;
        const rect = dialog.getBoundingClientRect();
        const inside = rect.top <= event.clientY && event.clientY <= rect.top + rect.height &&
                       rect.left <= event.clientX && event.clientX <= rect.left + rect.width;
        if (!inside) dialog.close();
      });
    }
  }

  function buildSearchIndex() {
    const c = getActiveCommit();
    const list = [];
    if (!c) return list;
    for (const ctx of c.contexts || []) list.push({ label: ctx.name || ctx.id, sub: `context · ${ctx.zone || ""}`, kind: "context", id: ctx.id, context: ctx.id, module: null, data: ctx });
    for (const m of c.modules || []) {
      list.push({ label: m.short_name || m.module_name, sub: m.repo_path || m.module_name, kind: "module", id: m.id, context: m.context, module: m.id, data: m });
      for (const cls of m.classes || []) {
        list.push({ label: cls.name, sub: `${m.short_name} · class`, kind: "class", id: cls.id, context: m.context, module: m.id, data: cls });
        for (const meth of cls.methods || []) list.push({ label: `${cls.name}.${meth.name}`, sub: `${m.short_name} · method`, kind: "method", id: meth.id, context: m.context, module: m.id, data: meth });
      }
      for (const fn of m.functions || []) list.push({ label: fn.name, sub: `${m.short_name} · function`, kind: "function", id: fn.id, context: m.context, module: m.id, data: fn });
    }
    const seenRefs = new Set();
    const pushRef = (raw) => {
      const docId = normalizeDocId(raw);
      if (!docId || seenRefs.has(docId)) return;
      seenRefs.add(docId);
      const doc = documentsMap && documentsMap[docId];
      const sub = (doc && doc.path) || (String(raw).includes("/") ? String(raw) : "ADR / SPEC ref");
      list.push({ label: docId, sub, kind: "ref", id: docId });
    };
    for (const ref of [...(c.adrs || []), ...(c.specs || [])]) pushRef(ref);
    for (const docId of Object.keys(documentsMap || {})) pushRef(docId);
    return list;
  }

  function openSearchDialog() {
    const dialog = document.getElementById("search-dialog");
    const input = document.getElementById("search-input");
    searchItems = buildSearchIndex();
    input.value = "";
    state.searchActiveIdx = 0;
    renderSearchResults("");
    if (!dialog.open) dialog.showModal();
    input.focus();
  }

  function updateSearchHighlight(rows) {
    rows.forEach((r, i) => r.classList.toggle("is-active", i === state.searchActiveIdx));
    rows[state.searchActiveIdx]?.scrollIntoView({ block: "nearest" });
  }

  function appendSearchMatchHighlight(parent, text, query) {
    const str = String(text || "");
    const q = String(query || "").trim();
    if (!q) {
      parent.appendChild(document.createTextNode(str));
      return;
    }
    const lowerStr = str.toLowerCase();
    const lowerQ = q.toLowerCase();
    let idx = 0;
    let found = lowerStr.indexOf(lowerQ, idx);
    while (found >= 0) {
      if (found > idx) parent.appendChild(document.createTextNode(str.slice(idx, found)));
      const mark = document.createElement("mark");
      mark.className = "search-match";
      mark.textContent = str.slice(found, found + q.length);
      parent.appendChild(mark);
      idx = found + q.length;
      found = lowerStr.indexOf(lowerQ, idx);
    }
    if (idx < str.length) parent.appendChild(document.createTextNode(str.slice(idx)));
  }

  function renderSearchResults(q) {
    const ul = document.getElementById("search-results");
    clear(ul);
    const query = String(q || "").trim().toLowerCase();
    const matched = searchItems.filter((it) => !query || it.label.toLowerCase().includes(query) || it.sub.toLowerCase().includes(query));

    const symbolHits = [];
    const fileHits = [];
    const refHits = [];
    for (const it of matched) {
      if (it.kind === "ref") refHits.push(it);
      else if (it.kind === "module" || it.kind === "context") fileHits.push(it);
      else symbolHits.push(it);
    }

    const groups = [
      { title: `Symbols (${symbolHits.length})`, items: symbolHits.slice(0, 20) },
      { title: `Files / Modules (${fileHits.length})`, items: fileHits.slice(0, 15) },
      { title: `ADRs / SPECs (${refHits.length})`, items: refHits.slice(0, 15) },
    ];

    state.searchActiveIdx = 0;
    let flatIdx = 0;
    for (const group of groups) {
      ul.appendChild(el("li", { className: "search-group-header", role: "presentation", text: group.title }));
      for (const it of group.items) {
        const labelSpan = el("span", { className: "mono" });
        appendSearchMatchHighlight(labelSpan, it.label, query);
        const subSpan = el("span", { className: "search-item-sub" });
        appendSearchMatchHighlight(subSpan, it.sub, query);
        const isFirst = flatIdx === 0;
        flatIdx += 1;
        ul.appendChild(el("li", {}, el("button", {
          type: "button",
          className: `search-item${isFirst ? " is-active" : ""}`,
          role: "option",
          onClick: () => {
            document.getElementById("search-dialog").close();
            if (it.kind === "ref") {
              openDocumentReader(it.id);
            } else {
              selectEntity({ kind: it.kind, id: it.id, name: it.label, module: it.module, context: it.context, data: it.data });
              if (!state.inspectorOpen) toggleInspector(true);
            }
          },
        }, el("span", {}, labelSpan, " ", subSpan), el("span", { className: "pill pill-slate", text: it.kind }))));
      }
    }
  }

  // ── Unified Exports Popover Menu ────────────────────────────────────────────
  function updateExportsContextSummary() {
    const summaryEl = document.getElementById("exports-context-summary");
    if (!summaryEl) return;
    const c = getActiveCommit();
    const repo = String(payload.repo_name || "ATL");
    const selfTag = "";
    const sha = c ? (c.short_sha || String(c.sha || "").slice(0, 7)) : "n/a";
    const dateStr = c ? (formatHumanDate(c.iso_date, c.file_ts) || "") : "";
    const activeTabBtn = document.querySelector(`[role="tab"][data-panel="${state.activeTab}"]`);
    const projLabel = activeTabBtn ? activeTabBtn.textContent.trim() : state.activeTab;
    const scopePart = state.scope.module
      ? state.scope.module.split(".").pop()
      : (state.scope.context || "All");
    const sizeScale = getActiveGraphSizeScale(c);
    const legend = collectExportLegendEntries(state.activeTab, c);
    summaryEl.textContent = [
      `Repo: ${repo}${selfTag} · Branch: ${state.activeBranch}`,
      `Commit: ${sha}${dateStr ? ` (${dateStr})` : ""}`,
      `View: ${projLabel} · Lens: ${state.lens} · Size: ${sizeScale.label} · Scope: ${scopePart}`,
      `Legend: ${legend.swatches.map((s) => s.label).join(", ")}`,
    ].join("\n");
  }

  function closeExportsPopover() {
    const pop = document.getElementById("exports-popover");
    const btn = document.getElementById("btn-exports-menu");
    if (!pop) return;
    if (typeof pop.hidePopover === "function" && "popover" in HTMLElement.prototype) {
      try { if (pop.matches(":popover-open")) pop.hidePopover(); } catch (_err) { /* ignore */ }
    }
    pop.classList.remove("is-open");
    if (btn) btn.setAttribute("aria-expanded", "false");
  }

  function positionExportsPopover(btn, pop) {
    const r = btn.getBoundingClientRect();
    const popWidth = Math.max(260, pop.offsetWidth || 260);
    const popHeight = Math.max(160, pop.offsetHeight || 180);
    const pad = 8;
    let left = Math.round(r.left);
    if (left + popWidth > window.innerWidth - pad) {
      left = Math.round(r.right - popWidth);
    }
    left = clamp(left, pad, Math.max(pad, window.innerWidth - popWidth - pad));
    let top = Math.round(r.bottom + 4);
    if (top + popHeight > window.innerHeight - pad && r.top > popHeight + pad) {
      top = Math.round(r.top - popHeight - 4);
    }
    pop.style.left = `${left}px`;
    pop.style.top = `${top}px`;
    pop.style.right = "auto";
  }

  function initExportsMenu() {
    const btn = document.getElementById("btn-exports-menu");
    const pop = document.getElementById("exports-popover");
    const svgBtn = document.getElementById("btn-export-svg");
    const pngBtn = document.getElementById("btn-export-png");
    const htmlBtn = document.getElementById("btn-export-offline-html");

    if (svgBtn) {
      svgBtn.addEventListener("click", () => {
        closeExportsPopover();
        exportCurrentSVG();
      });
    }
    if (pngBtn) {
      pngBtn.addEventListener("click", () => {
        closeExportsPopover();
        exportCurrentPNG();
      });
    }
    if (htmlBtn) {
      htmlBtn.hidden = !workspaceState.serverMode;
      htmlBtn.addEventListener("click", () => {
        closeExportsPopover();
        void exportWorkspaceProjectHtml();
      });
    }
    if (!btn || !pop) return;

    const getVisibleMenuItems = () =>
      Array.from(pop.querySelectorAll('[role="menuitem"]')).filter((item) => !item.hidden);

    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (htmlBtn) htmlBtn.hidden = !workspaceState.serverMode;
      const supportsPopover = "popover" in HTMLElement.prototype && typeof pop.showPopover === "function";
      const isOpen = supportsPopover ? pop.matches(":popover-open") : pop.classList.contains("is-open");
      if (isOpen) {
        closeExportsPopover();
        return;
      }
      updateExportsContextSummary();
      positionExportsPopover(btn, pop);
      if (supportsPopover) {
        pop.showPopover();
      } else {
        pop.classList.add("is-open");
      }
      positionExportsPopover(btn, pop);
      btn.setAttribute("aria-expanded", "true");
    });

    pop.addEventListener("keydown", (ev) => {
      const items = getVisibleMenuItems();
      if (!items.length) return;
      const idx = items.indexOf(document.activeElement);
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        items[(idx + 1) % items.length].focus();
      } else if (ev.key === "ArrowUp") {
        ev.preventDefault();
        items[(idx - 1 + items.length) % items.length].focus();
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        closeExportsPopover();
        btn.focus();
      }
    });

    pop.addEventListener("toggle", () => {
      if ("popover" in HTMLElement.prototype) {
        btn.setAttribute("aria-expanded", String(pop.matches(":popover-open")));
      }
    });

    document.addEventListener("click", (ev) => {
      if (!pop.contains(ev.target) && ev.target !== btn && !btn.contains(ev.target)) {
        closeExportsPopover();
      }
    });
  }

  // ── Export SVG / PNG (2x) ───────────────────────────────────────────────────
  function getActiveSVG() {
    if (state.activeTab === "panel-treemap") return document.getElementById("treemap-svg");
    if (state.activeTab === "panel-dsm") return document.getElementById("dsm-svg");
    if (state.activeTab === "panel-analytics") return document.getElementById("evolution-svg");
    return null;
  }

  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function buildExportLegendSvgGroup(w, yTop, legendH, legend) {
    const g = svgEl("g", {});
    g.appendChild(svgEl("rect", { x: 0, y: yTop, width: w, height: legendH, fill: "#ffffff" }));
    g.appendChild(svgEl("line", { x1: 0, y1: yTop, x2: w, y2: yTop, stroke: "#cbd5e1", "stroke-width": 1 }));
    g.appendChild(svgEl("text", { x: 20, y: yTop + 18, "font-family": "sans-serif", "font-size": 11, "font-weight": 700, fill: "#0f172a" }, trunc(legend.title, 125)));
    let curX = 20;
    const swY = yTop + 28;
    for (const sw of legend.swatches) {
      const boxW = 12;
      const labelText = String(sw.label || "");
      const estW = boxW + 6 + labelText.length * 6.4 + 14;
      if (curX + estW > w - 16) break;
      const rectAttrs = { x: curX, y: swY, width: boxW, height: boxW, rx: 2, fill: sw.color || "#f8fafc", stroke: sw.dashed ? "#64748b" : "#94a3b8", "stroke-width": 1 };
      if (sw.dashed) rectAttrs["stroke-dasharray"] = "3 2";
      g.appendChild(svgEl("rect", rectAttrs));
      g.appendChild(svgEl("text", { x: curX + boxW + 5, y: swY + 10, "font-family": "sans-serif", "font-size": 10, fill: "#334155" }, labelText));
      curX += estW;
    }
    if (legend.subtitle) {
      g.appendChild(svgEl("text", { x: 20, y: yTop + 56, "font-family": "monospace", "font-size": 10, fill: "#475569" }, trunc(legend.subtitle, 140)));
    }
    return g;
  }

  function buildExportSVGString(src) {
    const c = getActiveCommit();
    const w = Math.max(960, Math.round(src.getBoundingClientRect().width || 1000));
    const h = Math.max(600, Math.round(src.getBoundingClientRect().height || 640));
    const headerH = 60;
    const legendH = 68;
    const totalH = h + headerH + legendH;
    const clone = src.cloneNode(true);
    clone.setAttribute("x", "0");
    clone.setAttribute("y", String(headerH));
    clone.setAttribute("width", String(w));
    clone.setAttribute("height", String(h));

    const selfTag = "";
    const legend = collectExportLegendEntries(state.activeTab, c);
    const metaLine = c
      ? `${state.activeBranch} · ${formatHumanDate(c.iso_date, c.file_ts)} · ${c.short_sha} · ${c.subject}`
      : `${state.activeBranch}`;

    const wrapper = svgEl("svg", { xmlns: SVG_NS, width: w, height: totalH, viewBox: `0 0 ${w} ${totalH}` },
      svgEl("defs", {}, svgEl("pattern", { id: "bp-grid", width: 28, height: 28, patternUnits: "userSpaceOnUse" },
        svgEl("path", { d: "M 28 0 L 0 0 0 28", fill: "none", stroke: "#e8edf3", "stroke-width": 1 }))),
      svgEl("rect", { width: w, height: totalH, fill: "#f8fafc" }),
      svgEl("rect", { width: w, height: totalH, fill: "url(#bp-grid)" }),
      svgEl("rect", { width: w, height: headerH, fill: "#ffffff" }),
      svgEl("line", { x1: 0, y1: headerH, x2: w, y2: headerH, stroke: "#cbd5e1", "stroke-width": 1 }),
      svgEl("text", { x: 20, y: 26, "font-family": "sans-serif", "font-size": 16, "font-weight": 700, fill: "#0f172a" }, `${payload.repo_name || "ATL"} Code Atlas${selfTag}`),
      svgEl("text", { x: 20, y: 46, "font-family": "monospace", "font-size": 11, fill: "#475569" }, trunc(metaLine, 130)),
      clone,
      buildExportLegendSvgGroup(w, headerH + h, legendH, legend)
    );
    return { svg: new XMLSerializer().serializeToString(wrapper), w, h: totalH };
  }

  function exportCurrentSVG() {
    if (state.activeTab === "panel-graph" && cyInstance) {
      const dataUrl = cyInstance.png({ full: true, scale: 2, bg: "#f8fafc" });
      const c = getActiveCommit();
      const w = 1400;
      const headerH = 60;
      const bodyH = 772;
      const legendH = 68;
      const totalH = headerH + bodyH + legendH;
      const selfTag = "";
      const legend = collectExportLegendEntries("panel-graph", c);
      const metaLine = c
        ? `${state.activeBranch} · ${formatHumanDate(c.iso_date, c.file_ts)} · ${c.short_sha} · ${c.subject}`
        : `${state.activeBranch}`;
      const wrapper = svgEl("svg", { xmlns: SVG_NS, width: w, height: totalH, viewBox: `0 0 ${w} ${totalH}` },
        svgEl("rect", { width: w, height: totalH, fill: "#f8fafc" }),
        svgEl("rect", { width: w, height: headerH, fill: "#ffffff" }),
        svgEl("line", { x1: 0, y1: headerH, x2: w, y2: headerH, stroke: "#cbd5e1", "stroke-width": 1 }),
        svgEl("text", { x: 20, y: 26, "font-family": "sans-serif", "font-size": 16, "font-weight": 700, fill: "#0f172a" }, `${payload.repo_name || "ATL"} Code Atlas${selfTag}`),
        svgEl("text", { x: 20, y: 46, "font-family": "monospace", "font-size": 11, fill: "#475569" }, trunc(metaLine, 130)),
        svgEl("image", { href: dataUrl, x: 0, y: headerH, width: w, height: bodyH, preserveAspectRatio: "xMidYMid meet" }),
        buildExportLegendSvgGroup(w, headerH + bodyH, legendH, legend)
      );
      downloadBlob(new Blob([new XMLSerializer().serializeToString(wrapper)], { type: "image/svg+xml;charset=utf-8" }), `${String(payload.repo_name || "atl").toLowerCase().replace(/[^a-z0-9_-]+/g, "-")}-code-atlas.svg`);
      announce("Exported SVG diagram with identity header and legend footer.");
      return;
    }
    const src = getActiveSVG();
    if (!src) return;
    const res = buildExportSVGString(src);
    downloadBlob(new Blob([res.svg], { type: "image/svg+xml;charset=utf-8" }), `${String(payload.repo_name || "atl").toLowerCase().replace(/[^a-z0-9_-]+/g, "-")}-code-atlas.svg`);
    announce("Exported SVG diagram with identity header and legend footer.");
  }

  function exportCurrentPNG() {
    if (state.activeTab === "panel-graph" && cyInstance) {
      const dataUrl = cyInstance.png({ full: true, scale: 2, bg: "#f8fafc" });
      const img = new Image();
      img.onload = () => {
        const headerH = 104;
        const legendH = 128;
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1200, img.width);
        canvas.height = img.height + headerH + legendH;
        const ctx = canvas.getContext("2d");
        ctx.fillStyle = "#f8fafc";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, canvas.width, headerH);
        ctx.strokeStyle = "#cbd5e1";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(0, headerH);
        ctx.lineTo(canvas.width, headerH);
        ctx.stroke();

        const selfTag = "";
        ctx.fillStyle = "#0f172a";
        ctx.font = "bold 30px sans-serif";
        ctx.fillText(`${payload.repo_name || "ATL"} Code Atlas${selfTag}`, 36, 44);
        const c = getActiveCommit();
        ctx.fillStyle = "#475569";
        ctx.font = "20px monospace";
        const metaLine = c
          ? `${state.activeBranch} · ${formatHumanDate(c.iso_date, c.file_ts)} · ${c.short_sha} · ${c.subject}`
          : `${state.activeBranch}`;
        ctx.fillText(trunc(metaLine, 120), 36, 80);

        const drawX = Math.round((canvas.width - img.width) / 2);
        ctx.drawImage(img, drawX, headerH);

        const yFoot = headerH + img.height;
        const legend = collectExportLegendEntries("panel-graph", c);
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, yFoot, canvas.width, legendH);
        ctx.strokeStyle = "#cbd5e1";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(0, yFoot);
        ctx.lineTo(canvas.width, yFoot);
        ctx.stroke();

        ctx.fillStyle = "#0f172a";
        ctx.font = "bold 20px sans-serif";
        ctx.fillText(trunc(legend.title, 120), 36, yFoot + 34);
        let curX = 36;
        const swY = yFoot + 52;
        ctx.font = "18px sans-serif";
        for (const sw of legend.swatches) {
          const labelText = String(sw.label || "");
          const textW = ctx.measureText(labelText).width;
          if (curX + 26 + textW + 28 > canvas.width - 24) break;
          ctx.fillStyle = sw.color || "#f8fafc";
          ctx.fillRect(curX, swY, 20, 20);
          ctx.save();
          if (sw.dashed) ctx.setLineDash([5, 3]);
          ctx.strokeStyle = sw.dashed ? "#64748b" : "#94a3b8";
          ctx.lineWidth = 2;
          ctx.strokeRect(curX, swY, 20, 20);
          ctx.restore();
          ctx.fillStyle = "#334155";
          ctx.fillText(labelText, curX + 28, swY + 16);
          curX += 28 + textW + 28;
        }
        if (legend.subtitle) {
          ctx.fillStyle = "#475569";
          ctx.font = "17px monospace";
          ctx.fillText(trunc(legend.subtitle, 130), 36, yFoot + 106);
        }

        canvas.toBlob((blob) => { if (blob) downloadBlob(blob, `${String(payload.repo_name || "atl").toLowerCase().replace(/[^a-z0-9_-]+/g, "-")}-code-atlas-2x.png`); }, "image/png");
        announce("Exported 2x PNG diagram with identity header and legend footer.");
      };
      img.src = dataUrl;
      return;
    }
    const src = getActiveSVG();
    if (!src) return;
    const res = buildExportSVGString(src);
    const img = new Image();
    const url = URL.createObjectURL(new Blob([res.svg], { type: "image/svg+xml;charset=utf-8" }));
    img.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = res.w * 2;
      canvas.height = res.h * 2;
      const ctx = canvas.getContext("2d");
      ctx.scale(2, 2);
      ctx.drawImage(img, 0, 0);
      URL.revokeObjectURL(url);
      canvas.toBlob((blob) => { if (blob) downloadBlob(blob, `${String(payload.repo_name || "atl").toLowerCase().replace(/[^a-z0-9_-]+/g, "-")}-code-atlas-2x.png`); }, "image/png");
      announce("Exported 2x PNG diagram.");
    };
    img.onerror = () => URL.revokeObjectURL(url);
    img.src = url;
  }

  // ── Workspace Server Mode & Staged Synthesis Progress ───────────────────────
  let loadingTimerId = null;
  let loadingStartedAt = 0;

  const PROGRESS_STAGES = [
    { key: "discover", label: "Discover" },
    { key: "git_history", label: "Git History" },
    { key: "extract_ast", label: "Parse AST" },
    { key: "synthesize", label: "Synthesize" },
    { key: "done", label: "Ready" },
  ];

  function renderLoadingStages(activeStageKey) {
    const list = document.getElementById("atlas-loading-stages");
    if (!list) return;
    clear(list);
    const normKey = activeStageKey === "build_edges" ? "synthesize" : String(activeStageKey || "discover");
    const activeIdx = Math.max(0, PROGRESS_STAGES.findIndex((s) => s.key === normKey));
    PROGRESS_STAGES.forEach((stage, idx) => {
      const cls = idx < activeIdx
        ? "loading-stage-item is-done"
        : (idx === activeIdx ? "loading-stage-item is-active" : "loading-stage-item");
      list.appendChild(el("li", { className: cls, text: stage.label }));
    });
  }

  function renderMultiphaseStages(container, stages) {
    if (!container) return;
    clear(container);
    const list = Array.isArray(stages) ? stages : [];
    const maxMap = workspaceState.stageMaxProgress || (workspaceState.stageMaxProgress = {});
    for (const st of list) {
      if (!st || typeof st !== "object") continue;
      const stageId = String(st.id || st.name || "");
      const stageLabel = String(st.label || stageId || "stage");
      const stageStatus = String(st.status || st.state || "pending").toLowerCase();
      const rawCurrent = Number(st.current || 0);
      const hasTotal = st.total !== null && st.total !== undefined && Number.isFinite(Number(st.total)) && Number(st.total) > 0;
      const total = hasTotal ? Number(st.total) : null;
      const rawHasPct = hasTotal && typeof st.pct === "number" && Number.isFinite(st.pct);
      const rawPctVal = rawHasPct ? clamp(st.pct, 0, 100) : (hasTotal ? clamp((rawCurrent / total) * 100, 0, 100) : null);

      // Enforce monotonic progress watermarks within the active build.
      const prev = stageId && maxMap[stageId] ? maxMap[stageId] : { current: 0, pct: 0 };
      const current = stageStatus === "done" && hasTotal ? Math.max(prev.current, total, rawCurrent) : Math.max(prev.current, rawCurrent);
      const pctVal = hasTotal
        ? clamp(stageStatus === "done" ? 100 : Math.max(prev.pct, rawPctVal !== null ? rawPctVal : 0), 0, 100)
        : null;
      if (stageId) {
        maxMap[stageId] = {
          current,
          pct: pctVal !== null ? pctVal : prev.pct,
        };
      }

      const metaParts = [stageStatus];
      if (hasTotal) {
        metaParts.push(`${current}/${total}`);
        metaParts.push(`${Math.round(pctVal)}%`);
      } else if (current > 0) {
        metaParts.push(String(current));
      }

      const cls = stageStatus === "done"
        ? "loading-stage-item is-done"
        : (stageStatus === "running" || stageStatus === "active"
          ? "loading-stage-item is-active"
          : "loading-stage-item");

      const row = el("div", { className: `progress-stage-row ${cls}`, "data-stage-id": stageId },
        el("div", { className: "progress-stage-head" },
          el("span", { className: "progress-stage-label", text: stageLabel }),
          el("span", { className: "mono", text: metaParts.join(" · ") })
        )
      );
      const bar = el("progress", { className: "progress-stage-bar", max: "100", "aria-label": `${stageLabel} progress` });
      if (hasTotal && pctVal !== null) {
        bar.value = pctVal;
      }
      row.appendChild(bar);
      container.appendChild(row);
    }
  }

  function renderProgressDisclosure(detailsId, summaryId, listId, label, items) {
    const detailsEl = document.getElementById(detailsId);
    const summaryEl = document.getElementById(summaryId);
    const listEl = document.getElementById(listId);
    if (!detailsEl || !summaryEl || !listEl) return;
    const arr = Array.isArray(items) ? items : [];
    clear(listEl);
    summaryEl.textContent = `${label} (${arr.length})`;
    if (arr.length === 0) {
      detailsEl.hidden = true;
      return;
    }
    detailsEl.hidden = false;
    for (const entry of arr) {
      let text = "";
      if (typeof entry === "string") {
        text = entry;
      } else if (entry && typeof entry === "object") {
        const item = entry.item ? String(entry.item) : "";
        const msg = entry.message || entry.reason || entry.error || "";
        text = item && msg ? `${item}: ${msg}` : (item || String(msg));
      }
      if (text) listEl.appendChild(el("li", { text }));
    }
  }

  function updateLoadingPrevProject(prevProject, nextProject) {
    const noteEl = document.getElementById("atlas-loading-prev-project");
    if (!noteEl) return;
    const prevName = String(prevProject || "").trim();
    const nextName = String(nextProject || "").trim();
    if (prevName && nextName && prevName !== nextName) {
      noteEl.textContent = `Loading ${nextName}...`;
      noteEl.hidden = false;
      return;
    }
    noteEl.textContent = "";
    noteEl.hidden = true;
  }

  function resetMonotonicProgress(runKey) {
    workspaceState.progressRunKey = String(runKey || "");
    workspaceState.maxProgressPct = 0;
    workspaceState.maxProgressCurrent = 0;
    workspaceState.stageMaxProgress = {};
  }

  function updateProvisionalMetricsBadge(provisionalFlag) {
    const badge = document.getElementById("provisional-metrics-badge");
    if (typeof provisionalFlag === "boolean") {
      workspaceState.provisionalMetrics = provisionalFlag;
      if (payload && typeof payload === "object") {
        payload.provisional_metrics = provisionalFlag;
      }
    }
    const suffix = formatProvisionalHistoricalSuffix(payload);
    const hasIncompleteCommit = Array.isArray(commits) && commits.some((c) => getCommitIngestionState(c) !== "ready");
    const show = Boolean(workspaceState.provisionalMetrics || hasIncompleteCommit);
    if (badge) {
      badge.hidden = !show;
      badge.textContent = suffix || "Provisional metrics — historical backfill in progress";
    }
    applyProvisionalMetricHeadings();
  }

  function renderBackfillStatusStrip(statusData, currentPayload) {
    const strip = document.getElementById("backfill-status-strip");
    if (!strip) return;
    const p = currentPayload && typeof currentPayload === "object" ? currentPayload : payload;
    const s = statusData && typeof statusData === "object" ? statusData : null;
    const summary = (s && s.ingestion_summary && typeof s.ingestion_summary === "object")
      ? s.ingestion_summary
      : (p && p.ingestion_summary && typeof p.ingestion_summary === "object" ? p.ingestion_summary : null);

    const known = summary && Number.isFinite(Number(summary.known_commits))
      ? Number(summary.known_commits)
      : (Array.isArray(commits) ? commits.length : 0);
    const ready = summary && Number.isFinite(Number(summary.ready_commits))
      ? Number(summary.ready_commits)
      : (Array.isArray(commits) ? commits.filter((c) => getCommitIngestionState(c) === "ready").length : 0);
    const queued = summary && Number.isFinite(Number(summary.queued_commits))
      ? Number(summary.queued_commits)
      : (Array.isArray(commits) ? commits.filter((c) => getCommitIngestionState(c) === "queued").length : 0);
    const partial = summary && Number.isFinite(Number(summary.partial_commits))
      ? Number(summary.partial_commits)
      : (Array.isArray(commits) ? commits.filter((c) => getCommitIngestionState(c) === "partial").length : 0);
    const failed = summary && Number.isFinite(Number(summary.failed_commits))
      ? Number(summary.failed_commits)
      : (Array.isArray(commits) ? commits.filter((c) => getCommitIngestionState(c) === "failed").length : 0);

    const provisionalFlag = Boolean(
      (s && s.provisional_metrics === true)
      || (p && p.provisional_metrics === true)
      || queued > 0
      || partial > 0
    );
    const isRefreshing = Boolean(s && s.refreshing === true);
    const shouldShow = Boolean(provisionalFlag || queued > 0 || partial > 0 || isRefreshing || workspaceState.backfillWaitMessage);
    if (!shouldShow) {
      strip.hidden = true;
      return;
    }

    const projEl = document.getElementById("backfill-project-label");
    if (projEl) projEl.textContent = String((p && p.repo_name) || workspaceState.activeSlug || "Project");
    const branchEl = document.getElementById("backfill-branch-label");
    if (branchEl) branchEl.textContent = String(state.activeBranch || defaultBranchName || "HEAD");
    const targetShaRaw = (summary && summary.target_sha) || (p && p.head_sha) || "";
    const shaEl = document.getElementById("backfill-target-sha");
    if (shaEl) {
      shaEl.textContent = targetShaRaw ? String(targetShaRaw).slice(0, 7) : "";
      shaEl.hidden = !targetShaRaw;
    }

    const counterEl = document.getElementById("backfill-counter");
    if (counterEl) {
      counterEl.textContent = failed > 0
        ? `Ready ${ready}/${known} · ${failed} failed`
        : `Ready ${ready}/${known}`;
    }

    const currentItemText = s && typeof s.current_item === "string" ? s.current_item.trim() : "";
    const curEl = document.getElementById("backfill-current-item");
    if (curEl) {
      curEl.textContent = currentItemText;
      curEl.hidden = !currentItemText;
    }

    const elapsedEl = document.getElementById("backfill-elapsed");
    if (elapsedEl) {
      if (s && typeof s.elapsed_s === "number" && Number.isFinite(s.elapsed_s)) {
        elapsedEl.textContent = `${s.elapsed_s.toFixed(1)}s`;
      } else if (loadingStartedAt) {
        elapsedEl.textContent = `${((Date.now() - loadingStartedAt) / 1000).toFixed(1)}s`;
      } else {
        elapsedEl.textContent = "0.0s";
      }
    }

    const etaEl = document.getElementById("backfill-eta");
    if (etaEl) {
      etaEl.textContent = formatEtaSeconds(s ? s.eta_seconds : null);
    }

    const cacheStats = (s && s.cache_stats && typeof s.cache_stats === "object")
      ? s.cache_stats
      : (summary && summary.cache_stats && typeof summary.cache_stats === "object" ? summary.cache_stats : null);
    const cacheEl = document.getElementById("backfill-cache-hits");
    if (cacheEl) {
      if (cacheStats && Number.isFinite(Number(cacheStats.hits))) {
        cacheEl.textContent = `Cache hits: ${Number(cacheStats.hits)}`;
        cacheEl.hidden = false;
      } else {
        cacheEl.textContent = "";
        cacheEl.hidden = true;
      }
    }

    const provEl = document.getElementById("backfill-provisional-pill");
    if (provEl) {
      const completeList = summary && Array.isArray(summary.complete_metrics)
        ? summary.complete_metrics.join(", ")
        : "snapshot_ast, structure, dependencies, symbols, docs";
      const provisionalList = summary && Array.isArray(summary.provisional_metrics)
        ? summary.provisional_metrics.join(", ")
        : "churn, hotspots, dormancy, lineage, age, historical_tests";
      provEl.hidden = !provisionalFlag;
      provEl.title = `Complete: ${completeList} | Provisional: ${provisionalList}`;
    }

    const waitEl = document.getElementById("backfill-wait-notice");
    if (waitEl) {
      const waitMsg = String(workspaceState.backfillWaitMessage || "").trim();
      waitEl.textContent = waitMsg;
      waitEl.hidden = !waitMsg;
    }

    strip.hidden = false;
  }

  function refreshPayloadPreservingView(newPayload) {
    if (!newPayload || typeof newPayload !== "object") return false;
    const prevCommit = getActiveCommit();
    const prevSha = prevCommit && prevCommit.sha ? String(prevCommit.sha) : "";
    const prevBranch = state.activeBranch;
    const prevTab = state.activeTab;
    const prevZoom = state.zoomLevel;
    const prevLens = state.lens;
    const prevSelected = state.selected;
    const prevSelectedIds = Array.isArray(state.selectedIds) ? state.selectedIds.slice() : [];
    const prevSelectedEdge = state.selectedEdge;
    const prevScope = Object.assign({}, state.scope);
    const prevViewportMemory = Object.assign({}, state.viewportMemory);
    const prevMode = state.mode;

    applyPayloadBindings(newPayload);
    const genVal = Number(newPayload.payload_generation);
    if (Number.isFinite(genVal) && genVal >= 1) {
      state.payloadGeneration = genVal;
      workspaceState.payloadGeneration = genVal;
    }

    const matchingBranch = branches.find((b) => b.name === prevBranch) || defaultBranchObj;
    state.activeBranch = matchingBranch ? matchingBranch.name : defaultBranchName;
    const branchIndices = matchingBranch ? matchingBranch.commit_indices : [];
    if (prevSha) {
      const foundGlobalIdx = commits.findIndex((c) => c && String(c.sha) === prevSha);
      const foundPos = foundGlobalIdx >= 0 ? branchIndices.indexOf(foundGlobalIdx) : -1;
      if (foundPos >= 0) {
        state.commitIndex = foundGlobalIdx;
        state.branchPos = foundPos;
      } else if (foundGlobalIdx >= 0) {
        state.commitIndex = foundGlobalIdx;
      }
    }
    state.activeTab = prevTab;
    state.zoomLevel = prevZoom;
    state.lens = prevLens;
    state.selected = prevSelected;
    state.selectedIds = prevSelectedIds;
    state.selectedEdge = prevSelectedEdge;
    state.scope = prevScope;
    state.viewportMemory = prevViewportMemory;
    state.mode = prevMode;
    state.diffCache = null;

    updateProvisionalMetricsBadge(newPayload.provisional_metrics);
    renderTimelineStateLegend();
    renderBackfillStatusStrip(null, newPayload);
    renderAll();
    return true;
  }

  async function prioritizeWorkspaceCommit(slug, sha) {
    const targetSha = String(sha || "").trim();
    if (!slug || !targetSha) return false;
    try {
      const resp = await fetch(`/api/projects/${encodeURIComponent(slug)}/prioritize`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ sha: targetSha }),
      });
      if (!resp.ok) return false;
      announce(`Prioritized commit ${targetSha.slice(0, 7)} in backfill queue`);
      return true;
    } catch (_err) {
      return false;
    }
  }

  function applyProgressToUI(progress) {
    if (!progress || typeof progress !== "object") return;
    const stages = Array.isArray(progress.stages) ? progress.stages : [];
    const activeStage = stages.find((s) => s && (s.status === "running" || s.state === "running")) || null;
    const stage = String(progress.stage || (activeStage ? (activeStage.id || activeStage.name) : "discover"));
    const label = String(progress.label || (activeStage ? activeStage.label : stage));
    const rawCurrent = Number(progress.current || (activeStage ? activeStage.current : 0) || 0);
    const totalRaw = progress.total !== undefined ? progress.total : (activeStage ? activeStage.total : null);
    const hasTotal = totalRaw !== null && totalRaw !== undefined && Number.isFinite(Number(totalRaw)) && Number(totalRaw) > 0;
    const total = hasTotal ? Number(totalRaw) : null;
    const rawPctVal = hasTotal
      ? clamp(
        typeof progress.percent === "number"
          ? progress.percent
          : (activeStage && typeof activeStage.pct === "number" ? activeStage.pct : (rawCurrent / total) * 100),
        0,
        100
      )
      : null;

    // Never let displayed overall counter or percentage step backward within the same build.
    const current = Math.max(workspaceState.maxProgressCurrent || 0, rawCurrent);
    workspaceState.maxProgressCurrent = current;
    const pctVal = hasTotal
      ? clamp(Math.max(workspaceState.maxProgressPct || 0, rawPctVal !== null ? rawPctVal : 0), 0, 100)
      : null;
    if (pctVal !== null) workspaceState.maxProgressPct = pctVal;

    const counterText = hasTotal ? `${current} / ${total}` : label;
    const elapsedText = typeof progress.elapsed_s === "number"
      ? `${progress.elapsed_s.toFixed(1)}s`
      : null;
    const etaText = typeof progress.eta_label === "string" && progress.eta_label.trim()
      ? progress.eta_label.trim()
      : "ETA unknown";
    const currentItem = typeof progress.current_item === "string" ? progress.current_item.trim() : "";

    if (stages.length > 0) {
      renderMultiphaseStages(document.getElementById("atlas-loading-stages"), stages);
      renderMultiphaseStages(document.getElementById("staged-banner-stages"), stages);
    } else {
      renderLoadingStages(stage);
    }

    const overlayBar = document.getElementById("atlas-stage-progress");
    if (overlayBar) {
      if (pctVal !== null) overlayBar.value = pctVal;
      else overlayBar.removeAttribute("value");
    }
    const overlayCounter = document.getElementById("atlas-loading-counter");
    if (overlayCounter) overlayCounter.textContent = counterText;
    const overlayTitle = document.getElementById("atlas-loading-title");
    if (overlayTitle && label) overlayTitle.textContent = label;
    const overlayEta = document.getElementById("atlas-loading-eta");
    if (overlayEta) overlayEta.textContent = etaText;
    const overlayItem = document.getElementById("atlas-loading-current-item");
    if (overlayItem) {
      overlayItem.textContent = currentItem;
      overlayItem.hidden = !currentItem;
    }
    if (elapsedText) {
      const overlayElapsed = document.getElementById("atlas-loading-elapsed");
      if (overlayElapsed) overlayElapsed.textContent = elapsedText;
    }

    const bannerBar = document.getElementById("staged-banner-progress");
    if (bannerBar) {
      if (pctVal !== null) bannerBar.value = pctVal;
      else bannerBar.removeAttribute("value");
    }
    const bannerLabel = document.getElementById("staged-banner-label");
    if (bannerLabel && label) bannerLabel.textContent = label;
    const bannerCounter = document.getElementById("staged-banner-counter");
    if (bannerCounter) bannerCounter.textContent = counterText;
    const bannerEta = document.getElementById("staged-banner-eta");
    if (bannerEta) bannerEta.textContent = etaText;
    const bannerItem = document.getElementById("staged-banner-current-item");
    if (bannerItem) {
      bannerItem.textContent = currentItem;
      bannerItem.hidden = !currentItem;
    }
    if (elapsedText) {
      const bannerElapsed = document.getElementById("staged-banner-elapsed");
      if (bannerElapsed) bannerElapsed.textContent = elapsedText;
    }

    renderProgressDisclosure(
      "atlas-loading-errors-details",
      "atlas-loading-errors-summary",
      "atlas-loading-errors-list",
      "Errors",
      progress.errors
    );
    renderProgressDisclosure(
      "atlas-loading-skipped-details",
      "atlas-loading-skipped-summary",
      "atlas-loading-skipped-list",
      "Skipped",
      progress.skipped
    );
    renderProgressDisclosure(
      "staged-banner-errors-details",
      "staged-banner-errors-summary",
      "staged-banner-errors-list",
      "Errors",
      progress.errors
    );
    renderProgressDisclosure(
      "staged-banner-skipped-details",
      "staged-banner-skipped-summary",
      "staged-banner-skipped-list",
      "Skipped",
      progress.skipped
    );

    if (typeof progress.previous_project === "string" && progress.previous_project.trim()) {
      updateLoadingPrevProject(progress.previous_project, workspaceState.activeBuildSlug || progress.slug || "");
    }
    if (typeof progress.provisional_metrics === "boolean") {
      updateProvisionalMetricsBadge(progress.provisional_metrics);
    }
  }

  function stopProgressPolling() {
    if (workspaceState.progressPollTimer !== null) {
      window.clearInterval(workspaceState.progressPollTimer);
      workspaceState.progressPollTimer = null;
    }
  }

  function startProgressPolling(slug) {
    stopProgressPolling();
    const targetSlug = String(slug || "").trim();
    const url = targetSlug ? `/api/projects/${encodeURIComponent(targetSlug)}/status` : "/api/progress";
    const tick = async () => {
      try {
        const resp = await fetch(url, { headers: { Accept: "application/json" } });
        if (!resp.ok) return;
        const data = await resp.json();
        if (!data || typeof data !== "object") return;
        // Reject stale responses belonging to a different project slug.
        const respSlug = typeof data.slug === "string" ? data.slug.trim() : targetSlug;
        if (targetSlug && workspaceState.activeSlug && respSlug && respSlug !== workspaceState.activeSlug) {
          return;
        }
        renderBackfillStatusStrip(data, payload);

        const prog = data.progress ? data.progress : data;
        if (
          prog && typeof prog === "object"
          && (
            prog.stage
            || typeof prog.percent === "number"
            || Array.isArray(prog.stages)
            || typeof prog.provisional_metrics === "boolean"
          )
        ) {
          applyProgressToUI(prog);
        }

        // Silently fetch updated payload whenever server advances payload_generation.
        if (
          targetSlug
          && workspaceState.activeRepoPath
          && !workspaceState.generationFetchInFlight
          && shouldAcceptPayloadGeneration(workspaceState.activeSlug, state.payloadGeneration, respSlug, data.payload_generation)
        ) {
          workspaceState.generationFetchInFlight = true;
          try {
            const loadResp = await fetch("/api/projects/load", {
              method: "POST",
              headers: { "Content-Type": "application/json", Accept: "application/json" },
              body: JSON.stringify({
                repo_path: workspaceState.activeRepoPath,
                force_rebuild: false,
                background_refresh: false,
              }),
            });
            if (loadResp.ok) {
              const body = await loadResp.json().catch(() => null);
              const nextPayload = body && body.payload && typeof body.payload === "object" ? body.payload : body;
              const bodySlug = (body && body.metadata && body.metadata.slug) ? String(body.metadata.slug) : respSlug;
              if (
                nextPayload
                && shouldAcceptPayloadGeneration(workspaceState.activeSlug, state.payloadGeneration, bodySlug, nextPayload.payload_generation)
              ) {
                refreshPayloadPreservingView(nextPayload);
                renderBackfillStatusStrip(data, nextPayload);
              }
            }
          } finally {
            workspaceState.generationFetchInFlight = false;
          }
        }

        if (
          data.refreshing === false
          && data.provisional_metrics === false
          && (!data.ingestion_summary || (Number(data.ingestion_summary.queued_commits || 0) === 0 && Number(data.ingestion_summary.partial_commits || 0) === 0))
        ) {
          stopProgressPolling();
          renderBackfillStatusStrip(data, payload);
        }
      } catch (_err) {
        // Ignore transient polling errors while build runs.
      }
    };
    void tick();
    workspaceState.progressPollTimer = window.setInterval(() => { void tick(); }, 1000);
  }

  function showStagedBanner(label) {
    const banner = document.getElementById("staged-progress-banner");
    if (!banner) return;
    const labelEl = document.getElementById("staged-banner-label");
    const counterEl = document.getElementById("staged-banner-counter");
    const barEl = document.getElementById("staged-banner-progress");
    const elapsedEl = document.getElementById("staged-banner-elapsed");
    if (labelEl && label) labelEl.textContent = String(label);
    if (counterEl) counterEl.textContent = "Preparing...";
    if (barEl) barEl.value = 0;
    if (elapsedEl) elapsedEl.textContent = "0.0s";
    banner.hidden = false;

    if (loadingTimerId !== null) {
      clearInterval(loadingTimerId);
      loadingTimerId = null;
    }
    loadingStartedAt = Date.now();
    loadingTimerId = setInterval(() => {
      const target = document.getElementById("staged-banner-elapsed");
      if (target) {
        target.textContent = `${((Date.now() - loadingStartedAt) / 1000).toFixed(1)}s`;
      }
    }, 100);
  }

  function hideStagedBanner() {
    const banner = document.getElementById("staged-progress-banner");
    if (banner) banner.hidden = true;
  }

  async function cancelActiveAnalysis() {
    const slug = workspaceState.activeBuildSlug || workspaceState.activeSlug;
    stopProgressPolling();
    if (slug) {
      try {
        await fetch(`/api/projects/${encodeURIComponent(slug)}/cancel`, {
          method: "POST",
          headers: { Accept: "application/json" },
        });
      } catch (_err) {
        // Best-effort server-side cooperative cancel.
      }
    }
    if (workspaceState.activeAbortController) {
      try { workspaceState.activeAbortController.abort(); } catch (_err) { /* ignore */ }
      workspaceState.activeAbortController = null;
    }
    hideLoadingOverlay();
    hideStagedBanner();
    setProjectControlsBusy(false);
    setProjectStatus("Analysis cancelled", "ok");
    announce("Analysis cancelled");
  }

  function showLoadingOverlay(title, subtitle, showCancel, prevProject, nextProject) {
    const overlay = document.getElementById("atlas-loading-overlay");
    if (!overlay) return;
    resetMonotonicProgress(nextProject || title || "build");
    const titleEl = document.getElementById("atlas-loading-title");
    const subtitleEl = document.getElementById("atlas-loading-subtitle");
    const elapsedEl = document.getElementById("atlas-loading-elapsed");
    const counterEl = document.getElementById("atlas-loading-counter");
    const barEl = document.getElementById("atlas-stage-progress");
    const cancelBtn = document.getElementById("btn-cancel-loading");
    if (titleEl && title) titleEl.textContent = String(title);
    if (subtitleEl && subtitle) subtitleEl.textContent = String(subtitle);
    updateLoadingPrevProject(prevProject, nextProject);
    if (elapsedEl) elapsedEl.textContent = "0.0s";
    if (counterEl) counterEl.textContent = "Preparing...";
    if (barEl) barEl.value = 0;
    if (cancelBtn) cancelBtn.hidden = !showCancel;
    const prevName = String(prevProject || "").trim();
    const nextName = String(nextProject || "").trim();
    overlay.classList.toggle("is-switching-project", Boolean(prevName && nextName && prevName !== nextName));
    renderLoadingStages("discover");
    overlay.hidden = false;

    if (loadingTimerId !== null) {
      clearInterval(loadingTimerId);
      loadingTimerId = null;
    }
    loadingStartedAt = Date.now();
    loadingTimerId = setInterval(() => {
      const target = document.getElementById("atlas-loading-elapsed");
      if (target) {
        target.textContent = `${((Date.now() - loadingStartedAt) / 1000).toFixed(1)}s`;
      }
    }, 100);
  }

  function hideLoadingOverlay() {
    if (loadingTimerId !== null) {
      clearInterval(loadingTimerId);
      loadingTimerId = null;
    }
    const overlay = document.getElementById("atlas-loading-overlay");
    if (overlay) {
      overlay.hidden = true;
      overlay.classList.remove("is-switching-project");
    }
    const cancelBtn = document.getElementById("btn-cancel-loading");
    if (cancelBtn) cancelBtn.hidden = true;
  }

  function setProjectStatus(text, kind) {
    const pill = document.getElementById("project-status-pill");
    if (!pill) return;
    pill.classList.remove("is-loading", "is-ok", "is-error");
    if (!text) {
      pill.textContent = "";
      pill.title = "";
      pill.hidden = true;
      return;
    }
    pill.textContent = text;
    pill.title = text;
    if (kind === "loading") pill.classList.add("is-loading");
    else if (kind === "ok") pill.classList.add("is-ok");
    else if (kind === "error") pill.classList.add("is-error");
    pill.hidden = false;
    syncWave26Chrome();
  }

  function setProjectControlsBusy(busy) {
    workspaceState.loading = busy;
    const ids = ["project-select", "btn-add-repo", "btn-rebuild-project", "btn-export-offline-html"];
    for (const id of ids) {
      const node = document.getElementById(id);
      if (node) node.disabled = busy;
    }
  }

  function formatProjectOptionLabel(project) {
    const name = String(project.repo_name || project.slug || project.repo_path || "repo");
    const statusTag = project.status === "cached" ? "[cached]" : "[new]";
    return `${name} ${statusTag}`;
  }

  // ── Wave 26: Chrome Separation, Viewer Header, Lens Guide & Project Home ───
  const LENS_GUIDE_ROWS = [
    ["Architecture", "How are components structured and layered?", "Declared ZonePolicy / architecture rules", "Base structural lens (undeclared remain Undeclared; names never infer layers)", "Visible modules/contexts", "Static imports only"],
    ["Diff (+/~/-)", "What changed between Base A and Target B?", "Git commit tree & AST diff", "+ Added / ~ Modified / - Removed (or parent[0] in Snapshot)", "Symbols in A ∪ B", "Root commit has no comparison base"],
    ["Hotspots", "Which modules combine churn and complexity?", "Git commit log + McCabe CC", "Hotspot Score = Churn × Max CC (min-mass: LOC >= 10, Max CC >= 1)", "Reachable commits", "Zero-CC / low-mass / stubs never Critical"],
    ["Quality (Tests & Docs)", "Which modules have mapped tests and docstrings?", "AST docstrings + test import graph", "Complete: mapped tests > 0 AND docstring coverage >= 80%", "Populated/total modules", "Stubs/generated N/A; <2 populated = insufficient mass"],
    ["ADR / SPEC", "Which entities reference architecture decisions?", "Direct ref_evidences in code/docs/commits", "Highlight matching refs (Filter by Ref)", "Declared ADR/SPEC docs", "Textual references only"],
    ["Effects & Purity", "Where do I/O, network, subprocess, or DB effects occur?", "AST call/import markers", "5 states: Declared Pure / No Known Effect Collected / Has Known Effects / Unknown Dynamic / Conflict", "Analyzed modules & functions", "Dynamic dispatch unobserved"],
    ["Configuration", "Which env vars and config keys are read?", "AST os.getenv/environ/settings", "Settings classes including definition_stub (0 fields)", "Analyzed modules & classes", "Static literals only"],
    ["Persistence", "Which stores are read or written?", "AST file/DB/cache patterns", "Writers vs Readers + analysis_scope", "Analyzed modules/functions (Natural: Z1/Z3)", "Dynamic paths unresolved"],
    ["Errors", "Where are exceptions raised, caught, or converted?", "AST raise/try + docstrings", "Broad catch / conversion tags + analysis_scope", "Analyzed modules/functions (Natural: Z3)", "External callee raises unknown"],
    ["Concurrency", "Where are async, threads, processes, locks, or shared state?", "AST concurrency markers", "Observational markers + analysis_scope", "Analyzed modules/functions (Natural: Z1/Z3)", "Presence != race-freedom"],
    ["Ownership", "Who declared ownership vs who committed historically?", "CODEOWNERS/docstrings + git log", "Declared vs commit share", "Period commit count", "Authorship != ownership"],
    ["Runtime Overlay", "Which static edges appeared in a runtime trace?", "Optional JSON runtime artifact", "Observed / Unobserved / Unmatched", "Artifact edge counts", "Unobserved != dead code"],
  ];

  const TAB_LABELS_W26 = {
    "panel-graph": "Blueprint",
    "panel-treemap": "Treemap",
    "panel-dsm": "DSM Matrix",
    "panel-tree": "Forest Tree",
    "panel-analytics": "Analytics",
    "panel-investigate": "Investigate",
  };

  const LENS_LABELS_W26 = {
    architecture: "Architecture",
    diff: "Diff",
    hotspots: "Hotspots",
    quality: "Quality",
    adr: "ADR / SPEC",
    effects: "Effects",
    config: "Configuration",
    persistence: "Persistence",
    errors: "Errors",
    concurrency: "Concurrency",
    ownership: "Ownership",
    runtime: "Runtime Overlay",
  };

  const SIZE_METRIC_LABELS_W26 = {
    uniform: "Uniform",
    loc: "LOC",
    complexity_max: "Max CC",
    churn: "Churn",
    recent_churn: "Recent Churn",
    symbols: "Symbols",
    fan_in: "Fan-In",
    fan_out: "Fan-Out",
    doc_coverage: "Doc Coverage",
    mapped_tests: "Mapped Tests",
  };

  function isProjectDocAvailable(entry) {
    if (!entry || typeof entry !== "object") return false;
    return entry.status === "available" || entry.status === "present";
  }

  function renderLensGuideTable() {
    const tbody = document.getElementById("lens-guide-tbody");
    if (!tbody) return;
    clear(tbody);
    for (const row of LENS_GUIDE_ROWS) {
      const tr = el("tr", {});
      for (const cellText of row) {
        tr.appendChild(el("td", { text: cellText }));
      }
      tbody.appendChild(tr);
    }
  }

  function computePlainReadingStatus() {
    const pill = document.getElementById("project-status-pill");
    const pillText = pill && !pill.hidden ? String(pill.textContent || "").trim() : "";
    if (pill && pill.classList.contains("is-error")) {
      return { label: pillText || "Failed", cls: "is-failed" };
    }
    if (pill && pill.classList.contains("is-loading")) {
      return { label: pillText || "Updating history...", cls: "is-updating" };
    }
    if (state.timelineWaitMessage) {
      return { label: state.timelineWaitMessage, cls: "is-updating" };
    }
    const meta = (workspaceState && workspaceState.activeMeta) || null;
    if (meta && meta.partial) {
      return { label: "Partial", cls: "is-partial" };
    }
    const activeCommit = getActiveCommit();
    const cacheSha = String((payload && payload.head_sha) || "").slice(0, 7);
    const activeSha = String((activeCommit && (activeCommit.short_sha || activeCommit.sha)) || "").slice(0, 7);
    if (meta && meta.stale) {
      return { label: "Stale", cls: "is-stale" };
    }
    if (cacheSha && activeSha && meta && meta.cache_sha && String(meta.cache_sha).slice(0, 7) !== activeSha) {
      return { label: "Stale", cls: "is-stale" };
    }
    return { label: "Ready", cls: "is-ready" };
  }

  function renderCacheStatusPopover() {
    const grid = document.getElementById("cache-status-details");
    const mismatch = document.getElementById("cache-mismatch-note");
    if (!grid) return;
    clear(grid);
    const meta = (workspaceState && workspaceState.activeMeta) || {};
    const activeCommit = getActiveCommit();
    const builtAt = String(meta.built_at || meta.updated_at || (payload && payload.generated_at) || "Unknown");
    const cacheSha = String(meta.cache_sha || (payload && payload.head_sha) || "Unknown").slice(0, 12);
    const activeSha = String((activeCommit && (activeCommit.short_sha || activeCommit.sha)) || "Unknown").slice(0, 12);
    const ageStr = builtAt !== "Unknown" ? (formatHumanDate(builtAt, 0) || builtAt) : "Unknown";
    const approxSize = meta.size_bytes
      ? `${(Number(meta.size_bytes) / (1024 * 1024)).toFixed(2)} MB`
      : `${commits.length} snapshots`;
    const lastCheck = String(meta.last_check || (workspaceState.serverMode ? "Live Workspace Server" : "Static offline bundle"));

    const rows = [
      ["Mode", workspaceState.serverMode ? "Workspace Server (live)" : "Offline Static Bundle"],
      ["built_at", builtAt],
      ["cache_sha", cacheSha],
      ["active_sha", activeSha],
      ["Age", ageStr],
      ["Size", approxSize],
      ["Last check", lastCheck],
    ];
    for (const [k, v] of rows) {
      grid.appendChild(el("dt", { text: k }));
      grid.appendChild(el("dd", { text: v }));
    }

    if (mismatch) {
      const cShort = cacheSha.slice(0, 7);
      const aShort = activeSha.slice(0, 7);
      if (cacheSha !== "Unknown" && activeSha !== "Unknown" && cShort !== aShort) {
        mismatch.textContent = `Notice: cache_sha (${cShort}) differs from active_sha (${aShort}) because you are inspecting an earlier commit or branch snapshot inside the cached index.`;
        mismatch.hidden = false;
      } else {
        mismatch.textContent = "";
        mismatch.hidden = true;
      }
    }
  }

  function openStaticModeDialog(reason) {
    const dialog = document.getElementById("static-mode-dialog");
    if (!dialog) return;
    const statusCopy = document.getElementById("static-mode-status-copy");
    const metaGrid = document.getElementById("static-mode-meta");
    const cmdEl = document.getElementById("static-mode-cmd");
    const repoLabel = String((payload && payload.repo_name) || "repo");
    const activeCommit = getActiveCommit();
    const shortSha = activeCommit ? (activeCommit.short_sha || String(activeCommit.sha || "").slice(0, 7)) : "—";

    if (statusCopy) {
      if (workspaceState.serverMode) {
        statusCopy.textContent = "Connected to the live ATL Workspace Server. Project switching, repository loading, and index rebuilds are enabled.";
      } else {
        statusCopy.textContent = reason
          ? `${reason} Offline static HTML bundles cannot switch repositories or rebuild the Git/AST index. Launch the Workspace Server for live actions.`
          : "You are viewing an offline static HTML bundle. Live actions such as switching repositories, adding a repository path or Git URL, and rebuilding the Git/AST index require the local Workspace Server.";
      }
    }
    if (cmdEl) {
      cmdEl.textContent = `atl serve /path/to/${repoLabel}`;
    }
    if (metaGrid) {
      clear(metaGrid);
      const rows = [
        ["Viewer", "ATL Code Atlas"],
        ["Mode", workspaceState.serverMode ? "Workspace Server" : "Static HTML Bundle"],
        ["Project", repoLabel],
        ["Active Commit", shortSha],
      ];
      for (const [k, v] of rows) {
        metaGrid.appendChild(el("dt", { text: k }));
        metaGrid.appendChild(el("dd", { text: v }));
      }
    }
    if (!dialog.open && typeof dialog.showModal === "function") {
      dialog.showModal();
    }
  }

  function syncWave26Chrome() {
    const repoLabel = String((payload && payload.repo_name) || "atl");
    const commit = getActiveCommit();
    const indices = getActiveBranchIndices();
    const shortSha = commit ? (commit.short_sha || String(commit.sha || "").slice(0, 7) || "—") : "—";
    const posStr = indices.length ? `${state.branchPos + 1} of ${indices.length}` : "0 of 0";
    const shortPos = indices.length ? `${state.branchPos + 1}/${indices.length}` : "0/0";

    const commitPill = document.getElementById("header-commit-pill");
    if (commitPill) {
      commitPill.textContent = `Commit: ${shortSha} · ${posStr}`;
      commitPill.removeAttribute("title");
      commitPill.dataset.hoverDetail = commit ? `${commit.sha || shortSha} — ${commit.subject || ""}` : "No commit loaded";
    }

    const branchObj = getActiveBranch();
    const branchIdx = branchObj ? branches.indexOf(branchObj) : -1;
    const branchNum = branchIdx >= 0 ? `#b${branchIdx + 1}` : "#b1";
    const branchName = branchObj ? String(branchObj.name || "HEAD") : "HEAD";

    const tabLabel = TAB_LABELS_W26[state.activeTab] || "Blueprint";
    const zLabel = state.activeTab === "panel-graph" ? ` Z${state.zoomLevel}` : "";
    const lensLabel = LENS_LABELS_W26[state.lens] || state.lens;
    const sizeLabel = SIZE_METRIC_LABELS_W26[state.graphSizeMetric] || state.graphSizeMetric;

    const qReadout = document.getElementById("config-question-readout");
    if (qReadout) qReadout.textContent = `${tabLabel} · ${lensLabel}`;

    const sReadout = document.getElementById("config-scale-readout");
    if (sReadout) sReadout.textContent = `Z${state.zoomLevel} · ${sizeLabel}`;

    const collapsed = document.getElementById("config-collapsed-summary");
    if (collapsed) {
      collapsed.textContent = `${repoLabel} · ${shortSha} (${shortPos}) · ${branchNum} ${branchName} · ${tabLabel}${zLabel} · ${lensLabel}`;
    }

    const contentTitle = document.getElementById("content-view-title");
    if (contentTitle) {
      contentTitle.textContent = `${repoLabel} · commit ${shortSha} · ${tabLabel}${zLabel} · ${lensLabel} Lens`;
    }

    const modeChip = document.getElementById("viewer-mode-chip");
    if (modeChip) {
      modeChip.textContent = workspaceState.serverMode ? "Server" : "Static";
      modeChip.classList.toggle("is-server", Boolean(workspaceState.serverMode));
    }

    const statusBtn = document.getElementById("reading-status-btn");
    if (statusBtn) {
      const info = computePlainReadingStatus();
      statusBtn.textContent = info.label;
      statusBtn.classList.remove("is-ready", "is-updating", "is-partial", "is-stale", "is-failed");
      statusBtn.classList.add(info.cls);
    }
  }

  function closeAllTopbarPopovers(exceptId) {
    const ids = [
      "project-actions-popover",
      "tools-popover",
      "exports-popover",
      "atlas-popover",
      "cache-status-popover",
      "lens-guide-popover",
      "saved-views-popover",
    ];
    for (const id of ids) {
      if (id === exceptId) continue;
      const pop = document.getElementById(id);
      if (!pop) continue;
      if (typeof pop.hidePopover === "function" && "popover" in HTMLElement.prototype) {
        try { if (pop.matches(":popover-open")) pop.hidePopover(); } catch (_err) { /* ignore */ }
      }
      pop.classList.remove("is-open");
      const trigger = document.querySelector(`[aria-controls="${id}"]`);
      if (trigger) trigger.setAttribute("aria-expanded", "false");
    }
  }

  function bindPopoverMenu(btnId, popId, onOpen) {
    const btn = document.getElementById(btnId);
    const pop = document.getElementById(popId);
    if (!btn || !pop) return;
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const supportsPopover = "popover" in HTMLElement.prototype && typeof pop.showPopover === "function";
      const isOpen = supportsPopover ? pop.matches(":popover-open") : pop.classList.contains("is-open");
      if (isOpen) {
        if (supportsPopover) {
          try { pop.hidePopover(); } catch (_err) { /* ignore */ }
        }
        pop.classList.remove("is-open");
        btn.setAttribute("aria-expanded", "false");
        return;
      }
      closeAllTopbarPopovers(popId);
      if (typeof onOpen === "function") onOpen();
      positionExportsPopover(btn, pop);
      if (supportsPopover) pop.showPopover();
      else pop.classList.add("is-open");
      positionExportsPopover(btn, pop);
      btn.setAttribute("aria-expanded", "true");
    });
    pop.addEventListener("toggle", () => {
      const open = pop.matches(":popover-open");
      btn.setAttribute("aria-expanded", String(open));
    });
    pop.addEventListener("click", (ev) => {
      const item = ev.target.closest('[role="menuitem"]');
      if (item && item.id !== "btn-saved-views") {
        if (typeof pop.hidePopover === "function" && "popover" in HTMLElement.prototype) {
          try { if (pop.matches(":popover-open")) pop.hidePopover(); } catch (_err) { /* ignore */ }
        }
        pop.classList.remove("is-open");
        btn.setAttribute("aria-expanded", "false");
      }
    });
  }

  function initWave26Chrome() {
    renderLensGuideTable();

    bindPopoverMenu("btn-project-actions-menu", "project-actions-popover");
    bindPopoverMenu("btn-tools-menu", "tools-popover");
    bindPopoverMenu("btn-atlas-menu", "atlas-popover");
    bindPopoverMenu("reading-status-btn", "cache-status-popover", renderCacheStatusPopover);
    bindPopoverMenu("lens-label-trigger", "lens-guide-popover", () => {
      renderLensGuideActiveSummary();
      renderLensGuideOptions();
      renderLensGuideTable();
    });

    const viewerBtn = document.getElementById("btn-viewer-identity");
    if (viewerBtn) {
      viewerBtn.addEventListener("click", () => {
        if (workspaceState.serverMode) {
          const picker = document.getElementById("project-picker-dialog");
          if (picker && !picker.open) {
            renderProjectRepertoireModal();
            picker.showModal();
          }
        } else {
          openStaticModeDialog("Switch Project requires the live Workspace Server.");
        }
      });
    }

    const openProjectsBtn = document.getElementById("btn-open-projects");
    if (openProjectsBtn) {
      openProjectsBtn.addEventListener("click", () => {
        if (!workspaceState.serverMode) {
          openStaticModeDialog("Project Repertoire switching requires the live Workspace Server.");
        }
      });
    }

    const addRepoBtn = document.getElementById("btn-add-repo");
    if (addRepoBtn) {
      addRepoBtn.addEventListener("click", () => {
        if (!workspaceState.serverMode) {
          openStaticModeDialog("Adding a repository path or Git URL requires the live Workspace Server.");
        }
      });
    }

    const rebuildBtn = document.getElementById("btn-rebuild-project");
    if (rebuildBtn) {
      rebuildBtn.addEventListener("click", () => {
        if (!workspaceState.serverMode) {
          openStaticModeDialog("Rebuilding the Git/AST index requires the live Workspace Server.");
        }
      });
    }

    const cacheRebuildBtn = document.getElementById("btn-cache-rebuild");
    if (cacheRebuildBtn) {
      cacheRebuildBtn.addEventListener("click", () => {
        closeAllTopbarPopovers("");
        if (workspaceState.serverMode && rebuildBtn) {
          rebuildBtn.click();
        } else {
          openStaticModeDialog("Rebuilding the cached snapshot requires the live Workspace Server.");
        }
      });
    }

    const viewerModeInfoBtn = document.getElementById("btn-viewer-mode-info");
    if (viewerModeInfoBtn) {
      viewerModeInfoBtn.addEventListener("click", () => openStaticModeDialog(""));
    }

    const copyServeBtn = document.getElementById("btn-copy-serve-cmd");
    if (copyServeBtn) {
      copyServeBtn.addEventListener("click", () => {
        const cmdEl = document.getElementById("static-mode-cmd");
        if (cmdEl) void copyTextToClipboard(cmdEl.textContent || "atl serve .");
        copyServeBtn.textContent = "Copied";
        setTimeout(() => { copyServeBtn.textContent = "Copy"; }, 1200);
      });
    }

    const resetViewBtn = document.getElementById("btn-reset-view");
    if (resetViewBtn) {
      resetViewBtn.addEventListener("click", () => {
        state.selected = null;
        state.selectedIds = [];
        state.selectedEdge = null;
        state.activeDocId = null;
        state.activeProjectDocKey = null;
        state.showCyclesInInspector = false;
        state.showRulesInInspector = false;
        state.blastRadius = false;
        state.scope = { context: null, module: null, cls: null };
        state.lens = "architecture";
        const lensSel = document.getElementById("lens-select");
        if (lensSel) lensSel.value = "architecture";
        const graphTab = document.getElementById("tab-graph");
        if (graphTab) switchTab(graphTab);
        setSemanticZoom(0);
        renderAll();
      });
    }

    const applyConfigStripCollapsed = (collapsed) => {
      state.configStripCollapsed = Boolean(collapsed);
      if (configStrip) configStrip.hidden = state.configStripCollapsed;
      if (toggleConfigBtn) {
        toggleConfigBtn.setAttribute("aria-expanded", String(!state.configStripCollapsed));
        toggleConfigBtn.textContent = state.configStripCollapsed ? "Expand config" : "Collapse config";
      }
      if (collapsedSummary) collapsedSummary.hidden = !state.configStripCollapsed;
      if (state.activeTab === "panel-graph" && cyInstance && !cyInstance.destroyed()) {
        setTimeout(() => { if (cyInstance && !cyInstance.destroyed()) cyInstance.resize(); }, 60);
      }
    };

    const toggleConfigBtn = document.getElementById("btn-toggle-config-strip");
    const configStrip = document.getElementById("config-strip");
    const collapsedSummary = document.getElementById("config-collapsed-summary");
    if (toggleConfigBtn && configStrip) {
      // Auto-collapse config strip on shorter laptop viewports so canvas keeps >= 75% vertical height.
      if (typeof window !== "undefined" && window.innerHeight <= 900) {
        applyConfigStripCollapsed(true);
      }
      toggleConfigBtn.addEventListener("click", () => {
        applyConfigStripCollapsed(!state.configStripCollapsed);
      });
    }

    // Wire 3-block subbar Filters popover (#btn-graph-filters -> #graph-filters-popover).
    const graphFiltersBtn = document.getElementById("btn-graph-filters");
    const graphFiltersPop = document.getElementById("graph-filters-popover");
    if (graphFiltersBtn && graphFiltersPop) {
      const setFiltersOpen = (open) => {
        graphFiltersPop.hidden = !open;
        graphFiltersBtn.setAttribute("aria-expanded", String(open));
        if (open) updateGraphFilterCounts(getActiveCommit());
      };
      graphFiltersBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        setFiltersOpen(graphFiltersPop.hidden);
      });
      document.addEventListener("click", (ev) => {
        if (!graphFiltersPop.hidden && !graphFiltersPop.contains(ev.target) && ev.target !== graphFiltersBtn) {
          setFiltersOpen(false);
        }
      });
      document.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape" && !graphFiltersPop.hidden) setFiltersOpen(false);
      });
    }

    // Wire Viewport Expand Graph toggle (#btn-expand-graph) with Escape exit.
    const expandGraphBtn = document.getElementById("btn-expand-graph");
    const panelGraph = document.getElementById("panel-graph");
    if (expandGraphBtn && panelGraph) {
      const setGraphExpanded = (expanded) => {
        state.graphExpanded = Boolean(expanded);
        panelGraph.classList.toggle("graph-viewport-expanded", state.graphExpanded);
        expandGraphBtn.setAttribute("aria-pressed", String(state.graphExpanded));
        expandGraphBtn.textContent = state.graphExpanded ? "Decrease" : "Expand graph";
        if (cyInstance && !cyInstance.destroyed()) {
          setTimeout(() => { if (cyInstance && !cyInstance.destroyed()) { cyInstance.resize(); cyInstance.fit(undefined, 32); } }, 60);
        }
      };
      expandGraphBtn.addEventListener("click", () => {
        setGraphExpanded(!state.graphExpanded);
      });
      document.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape" && state.graphExpanded) {
          setGraphExpanded(false);
        }
      });
    }

    // Wire explicit DOI density banner toggle (#btn-doi-show-all).
    const doiShowAllBtn = document.getElementById("btn-doi-show-all");
    if (doiShowAllBtn) {
      doiShowAllBtn.addEventListener("click", () => {
        state.doiShowAll = !state.doiShowAll;
        if (state.activeTab === "panel-graph") renderBlueprintGraph();
      });
    }

    // Wire Global Sectioned Legend dialog (#btn-global-legend -> #global-legend-dialog).
    const globalLegendBtn = document.getElementById("btn-global-legend");
    const globalLegendDialog = document.getElementById("global-legend-dialog");
    if (globalLegendBtn && globalLegendDialog) {
      globalLegendBtn.addEventListener("click", () => {
        renderGlobalLegendDialog(getActiveCommit());
        if (typeof globalLegendDialog.showModal === "function") {
          globalLegendDialog.showModal();
        } else {
          globalLegendDialog.setAttribute("open", "open");
        }
      });
    }

    syncWave26Chrome();
    initWave31HoverEngine();
  }

  // ── Wave 31: Hover Reading Engine & WCAG 2.2 SC 1.4.13 ────────────────────
  const HOVER_TIMINGS = Object.freeze({
    relationMs: 0,
    cardMs: 150,
    menuMs: 300,
    lensPreviewMs: 400,
    exitGraceMs: 200,
  });

  const LENS_KEYS_ORDER = [
    "architecture",
    "diff",
    "hotspots",
    "quality",
    "adr",
    "effects",
    "config",
    "persistence",
    "errors",
    "concurrency",
    "ownership",
    "runtime",
  ];

  function createHoverIntentController(options) {
    const opts = options || {};
    const delayMs = Number.isFinite(opts.delayMs) ? Math.max(0, opts.delayMs) : HOVER_TIMINGS.cardMs;
    const exitGraceMs = Number.isFinite(opts.exitGraceMs) ? Math.max(0, opts.exitGraceMs) : HOVER_TIMINGS.exitGraceMs;
    const setTimer = typeof opts.setTimer === "function"
      ? opts.setTimer
      : (fn, ms) => window.setTimeout(fn, ms);
    const clearTimer = typeof opts.clearTimer === "function"
      ? opts.clearTimer
      : (id) => window.clearTimeout(id);
    const onOpen = typeof opts.onOpen === "function" ? opts.onOpen : () => {};
    const onClose = typeof opts.onClose === "function" ? opts.onClose : () => {};

    let stateName = "IDLE";
    let openTimer = null;
    let exitTimer = null;
    let currentPayload = null;

    function clearOpenTimer() {
      if (openTimer !== null) {
        clearTimer(openTimer);
        openTimer = null;
      }
    }

    function clearExitTimer() {
      if (exitTimer !== null) {
        clearTimer(exitTimer);
        exitTimer = null;
      }
    }

    function enter(payload, overrideDelayMs) {
      currentPayload = payload;
      clearExitTimer();
      if (stateName === "OPEN" || stateName === "EXIT_GRACE" || stateName === "PINNED") {
        if (stateName === "EXIT_GRACE") stateName = "OPEN";
        onOpen(payload);
        return stateName;
      }
      clearOpenTimer();
      const effectiveDelay = Number.isFinite(overrideDelayMs) ? Math.max(0, overrideDelayMs) : delayMs;
      if (effectiveDelay === 0) {
        stateName = "OPEN";
        onOpen(payload);
        return stateName;
      }
      stateName = "DWELLING";
      openTimer = setTimer(() => {
        openTimer = null;
        if (stateName !== "DWELLING") return;
        stateName = "OPEN";
        onOpen(currentPayload);
      }, effectiveDelay);
      return stateName;
    }

    function leave() {
      if (stateName === "PINNED") return stateName;
      if (stateName === "DWELLING") {
        clearOpenTimer();
        stateName = "IDLE";
        currentPayload = null;
        return stateName;
      }
      if (stateName === "OPEN") {
        clearExitTimer();
        stateName = "EXIT_GRACE";
        exitTimer = setTimer(() => {
          exitTimer = null;
          if (stateName !== "EXIT_GRACE") return;
          stateName = "IDLE";
          currentPayload = null;
          onClose();
        }, exitGraceMs);
      }
      return stateName;
    }

    function panelEnter() {
      if (stateName === "EXIT_GRACE") {
        clearExitTimer();
        stateName = "OPEN";
      }
      return stateName;
    }

    function panelLeave() {
      return leave();
    }

    function pin(payload) {
      clearOpenTimer();
      clearExitTimer();
      if (payload !== undefined) currentPayload = payload;
      stateName = "PINNED";
      onOpen(currentPayload);
      return stateName;
    }

    function unpin() {
      clearOpenTimer();
      clearExitTimer();
      const wasActive = stateName !== "IDLE";
      stateName = "IDLE";
      currentPayload = null;
      if (wasActive) onClose();
      return wasActive;
    }

    function dismiss() {
      clearOpenTimer();
      clearExitTimer();
      const wasActive = stateName !== "IDLE";
      stateName = "IDLE";
      currentPayload = null;
      if (wasActive) onClose();
      return wasActive;
    }

    function reset() {
      clearOpenTimer();
      clearExitTimer();
      stateName = "IDLE";
      currentPayload = null;
    }

    function getState() {
      return stateName;
    }

    return {
      enter,
      leave,
      panelEnter,
      panelLeave,
      pin,
      unpin,
      dismiss,
      reset,
      getState,
    };
  }

  let graphAdjacencyIndex = { directIn: new Map(), directOut: new Map(), nodeById: new Map(), edgeById: new Map() };
  let hoverCardController = null;
  let lensGuideController = null;
  let lensPreviewController = null;
  let configPreviewController = null;
  let topbarMenuControllers = [];
  let activeTopbarMenuId = null;
  let activePreviewLens = null;
  let savedLensNodeStyles = null;
  let keyboardGraphNodeIdx = -1;

  function buildGraphAdjacencyIndex(cy) {
    const directIn = new Map();
    const directOut = new Map();
    const nodeById = new Map();
    const edgeById = new Map();
    if (!cy || (typeof cy.destroyed === "function" && cy.destroyed())) {
      graphAdjacencyIndex = { directIn, directOut, nodeById, edgeById };
      return graphAdjacencyIndex;
    }
    cy.nodes("[!isGroup]").forEach((n) => {
      const id = n.id();
      nodeById.set(id, n);
      directIn.set(id, []);
      directOut.set(id, []);
    });
    cy.edges().forEach((edge) => {
      const eid = edge.id();
      const src = edge.source().id();
      const tgt = edge.target().id();
      edgeById.set(eid, edge);
      if (!directOut.has(src)) directOut.set(src, []);
      if (!directIn.has(tgt)) directIn.set(tgt, []);
      directOut.get(src).push({ neighborId: tgt, edge });
      directIn.get(tgt).push({ neighborId: src, edge });
    });
    graphAdjacencyIndex = { directIn, directOut, nodeById, edgeById };
    return graphAdjacencyIndex;
  }

  function clearCanvasHoverHighlight(cy) {
    if (!cy || (typeof cy.destroyed === "function" && cy.destroyed())) return;
    cy.batch(() => {
      cy.elements().removeClass(
        "hover-target hover-neighbor hover-edge-in hover-edge-out hover-edge-active hover-group-outline hover-dim"
      );
    });
  }

  function applyCanvasNodeHoverHighlight(cy, node) {
    if (!cy || !node || (typeof cy.destroyed === "function" && cy.destroyed())) return;
    const nodeId = node.id();
    if (!graphAdjacencyIndex.nodeById.has(nodeId)) {
      buildGraphAdjacencyIndex(cy);
    }
    const inList = graphAdjacencyIndex.directIn.get(nodeId) || [];
    const outList = graphAdjacencyIndex.directOut.get(nodeId) || [];
    cy.batch(() => {
      cy.elements().removeClass(
        "hover-target hover-neighbor hover-edge-in hover-edge-out hover-edge-active hover-group-outline hover-dim"
      );
      cy.nodes("[!isGroup]").addClass("hover-dim");
      cy.edges().addClass("hover-dim");
      // Preserve committed selection outline and visibility so hover clearly reads as temporary preview.
      cy.nodes(".is-selected").removeClass("hover-dim");
      node.removeClass("hover-dim").addClass("hover-target");
      for (const item of inList) {
        item.edge.removeClass("hover-dim").addClass("hover-edge-in");
        const neighbor = graphAdjacencyIndex.nodeById.get(item.neighborId);
        if (neighbor && neighbor.id() !== nodeId) {
          neighbor.removeClass("hover-dim").addClass("hover-neighbor");
        }
      }
      for (const item of outList) {
        item.edge.removeClass("hover-dim").addClass("hover-edge-out");
        const neighbor = graphAdjacencyIndex.nodeById.get(item.neighborId);
        if (neighbor && neighbor.id() !== nodeId) {
          neighbor.removeClass("hover-dim").addClass("hover-neighbor");
        }
      }
    });
  }

  function applyCanvasEdgeHoverHighlight(cy, edge) {
    if (!cy || !edge || (typeof cy.destroyed === "function" && cy.destroyed())) return;
    const src = edge.source();
    const tgt = edge.target();
    cy.batch(() => {
      cy.elements().removeClass(
        "hover-target hover-neighbor hover-edge-in hover-edge-out hover-edge-active hover-group-outline hover-dim"
      );
      cy.nodes("[!isGroup]").addClass("hover-dim");
      cy.edges().addClass("hover-dim");
      edge.removeClass("hover-dim").addClass("hover-edge-active");
      if (src) src.removeClass("hover-dim").addClass("hover-neighbor");
      if (tgt) tgt.removeClass("hover-dim").addClass("hover-neighbor");
    });
  }

  function getCyElementViewportRect(elem, container) {
    if (!elem || !container || !container.getBoundingClientRect) return null;
    const cRect = container.getBoundingClientRect();
    if (typeof elem.renderedBoundingBox !== "function") return cRect;
    const bb = elem.renderedBoundingBox({ includeLabels: false });
    return {
      left: cRect.left + bb.x1,
      right: cRect.left + bb.x2,
      top: cRect.top + bb.y1,
      bottom: cRect.top + bb.y2,
      width: Math.max(1, bb.w),
      height: Math.max(1, bb.h),
    };
  }

  function humanizeHoverEntityName(raw) {
    const text = String(raw || "").trim();
    if (!text) return "Unnamed";
    return text.replace(/^(ctx|mod|cls|fn|meth|ext|pkg|grp):/i, "");
  }

  function formatHoverKindBadge(kind) {
    const k = String(kind || "").toLowerCase();
    if (k === "context") return "Context Z0";
    if (k === "module") return "Module Z1";
    if (k === "class") return "Class Z2";
    if (k === "function") return "Function Z3";
    if (k === "method") return "Method Z3";
    if (k === "external") return "External";
    if (k === "group" || k === "area") return "Area";
    if (k === "edge") return "Dependency";
    return kind ? String(kind) : "";
  }

  function formatHoverRelationCount(directCount, totalCount) {
    const d = Number.isFinite(directCount) ? directCount : 0;
    const t = Number.isFinite(totalCount) ? totalCount : d;
    if (t > d) return `${d} direct · ${t} total`;
    return `${d} direct`;
  }

  function summarizeHoverNodeInventory(entity, commit) {
    const d = (entity && entity.data) || {};
    const kind = String((entity && entity.kind) || "").toLowerCase();

    // Aggregate context scale counts from visible modules in the active commit.
    if (kind === "context") {
      const ctxKey = normCtx(entity.id || d.id || entity.name);
      const visibleMods = commit
        ? getVisibleModules(commit).filter((m) => normCtx(m.context) === ctxKey)
        : [];
      if (visibleMods.length > 0) {
        let classCount = 0;
        let fnCount = 0;
        for (const m of visibleMods) {
          const classes = Array.isArray(m.classes) ? m.classes : [];
          classCount += classes.length;
          fnCount += Array.isArray(m.functions) ? m.functions.length : 0;
          for (const cls of classes) {
            fnCount += Array.isArray(cls.methods) ? cls.methods.length : 0;
          }
        }
        const totalFiles = Number(d.files !== undefined ? d.files : visibleMods.length);
        const popFiles = Number(d.populated_files !== undefined ? d.populated_files : visibleMods.length);
        const parts = [`${popFiles}/${totalFiles} modules`];
        parts.push(`${classCount} classes`);
        parts.push(`${fnCount} functions`);
        return parts.join(" · ");
      }
      if (d.files !== undefined) {
        return `${d.populated_files || 0}/${d.files || 0} files`;
      }
      return "Unavailable (not in snapshot)";
    }

    if (kind === "module") {
      const classes = Array.isArray(d.classes) ? d.classes : [];
      const fns = Array.isArray(d.functions) ? d.functions : [];
      let methods = 0;
      for (const cls of classes) {
        methods += Array.isArray(cls.methods) ? cls.methods.length : 0;
      }
      return `${classes.length} classes · ${fns.length + methods} functions`;
    }

    if (kind === "class") {
      const methods = Array.isArray(d.methods) ? d.methods : [];
      return `${methods.length} methods`;
    }

    if (kind === "function" || kind === "method") {
      const calls = Array.isArray(d.calls) ? d.calls : [];
      const cc = d.complexity !== undefined && d.complexity !== null ? d.complexity : null;
      return cc !== null ? `${calls.length} calls · CC ${cc}` : `${calls.length} calls`;
    }

    if (d.symbols !== undefined) {
      return `${d.symbols} symbols`;
    }
    return "Unavailable (not collected)";
  }

  function formatHoverLocSummary(entity) {
    const d = (entity && entity.data) || {};
    if (typeof d.loc === "number" && Number.isFinite(d.loc)) {
      const scope = entity && entity.kind === "context"
        ? (state.includeGenerated ? "all files" : "visible code")
        : "lines";
      return `${d.loc} LOC (${scope})`;
    }
    if (typeof d.lineno === "number" && typeof d.end_lineno === "number" && d.end_lineno >= d.lineno) {
      return `${d.end_lineno - d.lineno + 1} LOC (L${d.lineno}–L${d.end_lineno})`;
    }
    return "Unavailable (not collected)";
  }

  function positionHoverCard(anchorRect, cardEl) {
    if (!cardEl) return;
    const pad = 12;
    const gap = 12;
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 720;
    const rect = anchorRect || { left: 40, right: 80, top: 80, bottom: 100 };
    const cardW = Math.min(360, cardEl.offsetWidth || 280);
    const cardH = Math.min(380, cardEl.offsetHeight || 160);

    // Choose non-overlapping placement around the hovered node (right -> left -> below -> above).
    const candidates = [
      { left: Math.round(rect.right + gap), top: Math.round(rect.top) },
      { left: Math.round(rect.left - cardW - gap), top: Math.round(rect.top) },
      { left: Math.round(rect.left), top: Math.round(rect.bottom + gap) },
      { left: Math.round(rect.left), top: Math.round(rect.top - cardH - gap) },
    ];

    const overlaps = (pos) =>
      pos.left < rect.right + 4 &&
      pos.left + cardW > rect.left - 4 &&
      pos.top < rect.bottom + 4 &&
      pos.top + cardH > rect.top - 4;

    const fitsViewport = (pos) =>
      pos.left >= pad &&
      pos.left + cardW <= vw - pad &&
      pos.top >= pad &&
      pos.top + cardH <= vh - pad;

    let chosen = null;
    for (const cand of candidates) {
      const clamped = {
        left: clamp(cand.left, pad, Math.max(pad, vw - cardW - pad)),
        top: clamp(cand.top, pad, Math.max(pad, vh - cardH - pad)),
      };
      if (fitsViewport(cand) && !overlaps(cand)) {
        chosen = cand;
        break;
      }
      if (!chosen && !overlaps(clamped)) {
        chosen = clamped;
      }
    }
    if (!chosen) {
      chosen = {
        left: clamp(candidates[0].left, pad, Math.max(pad, vw - cardW - pad)),
        top: clamp(candidates[0].top, pad, Math.max(pad, vh - cardH - pad)),
      };
    }

    cardEl.style.left = `${chosen.left}px`;
    cardEl.style.top = `${chosen.top}px`;
  }

  function countTransitiveReach(startId, directionMap) {
    const visited = new Set();
    const stack = [startId];
    visited.add(startId);
    while (stack.length > 0) {
      const curr = stack.pop();
      const neighbors = directionMap.get(curr) || [];
      for (const item of neighbors) {
        if (!visited.has(item.neighborId)) {
          visited.add(item.neighborId);
          stack.push(item.neighborId);
        }
      }
    }
    return Math.max(0, visited.size - 1);
  }

  function appendHoverCardRow(grid, label, value) {
    const cleanLabel = String(label || "").trim();
    const cleanValue = String(value === undefined || value === null ? "" : value).trim();
    if (!cleanLabel) return;
    grid.appendChild(el("dt", { text: cleanLabel }));
    grid.appendChild(el("dd", { text: cleanValue || "Unavailable (not collected)" }));
  }

  function renderHoverCardContent(payload) {
    const card = document.getElementById("atlas-hover-card");
    if (!card || !payload) return;
    clear(card);

    if (payload.kind === "node" && payload.entity) {
      const entity = payload.entity;
      const d = entity.data || {};
      const commit = getActiveCommit();
      const nodeId = payload.target && typeof payload.target.id === "function" ? payload.target.id() : entity.id;
      const directInCount = (graphAdjacencyIndex.directIn.get(nodeId) || []).length;
      const directOutCount = (graphAdjacencyIndex.directOut.get(nodeId) || []).length;
      const transInCount = countTransitiveReach(nodeId, graphAdjacencyIndex.directIn);
      const transOutCount = countTransitiveReach(nodeId, graphAdjacencyIndex.directOut);

      const displayTitle = humanizeHoverEntityName(entity.name || d.name || entity.id);
      const badgeLabel = formatHoverKindBadge(entity.kind || "node");
      const headerChildren = [el("span", { className: "hover-card-title", text: displayTitle })];
      if (badgeLabel) {
        headerChildren.push(el("span", { className: "hover-card-badge", text: badgeLabel }));
      }
      card.appendChild(el("div", { className: "hover-card-header" }, headerChildren));

      // Declare temporary preview when hovering a node other than the committed selection.
      if (state.selected && state.selected.id && state.selected.id !== nodeId) {
        const selName = humanizeHoverEntityName(state.selected.name || state.selected.id);
        card.appendChild(el("div", {
          className: "hover-card-subtitle",
          text: `Temporary preview · Selected: ${selName}`,
        }));
      }

      // Show human parent context/zone only when it adds distinct context beyond the title.
      const rawParent = entity.kind === "context" ? (d.zone || "") : (entity.context || d.context || d.zone || "");
      const humanParent = rawParent ? humanizeHoverEntityName(rawParent) : "";
      if (humanParent && humanParent.toLowerCase() !== displayTitle.toLowerCase()) {
        const prefix = entity.kind === "context" ? "Zone" : "Context";
        card.appendChild(el("div", { className: "hover-card-subtitle", text: `${prefix}: ${humanParent}` }));
      }

      const desc = d.docstring || d.description || d.summary || "";
      if (desc) {
        card.appendChild(el("div", { className: "hover-card-desc", text: String(desc).trim().slice(0, 180) }));
      }

      const grid = el("dl", { className: "hover-card-grid" });
      appendHoverCardRow(grid, "Used by (↑)", formatHoverRelationCount(directInCount, transInCount));
      appendHoverCardRow(grid, "Uses (↓)", formatHoverRelationCount(directOutCount, transOutCount));
      appendHoverCardRow(grid, "Inventory", summarizeHoverNodeInventory(entity, commit));
      appendHoverCardRow(grid, "Size", formatHoverLocSummary(entity));

      const lensLabel = LENS_LABELS_W26[state.lens] || state.lens;
      if (state.lens === "hotspots") {
        const maxCc = entity.kind === "context" ? getHotspotMaxCc(d, "context") : (d.complexity_max ?? d.complexity ?? 0);
        const churnVal = d.recent_churn_20 ?? d.churn;
        const churnText = churnVal !== undefined && churnVal !== null ? `Churn ${churnVal}` : "Churn unavailable";
        appendHoverCardRow(grid, lensLabel, `Max CC ${maxCc} · ${churnText}`);
      } else if (d.docstring_coverage !== undefined && d.docstring_coverage !== null) {
        appendHoverCardRow(grid, lensLabel, `Doc ${Math.round(d.docstring_coverage * 100)}%`);
      }

      card.appendChild(grid);
      card.appendChild(el("div", {
        className: "hover-card-limit",
        text: "Click selects · Double-click drills down · Esc closes preview",
      }));
    } else if (payload.kind === "edge" && payload.edgeData) {
      const ed = payload.edgeData;
      const src = humanizeHoverEntityName(ed.source || "source");
      const tgt = humanizeHoverEntityName(ed.target || "target");
      const edgeKind = ed.edgeKind ? String(ed.edgeKind) : "Dependency";
      const headerChildren = [el("span", { className: "hover-card-title", text: `${src} → ${tgt}` })];
      if (edgeKind) {
        headerChildren.push(el("span", { className: "hover-card-badge", text: edgeKind }));
      }
      card.appendChild(el("div", { className: "hover-card-header" }, headerChildren));

      const grid = el("dl", { className: "hover-card-grid" });
      appendHoverCardRow(grid, "Uses (↓)", `${src} uses ${tgt}`);
      appendHoverCardRow(grid, "Used by (↑)", `${tgt} is used by ${src}`);
      appendHoverCardRow(grid, "Weight", `${ed.weight || 1} reference${(ed.weight || 1) === 1 ? "" : "s"}`);
      appendHoverCardRow(grid, "Scope", ed.isInternal ? "Internal" : "Cross-context");
      if (ed.isCycle) {
        appendHoverCardRow(grid, "Cycle", "Part of dependency cycle");
      }
      const evs = Array.isArray(ed.evidences) ? ed.evidences : [];
      if (evs.length > 0) {
        const firstEv = evs[0];
        let loc = "";
        if (typeof firstEv === "string") {
          loc = firstEv.trim();
        } else if (firstEv && typeof firstEv === "object") {
          const evFile = firstEv.source_path || firstEv.file || firstEv.path || firstEv.source_module || "";
          const evLine = firstEv.lineno || firstEv.line || "";
          loc = evFile && evLine ? `${evFile}:${evLine}` : String(evFile || evLine || "");
        }
        if (loc) {
          appendHoverCardRow(grid, "Evidence", evs.length > 1 ? `${loc} (+${evs.length - 1} more)` : loc);
        }
      }
      card.appendChild(grid);
      card.appendChild(el("div", {
        className: "hover-card-limit",
        text: "Click edge to pin full evidence in Inspector · Esc closes preview",
      }));
    } else if (payload.kind === "group" && payload.target) {
      const grp = payload.target;
      const children = grp.children ? grp.children("[!isGroup]") : [];
      const total = children.length || 0;
      let stubs = 0;
      let generated = 0;
      if (children.forEach) {
        children.forEach((ch) => {
          const e = ch.data && ch.data("entity");
          const d = (e && e.data) || {};
          if (d.is_stub) stubs += 1;
          if (d.is_generated) generated += 1;
        });
      }
      const label = humanizeHoverEntityName((grp.data && (grp.data("label") || grp.id())) || "Area");
      card.appendChild(el("div", { className: "hover-card-header" },
        el("span", { className: "hover-card-title", text: label }),
        el("span", { className: "hover-card-badge", text: "Area" })
      ));
      const grid = el("dl", { className: "hover-card-grid" });
      appendHoverCardRow(grid, "Visible / Total", `${total} / ${total}`);
      appendHoverCardRow(grid, "Stubs", String(stubs));
      appendHoverCardRow(grid, "Generated", String(generated));
      card.appendChild(grid);
      card.appendChild(el("div", {
        className: "hover-card-limit",
        text: "Click area to scope · Esc closes preview",
      }));
    } else if (payload.kind === "info") {
      const headerChildren = [
        el("span", { className: "hover-card-title", text: String(payload.title || "Details") }),
      ];
      if (payload.badge && String(payload.badge).trim()) {
        headerChildren.push(el("span", { className: "hover-card-badge", text: String(payload.badge).trim() }));
      }
      card.appendChild(el("div", { className: "hover-card-header" }, headerChildren));
      if (payload.body) {
        card.appendChild(el("div", { className: "hover-card-desc", text: String(payload.body) }));
      }
      if (Array.isArray(payload.rows) && payload.rows.length > 0) {
        const grid = el("dl", { className: "hover-card-grid" });
        for (const [k, v] of payload.rows) {
          appendHoverCardRow(grid, k, v);
        }
        card.appendChild(grid);
      }
    }

    card.hidden = false;
    positionHoverCard(payload.rect, card);
  }

  function hideAtlasHoverCard() {
    const card = document.getElementById("atlas-hover-card");
    if (card) card.hidden = true;
  }

  function renderLensGuideActiveSummary() {
    const box = document.getElementById("lens-guide-active-summary");
    if (!box) return;
    clear(box);
    const activeLens = activePreviewLens || state.lens;
    const idx = Math.max(0, LENS_KEYS_ORDER.indexOf(activeLens));
    const row = LENS_GUIDE_ROWS[idx] || LENS_GUIDE_ROWS[0];
    if (!row) return;
    const fields = [
      ["Active Lens", row[0]],
      ["Question", row[1]],
      ["Source", row[2]],
      ["Formula / Scale", row[3]],
      ["Denominator", row[4]],
      ["Limit", row[5]],
    ];
    for (const [k, v] of fields) {
      box.appendChild(el("div", {},
        el("strong", { text: `${k}: ` }),
        el("span", { text: v })
      ));
    }
  }

  function renderLensGuideOptions() {
    const wrap = document.getElementById("lens-guide-options");
    if (!wrap) return;
    clear(wrap);
    for (const key of LENS_KEYS_ORDER) {
      const label = LENS_LABELS_W26[key] || key;
      const btn = el("button", {
        type: "button",
        role: "option",
        className: "lens-guide-option-row",
        "aria-selected": String(key === state.lens),
        text: label,
      });
      if (key === state.lens) btn.classList.add("is-active-lens");
      if (key === activePreviewLens) btn.classList.add("is-preview-lens");
      btn.addEventListener("pointerenter", () => {
        if (lensPreviewController) lensPreviewController.enter(key);
      });
      btn.addEventListener("pointerleave", () => {
        if (lensPreviewController) lensPreviewController.leave();
      });
      btn.addEventListener("focus", () => {
        if (lensPreviewController) lensPreviewController.enter(key);
      });
      btn.addEventListener("blur", () => {
        if (lensPreviewController) lensPreviewController.leave();
      });
      btn.addEventListener("click", () => {
        revertLensPreview();
        const lensSel = document.getElementById("lens-select");
        if (lensSel) {
          lensSel.value = key;
          lensSel.dispatchEvent(new Event("change", { bubbles: true }));
        }
        if (lensGuideController) lensGuideController.dismiss();
      });
      wrap.appendChild(btn);
    }
  }

  function activateLensPreview(lensKey) {
    if (!lensKey || lensKey === state.lens) {
      revertLensPreview();
      return;
    }
    activePreviewLens = lensKey;
    const badge = document.getElementById("lens-preview-badge");
    if (badge) {
      const label = LENS_LABELS_W26[lensKey] || lensKey;
      badge.textContent = `Preview: ${label}`;
      badge.hidden = false;
    }
    if (cyInstance && !(typeof cyInstance.destroyed === "function" && cyInstance.destroyed())) {
      const commit = getActiveCommit();
      const diff = state.mode === "diff"
        ? computeDiff(commits[state.baseIndex], commits[state.targetIndex])
        : null;
      if (!savedLensNodeStyles) {
        savedLensNodeStyles = new Map();
        cyInstance.nodes("[!isGroup]").forEach((n) => {
          savedLensNodeStyles.set(n.id(), {
            bg: n.style("background-color"),
            border: n.style("border-color"),
            color: n.style("color"),
          });
        });
      }
      cyInstance.batch(() => {
        cyInstance.nodes("[!isGroup]").forEach((n) => {
          const entity = n.data("entity");
          if (!entity) return;
          const st = lensStyle(entity, entity.kind, commit, diff, lensKey);
          if (st && st.bg) n.style("background-color", st.bg);
          if (st && st.border) n.style("border-color", st.border);
          if (st && st.text) n.style("color", st.text);
        });
      });
    }
    renderLensGuideActiveSummary();
    renderLensGuideOptions();
  }

  function revertLensPreview() {
    activePreviewLens = null;
    const badge = document.getElementById("lens-preview-badge");
    if (badge) {
      badge.textContent = "";
      badge.hidden = true;
    }
    if (savedLensNodeStyles && cyInstance && !(typeof cyInstance.destroyed === "function" && cyInstance.destroyed())) {
      cyInstance.batch(() => {
        savedLensNodeStyles.forEach((st, id) => {
          const n = cyInstance.getElementById(id);
          if (n && n.length) {
            if (st.bg) n.style("background-color", st.bg);
            if (st.border) n.style("border-color", st.border);
            if (st.color) n.style("color", st.color);
          }
        });
      });
    }
    savedLensNodeStyles = null;
    renderLensGuideActiveSummary();
    renderLensGuideOptions();
  }

  function renderConfigPreviewPopover() {
    const pop = document.getElementById("config-preview-popover");
    const grid = document.getElementById("config-preview-grid");
    const btn = document.getElementById("btn-toggle-config-strip");
    if (!pop || !grid || !btn) return;
    clear(grid);
    const activeCommit = getActiveCommit();
    const sha = activeCommit ? (activeCommit.short_sha || String(activeCommit.sha || "").slice(0, 7)) : "—";
    const scopeParts = [];
    if (state.scope && state.scope.context) scopeParts.push(state.scope.context);
    if (state.scope && state.scope.module) scopeParts.push(state.scope.module);
    if (state.scope && state.scope.cls) scopeParts.push(state.scope.cls);
    const rows = [
      ["Project", String((payload && payload.repo_name) || "—")],
      ["Branch", String(state.branch || "—")],
      ["Commit", sha],
      ["Timeline", `${commits.length} snapshots`],
      ["Diff", state.mode === "diff" ? "Active (A/B)" : "Snapshot"],
      ["Projection", TAB_LABELS_W26[state.activeTab] || state.activeTab || "Blueprint"],
      ["Lens", LENS_LABELS_W26[state.lens] || state.lens || "Architecture"],
      ["Z-level", `Z${state.zoomLevel}`],
      ["Scope", scopeParts.length ? scopeParts.join(" / ") : "Repository root"],
      ["Filters", state.showStubs ? "Stubs shown" : "Stubs hidden"],
    ];
    for (const [k, v] of rows) {
      grid.appendChild(el("dt", { text: k }));
      grid.appendChild(el("dd", { text: v }));
    }
    pop.hidden = false;
    positionExportsPopover(btn, pop);
  }

  function hideConfigPreviewPopover() {
    const pop = document.getElementById("config-preview-popover");
    if (pop) pop.hidden = true;
  }

  function cancelAllHoverPreviews() {
    if (hoverCardController) hoverCardController.reset();
    hideAtlasHoverCard();
    if (lensPreviewController) lensPreviewController.reset();
    revertLensPreview();
    if (lensGuideController) lensGuideController.reset();
    if (configPreviewController) configPreviewController.reset();
    hideConfigPreviewPopover();
    for (const entry of topbarMenuControllers) {
      entry.controller.reset();
    }
    activeTopbarMenuId = null;
    if (cyInstance && !(typeof cyInstance.destroyed === "function" && cyInstance.destroyed())) {
      clearCanvasHoverHighlight(cyInstance);
    }
  }

  function dismissTopHoverSurface() {
    if (lensPreviewController && lensPreviewController.dismiss()) {
      revertLensPreview();
      return true;
    }
    if (hoverCardController && hoverCardController.dismiss()) {
      hideAtlasHoverCard();
      clearCanvasHoverHighlight(cyInstance);
      if (typeof announce === "function") announce("Preview dismissed.");
      return true;
    }
    // Dismiss active canvas hover highlight even if hoverCardController had not yet opened the card.
    const hoverCardEl = document.getElementById("atlas-hover-card");
    const hasHoverCardOpen = Boolean(hoverCardEl && !hoverCardEl.hidden);
    const hasCanvasHover = Boolean(
      cyInstance &&
      !(typeof cyInstance.destroyed === "function" && cyInstance.destroyed()) &&
      cyInstance.elements(".hover-target, .hover-neighbor, .hover-edge-in, .hover-edge-out, .hover-edge-active, .hover-group-outline, .hover-dim").length > 0
    );
    if (hasHoverCardOpen || hasCanvasHover) {
      hideAtlasHoverCard();
      clearCanvasHoverHighlight(cyInstance);
      if (typeof announce === "function") announce("Preview dismissed.");
      return true;
    }
    if (configPreviewController && configPreviewController.dismiss()) {
      hideConfigPreviewPopover();
      return true;
    }
    if (lensGuideController && lensGuideController.dismiss()) {
      closeAllTopbarPopovers("");
      const trigger = document.getElementById("lens-label-trigger");
      if (trigger) {
        trigger.setAttribute("aria-expanded", "false");
        if (typeof trigger.focus === "function") trigger.focus();
      }
      return true;
    }
    // Wave 31 residual fix: close #lens-guide-popover even when opened/pinned via click.
    const lensPop = document.getElementById("lens-guide-popover");
    if (lensPop) {
      let isLensPopOpen = false;
      try {
        isLensPopOpen = lensPop.matches(":popover-open") || lensPop.classList.contains("is-open");
      } catch (_err) {
        isLensPopOpen = lensPop.classList.contains("is-open");
      }
      if (isLensPopOpen) {
        const focusWasInside = lensPop.contains(document.activeElement);
        if (lensGuideController) lensGuideController.reset();
        revertLensPreview();
        closeAllTopbarPopovers("");
        const trigger = document.getElementById("lens-label-trigger");
        if (trigger) {
          trigger.setAttribute("aria-expanded", "false");
          if (focusWasInside && typeof trigger.focus === "function") trigger.focus();
        }
        return true;
      }
    }
    for (const entry of topbarMenuControllers) {
      if (entry.controller.getState() !== "IDLE") {
        entry.controller.dismiss();
        activeTopbarMenuId = null;
        closeAllTopbarPopovers("");
        const trigger = document.getElementById(entry.btnId);
        if (trigger && typeof trigger.focus === "function") trigger.focus();
        return true;
      }
    }
    return false;
  }

  function openPopoverSurface(btn, pop) {
    const supportsPopover = "popover" in HTMLElement.prototype && typeof pop.showPopover === "function";
    closeAllTopbarPopovers(pop.id);
    positionExportsPopover(btn, pop);
    if (supportsPopover) {
      try { if (!pop.matches(":popover-open")) pop.showPopover(); } catch (_err) { pop.classList.add("is-open"); }
    } else {
      pop.classList.add("is-open");
    }
    positionExportsPopover(btn, pop);
    btn.setAttribute("aria-expanded", "true");
  }

  function closePopoverSurface(btn, pop) {
    const supportsPopover = "popover" in HTMLElement.prototype && typeof pop.hidePopover === "function";
    if (supportsPopover) {
      try { if (pop.matches(":popover-open")) pop.hidePopover(); } catch (_err) { /* ignore */ }
    }
    pop.classList.remove("is-open");
    if (btn) btn.setAttribute("aria-expanded", "false");
  }

  function initWave31HoverEngine() {
    hoverCardController = createHoverIntentController({
      delayMs: HOVER_TIMINGS.cardMs,
      exitGraceMs: HOVER_TIMINGS.exitGraceMs,
      onOpen: (payload) => renderHoverCardContent(payload),
      onClose: () => {
        hideAtlasHoverCard();
        clearCanvasHoverHighlight(cyInstance);
      },
    });
    const card = document.getElementById("atlas-hover-card");
    if (card) {
      card.addEventListener("pointerenter", () => hoverCardController.panelEnter());
      card.addEventListener("pointerleave", () => hoverCardController.panelLeave());
    }

    // Wire delegated [data-hover-detail] triggers for both pointer hover and keyboard focus (WCAG 2.2 SC 1.4.13).
    const showHoverDetailFor = (target) => {
      if (!target || typeof target.closest !== "function" || !hoverCardController) return;
      const trigger = target.closest("[data-hover-detail]");
      if (!trigger) return;
      const detail = trigger.getAttribute("data-hover-detail");
      if (!detail) return;
      const labelEl = trigger.querySelector && trigger.querySelector("th");
      const heading = labelEl ? String(labelEl.textContent || "").trim() : String(trigger.textContent || "Details").trim().slice(0, 64);
      hoverCardController.enter({
        kind: "info",
        title: heading || "Details",
        body: detail,
        rect: typeof trigger.getBoundingClientRect === "function" ? trigger.getBoundingClientRect() : null,
      });
    };
    const hideHoverDetailFor = (target) => {
      if (!target || typeof target.closest !== "function" || !hoverCardController) return;
      if (!target.closest("[data-hover-detail]")) return;
      hoverCardController.leave();
    };
    document.addEventListener("pointerenter", (ev) => showHoverDetailFor(ev.target), true);
    document.addEventListener("mouseenter", (ev) => showHoverDetailFor(ev.target), true);
    document.addEventListener("pointerleave", (ev) => hideHoverDetailFor(ev.target), true);
    document.addEventListener("mouseleave", (ev) => hideHoverDetailFor(ev.target), true);
    document.addEventListener("focusin", (ev) => showHoverDetailFor(ev.target));
    document.addEventListener("focusout", (ev) => hideHoverDetailFor(ev.target));

    lensPreviewController = createHoverIntentController({
      delayMs: HOVER_TIMINGS.lensPreviewMs,
      exitGraceMs: HOVER_TIMINGS.exitGraceMs,
      onOpen: (lensKey) => activateLensPreview(lensKey),
      onClose: () => revertLensPreview(),
    });

    const lensTrigger = document.getElementById("lens-label-trigger");
    const lensPop = document.getElementById("lens-guide-popover");
    if (lensTrigger && lensPop) {
      lensGuideController = createHoverIntentController({
        delayMs: HOVER_TIMINGS.menuMs,
        exitGraceMs: HOVER_TIMINGS.exitGraceMs,
        onOpen: () => {
          renderLensGuideActiveSummary();
          renderLensGuideOptions();
          renderLensGuideTable();
          openPopoverSurface(lensTrigger, lensPop);
        },
        onClose: () => {
          revertLensPreview();
          closePopoverSurface(lensTrigger, lensPop);
        },
      });
      lensTrigger.addEventListener("pointerenter", () => lensGuideController.enter());
      lensTrigger.addEventListener("pointerleave", () => lensGuideController.leave());
      lensTrigger.addEventListener("focus", () => lensGuideController.enter());
      lensTrigger.addEventListener("blur", () => lensGuideController.leave());
      lensPop.addEventListener("pointerenter", () => lensGuideController.panelEnter());
      lensPop.addEventListener("pointerleave", () => lensGuideController.panelLeave());
    }

    const configBtn = document.getElementById("btn-toggle-config-strip");
    const configPop = document.getElementById("config-preview-popover");
    if (configBtn && configPop) {
      configPreviewController = createHoverIntentController({
        delayMs: HOVER_TIMINGS.menuMs,
        exitGraceMs: HOVER_TIMINGS.exitGraceMs,
        onOpen: () => {
          if (state.configStripCollapsed) renderConfigPreviewPopover();
        },
        onClose: () => hideConfigPreviewPopover(),
      });
      configBtn.addEventListener("pointerenter", () => {
        if (state.configStripCollapsed) configPreviewController.enter();
      });
      configBtn.addEventListener("pointerleave", () => configPreviewController.leave());
      configBtn.addEventListener("focus", () => {
        if (state.configStripCollapsed) configPreviewController.enter();
      });
      configBtn.addEventListener("blur", () => configPreviewController.leave());
      configBtn.addEventListener("click", () => {
        configPreviewController.dismiss();
        hideConfigPreviewPopover();
      });
      configPop.addEventListener("pointerenter", () => configPreviewController.panelEnter());
      configPop.addEventListener("pointerleave", () => configPreviewController.panelLeave());
    }

    const menuPairs = [
      ["btn-project-actions-menu", "project-actions-popover"],
      ["btn-tools-menu", "tools-popover"],
      ["btn-exports-menu", "exports-popover"],
      ["btn-atlas-menu", "atlas-popover"],
    ];
    topbarMenuControllers = [];
    for (const [btnId, popId] of menuPairs) {
      const btn = document.getElementById(btnId);
      const pop = document.getElementById(popId);
      if (!btn || !pop) continue;
      const controller = createHoverIntentController({
        delayMs: HOVER_TIMINGS.menuMs,
        exitGraceMs: HOVER_TIMINGS.exitGraceMs,
        onOpen: () => {
          activeTopbarMenuId = popId;
          openPopoverSurface(btn, pop);
        },
        onClose: () => {
          if (activeTopbarMenuId === popId) activeTopbarMenuId = null;
          closePopoverSurface(btn, pop);
        },
      });
      topbarMenuControllers.push({ btnId, popId, controller });
      btn.addEventListener("pointerenter", () => {
        const siblingOpen = activeTopbarMenuId !== null && activeTopbarMenuId !== popId;
        if (siblingOpen) {
          for (const other of topbarMenuControllers) {
            if (other.popId !== popId) other.controller.reset();
          }
          controller.enter(undefined, 0);
        } else {
          controller.enter();
        }
      });
      btn.addEventListener("pointerleave", () => controller.leave());
      pop.addEventListener("pointerenter", () => controller.panelEnter());
      pop.addEventListener("pointerleave", () => controller.panelLeave());
    }

    // Inspector-to-canvas hover synchronization for relation items.
    const inspectorBody = document.getElementById("inspector-body");
    if (inspectorBody) {
      inspectorBody.addEventListener("pointerover", (ev) => {
        const target = ev.target && ev.target.closest ? ev.target.closest("[data-node-id], .rel-item, .blast-item") : null;
        if (!target || !cyInstance || (typeof cyInstance.destroyed === "function" && cyInstance.destroyed())) return;
        const nid = target.getAttribute("data-node-id");
        if (nid) {
          const cyNode = cyInstance.getElementById(nid);
          if (cyNode && cyNode.length && !cyNode.data("isGroup")) {
            applyCanvasNodeHoverHighlight(cyInstance, cyNode);
          }
        }
      });
      inspectorBody.addEventListener("pointerout", (ev) => {
        const target = ev.target && ev.target.closest ? ev.target.closest("[data-node-id], .rel-item, .blast-item") : null;
        if (!target) return;
        clearCanvasHoverHighlight(cyInstance);
      });
    }

    // Keyboard navigation on the Blueprint Graph canvas container.
    const graphContainer = document.getElementById("cy-container") || document.getElementById("graph-cy");
    if (graphContainer) {
      if (!graphContainer.hasAttribute("tabindex")) graphContainer.setAttribute("tabindex", "0");
      graphContainer.addEventListener("keydown", (ev) => {
        if (!cyInstance || (typeof cyInstance.destroyed === "function" && cyInstance.destroyed())) return;
        const nodes = cyInstance.nodes("[!isGroup]");
        if (!nodes || !nodes.length) return;
        if (ev.key === "ArrowRight" || ev.key === "ArrowLeft") {
          ev.preventDefault();
          ev.stopPropagation();
          const delta = ev.key === "ArrowRight" ? 1 : -1;
          keyboardGraphNodeIdx = (keyboardGraphNodeIdx + delta + nodes.length) % nodes.length;
          const node = nodes[keyboardGraphNodeIdx];
          applyCanvasNodeHoverHighlight(cyInstance, node);
          hoverCardController.enter({
            kind: "node",
            target: node,
            entity: node.data("entity"),
            rect: getCyElementViewportRect(node, graphContainer),
          }, 0);
        } else if (ev.key === "Enter" && keyboardGraphNodeIdx >= 0 && keyboardGraphNodeIdx < nodes.length) {
          ev.preventDefault();
          const node = nodes[keyboardGraphNodeIdx];
          if (ev.shiftKey) {
            node.emit("dbltap");
          } else {
            node.emit("tap");
          }
        }
      });
    }

    // Cancel stale hover previews whenever committed lens changes.
    const lensSel = document.getElementById("lens-select");
    if (lensSel) {
      lensSel.addEventListener("change", () => cancelAllHoverPreviews());
    }
  }

  function renderProjectDocPreviewPanel(body, docKey, commit) {
    const projectDocs = (commit && commit.project_docs && typeof commit.project_docs === "object") ? commit.project_docs : null;
    const labelMap = {
      readme: "README.md",
      context_map: "CONTEXT-MAP.md",
      glossary: "docs/GLOSSARY.md",
    };
    const fallbackLabel = labelMap[docKey] || docKey;
    const shortSha = commit ? (commit.short_sha || String(commit.sha || "").slice(0, 7)) : "—";

    const headerRow = el("div", { className: "ph-card-header" },
      el("button", {
        type: "button",
        className: "btn btn-sm",
        text: "← Project Home",
        onClick: () => {
          state.activeProjectDocKey = null;
          renderInspector();
        },
      }),
      el("span", { className: "pill pill-slate ph-doc-provenance", text: `${fallbackLabel} @ ${shortSha}` })
    );
    body.appendChild(headerRow);

    if (!projectDocs) {
      body.appendChild(el("div", { className: "ph-card" },
        el("p", { className: "ph-doc-absent", text: "Document body unavailable in this cached snapshot." }),
        el("button", {
          type: "button",
          className: "btn btn-sm",
          text: "Rebuild Index",
          onClick: () => {
            if (workspaceState.serverMode) {
              const rb = document.getElementById("btn-rebuild-project");
              if (rb) rb.click();
            } else {
              openStaticModeDialog("Rebuilding the cached snapshot requires the live Workspace Server.");
            }
          },
        })
      ));
      return;
    }

    const entry = projectDocs[docKey];
    if (!isProjectDocAvailable(entry)) {
      body.appendChild(el("div", { className: "ph-card" },
        el("p", { className: "ph-doc-absent", text: `No ${fallbackLabel} found in this commit.` })
      ));
      return;
    }

    const card = el("div", { className: "ph-card" });
    card.appendChild(el("div", { className: "ph-card-header" },
      el("h3", { className: "ph-card-title", text: String(entry.title || fallbackLabel) }),
      el("span", {
        className: "pill pill-teal ph-doc-provenance",
        text: `${entry.path || fallbackLabel} @ ${String(entry.commit_sha || shortSha).slice(0, 7)}`,
      })
    ));
    if (entry.truncated) {
      card.appendChild(el("div", {
        className: "ph-doc-truncated",
        text: `Showing first ${String(entry.body || "").length} of ${Number(entry.total_chars || 0)} characters.`,
      }));
    }
    const mdWrap = el("div", { className: "ph-doc-preview" });
    mdWrap.appendChild(renderSafeMarkdown(String(entry.body || "")));
    card.appendChild(mdWrap);
    body.appendChild(card);
  }

  function renderProjectHomeInspector(body, commit) {
    const root = el("div", { className: "project-home" });
    const shortSha = commit ? (commit.short_sha || String(commit.sha || "").slice(0, 7) || "—") : "—";

    // Card 1: Quick Map Denominators (Identity lives in top header bar)
    const contexts = commit ? getEffectiveContexts(commit) : [];
    const mods = commit && Array.isArray(commit.modules) ? commit.modules : [];
    const populatedMods = mods.filter((m) => !m.is_stub).length;
    const metrics = (commit && commit.metrics) || {};
    const docKeys = Object.keys((payload && payload.documents) || {});
    const denomCard = el("section", { className: "ph-card", "aria-label": "Quick Map Denominators" });
    denomCard.appendChild(el("h3", { className: "ph-card-title", text: "Quick Map Denominators" }));
    const denomGrid = el("div", { className: "ph-denom-grid" });
    for (const [label, value] of [
      ["Contexts", String(contexts.length)],
      ["Populated / Total Modules", `${populatedMods} / ${mods.length}`],
      ["Symbols", String(metrics.total_symbols || 0)],
      ["Tests", String(metrics.total_tests || 0)],
      ["ADRs / SPECs", String(docKeys.length)],
    ]) {
      denomGrid.appendChild(el("div", { className: "ph-denom-cell" },
        el("span", { className: "ph-denom-label", text: label }),
        el("span", { className: "ph-denom-value", text: value })
      ));
    }
    denomCard.appendChild(denomGrid);
    root.appendChild(denomCard);

    // Card 3: Commit README.md (Sanitized pure-DOM Markdown)
    const readmeCard = el("section", { className: "ph-card", "aria-label": "Commit README" });
    const projectDocs = (commit && commit.project_docs && typeof commit.project_docs === "object") ? commit.project_docs : null;
    if (!projectDocs) {
      readmeCard.appendChild(el("div", { className: "ph-card-header" },
        el("h3", { className: "ph-card-title", text: "README.md" }),
        el("span", { className: "pill pill-amber ph-doc-provenance", text: "Cache upgrade needed" })
      ));
      readmeCard.appendChild(el("p", {
        className: "ph-doc-absent",
        text: "Document body unavailable in this cached snapshot.",
      }));
      readmeCard.appendChild(el("button", {
        type: "button",
        className: "btn btn-sm",
        text: "Rebuild Index",
        onClick: () => {
          if (workspaceState.serverMode) {
            const rb = document.getElementById("btn-rebuild-project");
            if (rb) rb.click();
          } else {
            openStaticModeDialog("Rebuilding the cached snapshot requires the live Workspace Server.");
          }
        },
      }));
    } else {
      const readme = projectDocs.readme;
      if (!isProjectDocAvailable(readme)) {
        readmeCard.appendChild(el("div", { className: "ph-card-header" },
          el("h3", { className: "ph-card-title", text: "README.md" }),
          el("span", { className: "pill pill-slate ph-doc-provenance", text: `absent @ ${shortSha}` })
        ));
        readmeCard.appendChild(el("p", {
          className: "ph-doc-absent",
          text: "No README.md found in this commit.",
        }));
      } else {
        readmeCard.appendChild(el("div", { className: "ph-card-header" },
          el("h3", { className: "ph-card-title", text: String(readme.title || "README.md") }),
          el("span", {
            className: "pill pill-teal ph-doc-provenance",
            text: `${readme.path || "README.md"} @ ${String(readme.commit_sha || shortSha).slice(0, 7)}`,
          })
        ));
        if (readme.truncated) {
          readmeCard.appendChild(el("div", {
            className: "ph-doc-truncated",
            text: `Showing first ${String(readme.body || "").length} of ${Number(readme.total_chars || 0)} characters.`,
          }));
        }
        const mdWrap = el("div", { className: "ph-doc-preview" });
        mdWrap.appendChild(renderSafeMarkdown(String(readme.body || "")));
        readmeCard.appendChild(mdWrap);
      }
    }
    root.appendChild(readmeCard);

    // Card 4: Project Documents quick-preview (CONTEXT-MAP.md & docs/GLOSSARY.md)
    const docsCard = el("section", { className: "ph-card", "aria-label": "Project Documents" });
    docsCard.appendChild(el("h3", { className: "ph-card-title", text: "Project Documents" }));
    const quickDocs = el("div", { className: "ph-quick-actions" });
    for (const [key, label] of [
      ["context_map", "CONTEXT-MAP.md"],
      ["glossary", "docs/GLOSSARY.md"],
    ]) {
      quickDocs.appendChild(el("button", {
        type: "button",
        className: "btn btn-sm",
        text: `Preview ${label}`,
        onClick: () => {
          state.activeProjectDocKey = key;
          renderInspector();
        },
      }));
    }
    docsCard.appendChild(quickDocs);
    root.appendChild(docsCard);

    // Card 5: Recent ADRs & SPECs
    const adrCard = el("section", { className: "ph-card", "aria-label": "Recent ADRs and SPECs" });
    adrCard.appendChild(el("h3", { className: "ph-card-title", text: "Recent ADRs & SPECs" }));
    const recentRefs = docKeys.slice().sort().slice(-6).reverse();
    if (!recentRefs.length) {
      adrCard.appendChild(el("p", { className: "ph-doc-absent", text: "No ADRs or SPECs indexed in this snapshot." }));
    } else {
      const list = el("div", { className: "ph-adr-list" });
      for (const ref of recentRefs) {
        list.appendChild(el("button", {
          type: "button",
          className: "btn btn-sm ph-adr-btn",
          text: normalizeDocId(ref),
          onClick: () => openDocumentReader(ref),
        }));
      }
      adrCard.appendChild(list);
    }
    root.appendChild(adrCard);

    // Card 6: Suggested Next Clicks
    const nextCard = el("section", { className: "ph-card", "aria-label": "Suggested Next Clicks" });
    nextCard.appendChild(el("h3", { className: "ph-card-title", text: "Suggested Next Clicks" }));
    const nextActions = el("div", { className: "ph-next-clicks" });
    nextActions.appendChild(el("button", {
      type: "button",
      className: "btn btn-sm",
      text: "Open Z0 Territories",
      onClick: () => {
        const graphTab = document.getElementById("tab-graph");
        if (graphTab) switchTab(graphTab);
        setSemanticZoom(0);
      },
    }));
    nextActions.appendChild(el("button", {
      type: "button",
      className: "btn btn-sm",
      text: "Explore Hotspots",
      onClick: () => {
        state.lens = "hotspots";
        const lensSel = document.getElementById("lens-select");
        if (lensSel) lensSel.value = "hotspots";
        renderAll();
        syncWave26Chrome();
      },
    }));
    nextActions.appendChild(el("button", {
      type: "button",
      className: "btn btn-sm",
      text: "Inspect Delivery Map",
      onClick: () => {
        state.investigateMode = "delivery";
        const invTab = document.getElementById("tab-investigate");
        if (invTab) switchTab(invTab);
        if (typeof setInvestigateMode === "function") setInvestigateMode("delivery");
      },
    }));
    nextActions.appendChild(el("button", {
      type: "button",
      className: "btn btn-sm",
      text: "Open Quick Search",
      onClick: () => openSearchDialog(),
    }));
    nextCard.appendChild(nextActions);
    root.appendChild(nextCard);

    body.appendChild(root);
  }

  function renderProjectSelect() {
    const sel = document.getElementById("project-select");
    if (sel) {
      clear(sel);
      for (const proj of workspaceState.projects) {
        const val = String(proj.repo_path || "");
        sel.appendChild(el("option", { value: val, text: formatProjectOptionLabel(proj) }));
      }
      if (workspaceState.activeRepoPath) {
        sel.value = workspaceState.activeRepoPath;
      }
    }
    const openBtn = document.getElementById("btn-open-projects");
    if (openBtn) {
      openBtn.textContent = `Projects (${workspaceState.projects.length})`;
    }
    renderProjectRepertoireModal();
  }

  async function renameWorkspaceProject(slug, displayName) {
    const cleaned = String(displayName || "").trim();
    if (!cleaned) return { ok: false, error: "Display name must not be empty." };
    try {
      const resp = await fetch(`/api/projects/${encodeURIComponent(slug)}/rename`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ display_name: cleaned }),
      });
      const body = await resp.json().catch(() => null);
      if (!resp.ok || !body) {
        return { ok: false, error: (body && body.error) ? String(body.error) : `Rename failed (HTTP ${resp.status})` };
      }
      upsertProjectMetadata(body);
      renderProjectSelect();
      announce(`Renamed project to ${body.display_name || cleaned}`);
      return { ok: true, metadata: body };
    } catch (err) {
      return { ok: false, error: err && err.message ? String(err.message) : "Network error renaming project" };
    }
  }

  async function removeWorkspaceProjectFromList(slug, displayLabel, deleteCache) {
    const purgeCache = Boolean(deleteCache);
    try {
      const resp = await fetch(`/api/projects/${encodeURIComponent(slug)}/remove`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ delete_cache: purgeCache }),
      });
      const body = await resp.json().catch(() => null);
      if (!resp.ok) {
        const msg = (body && body.error) ? String(body.error) : `Remove failed (HTTP ${resp.status})`;
        setProjectStatus(msg, "error");
        return { ok: false, error: msg };
      }
      if (purgeCache) {
        workspaceState.projects = workspaceState.projects.filter((p) => p.slug !== slug);
      } else {
        workspaceState.projects = workspaceState.projects.filter((p) => p.slug !== slug);
      }
      renderProjectSelect();
      const scopeLabel = purgeCache ? "list and cache" : "list";
      setProjectStatus(`Removed ${displayLabel} from ${scopeLabel}`, "ok");
      announce(`Removed ${displayLabel} from ATL ${scopeLabel}`);
      return { ok: true };
    } catch (err) {
      const msg = err && err.message ? String(err.message) : "Network error removing project";
      setProjectStatus(msg, "error");
      return { ok: false, error: msg };
    }
  }

  function resolveProjectCacheState(proj) {
    const raw = String((proj && (proj.cache_state || proj.status)) || "").trim().toLowerCase();
    if (raw === "ready" || raw === "cached") return "ready";
    if (raw === "updating" || raw === "refreshing") return "updating";
    if (raw === "stale") return "stale";
    if (raw === "failed" || raw === "error") return "failed";
    return "not_built";
  }

  function getStatusPillClass(cacheState) {
    if (cacheState === "ready") return "pill pill-green";
    if (cacheState === "updating") return "pill pill-blue";
    if (cacheState === "stale") return "pill pill-amber";
    if (cacheState === "failed") return "pill pill-rose";
    return "pill pill-slate";
  }

  function getProjectParentDir(proj) {
    if (proj && proj.parent_dir) return String(proj.parent_dir);
    if (proj && proj.parent_folder) return String(proj.parent_folder);
    const loc = String((proj && (proj.repo_path || proj.full_path || proj.source_url || proj.remote_url)) || "");
    const parts = loc.replace(/[/\\]+$/, "").split(/[/\\:]/).filter(Boolean);
    return parts.length >= 2 ? parts[parts.length - 2] : "";
  }

  function sortRepertoireProjects(list, sortMode) {
    const statusOrder = { failed: 0, updating: 1, stale: 2, ready: 3, not_built: 4 };
    const mode = String(sortMode || "recent");
    return list.slice().sort((a, b) => {
      const aActive = Boolean(workspaceState.activeRepoPath && a.repo_path === workspaceState.activeRepoPath);
      const bActive = Boolean(workspaceState.activeRepoPath && b.repo_path === workspaceState.activeRepoPath);
      if (aActive !== bActive) return aActive ? -1 : 1;

      if (mode === "name") {
        const an = String(a.display_name || a.repo_name || a.slug || "").toLowerCase();
        const bn = String(b.display_name || b.repo_name || b.slug || "").toLowerCase();
        return an.localeCompare(bn);
      }
      if (mode === "size") {
        const as = Number(a.payload_size_bytes || a.size_bytes || 0);
        const bs = Number(b.payload_size_bytes || b.size_bytes || 0);
        return bs - as;
      }
      if (mode === "status") {
        const ao = statusOrder[resolveProjectCacheState(a)] ?? 9;
        const bo = statusOrder[resolveProjectCacheState(b)] ?? 9;
        if (ao !== bo) return ao - bo;
        return String(a.display_name || a.repo_name || "").localeCompare(String(b.display_name || b.repo_name || ""));
      }
      const at = String(a.last_accessed_at || a.last_opened_at || a.updated_at || a.last_checked_at || "");
      const bt = String(b.last_accessed_at || b.last_opened_at || b.updated_at || b.last_checked_at || "");
      return bt.localeCompare(at);
    });
  }

  function buildRepertoireRow(proj, nameCounts) {
    const cacheState = resolveProjectCacheState(proj);
    const isCached = Boolean(
      proj.is_cached === true || cacheState === "ready" || cacheState === "updating" || cacheState === "stale" || proj.status === "cached"
    );
    const isRemote = proj.source_kind === "remote";
    const isActive = Boolean(
      workspaceState.activeRepoPath && proj.repo_path === workspaceState.activeRepoPath
    );
    const displayName = String(proj.display_name || proj.repo_name || proj.slug || "repo");
    const parentDir = getProjectParentDir(proj);
    const isDuplicateName = (nameCounts.get(displayName.toLowerCase()) || 0) > 1;
    const fullLoc = isRemote && (proj.source_url || proj.remote_url)
      ? String(proj.source_url || proj.remote_url)
      : String(proj.full_path || proj.repo_path || "");
    const rawBytes = proj.payload_size_bytes !== undefined && proj.payload_size_bytes !== null
      ? proj.payload_size_bytes
      : (proj.size_bytes !== undefined && proj.size_bytes !== null ? proj.size_bytes : 0);
    const sizeText = formatCacheSize(rawBytes, isCached);
    const branchText = proj.branch || proj.default_branch || "";
    const commitShaText = proj.commit_sha ? String(proj.commit_sha).slice(0, 7) : "";
    const cacheDateRaw = proj.last_checked_at || proj.updated_at || proj.last_accessed_at || "";
    const cacheDateText = cacheDateRaw
      ? (formatHumanDate(cacheDateRaw) || String(cacheDateRaw).slice(0, 16).replace("T", " "))
      : "Never checked";
    const langsText = Array.isArray(proj.languages) && proj.languages.length > 0
      ? proj.languages.join(", ")
      : "";
    const lastError = proj.last_error ? String(proj.last_error) : "";
    const statusLabel = cacheState.replace("_", " ");
    const cacheExplain = isCached
      ? (isRemote ? "Remote repo cached locally" : "Cached snapshot ready")
      : "Not built yet — click to analyze";
    const statusTitle = [
      cacheExplain,
      `Status: ${statusLabel}`,
      proj.last_checked_at ? `Last checked: ${proj.last_checked_at}` : "Last checked: never",
      lastError ? `Error: ${lastError}` : "",
    ].filter(Boolean).join(" | ");

    const titleLine = el("div", { className: "repertoire-row-title-line" },
      el("span", { className: "repertoire-row-name", title: fullLoc, text: displayName })
    );
    if (parentDir) {
      titleLine.appendChild(el("span", {
        className: isDuplicateName ? "pill pill-amber mono" : "pill pill-slate mono",
        title: fullLoc,
        text: parentDir,
      }));
    }
    if (isActive) {
      titleLine.appendChild(el("span", { className: "pill pill-dark", text: "ACTIVE" }));
    }
    titleLine.appendChild(el("span", {
      className: getStatusPillClass(cacheState),
      title: statusTitle,
      text: statusLabel,
    }));

    const metaParts = [];
    if (branchText) metaParts.push(el("span", { className: "mono", text: `branch: ${branchText}` }));
    if (commitShaText) metaParts.push(el("span", { className: "mono", text: `sha: ${commitShaText}` }));
    metaParts.push(el("span", { text: `checked: ${cacheDateText}` }));
    metaParts.push(el("span", { className: "mono", text: `size: ${sizeText}` }));
    if (langsText) metaParts.push(el("span", { text: langsText }));
    if (lastError) metaParts.push(el("span", { className: "pill pill-rose", title: lastError, text: trunc(lastError, 48) }));

    const renameControls = workspaceState.renamingSlug === proj.slug
      ? el("form", {
          className: "project-card-rename-form",
          onClick: (ev) => ev.stopPropagation(),
          onSubmit: async (ev) => {
            ev.preventDefault();
            ev.stopPropagation();
            const input = ev.target.querySelector("input");
            const res = await renameWorkspaceProject(proj.slug, input ? input.value : "");
            if (res.ok) {
              workspaceState.renamingSlug = "";
              renderProjectRepertoireModal();
            }
          },
        },
        el("input", {
          type: "text",
          className: "project-card-rename-input",
          value: displayName,
          maxlength: "80",
          "aria-label": `New display name for ${displayName}`,
        }),
        el("button", { type: "submit", className: "btn btn-sm btn-active", text: "Save" }),
        el("button", {
          type: "button",
          className: "btn btn-sm",
          text: "Cancel",
          onClick: (ev) => {
            ev.stopPropagation();
            workspaceState.renamingSlug = "";
            renderProjectRepertoireModal();
          },
        })
      )
      : null;

    const menuItems = [
      el("button", {
        type: "button",
        className: "repertoire-overflow-item",
        role: "menuitem",
        text: "Rename",
        onClick: (ev) => {
          ev.stopPropagation();
          workspaceState.renamingSlug = workspaceState.renamingSlug === proj.slug ? "" : proj.slug;
          renderProjectRepertoireModal();
        },
      }),
      el("button", {
        type: "button",
        className: "repertoire-overflow-item",
        role: "menuitem",
        text: "Rebuild",
        onClick: (ev) => {
          ev.stopPropagation();
          const picker = document.getElementById("project-picker-dialog");
          if (picker && picker.open) picker.close();
          void loadWorkspaceProject(proj.repo_path, true);
        },
      }),
      el("button", {
        type: "button",
        className: "repertoire-overflow-item",
        role: "menuitem",
        text: "Remove from list",
        title: "Unregister from list while keeping cached artifacts and repository files intact",
        onClick: (ev) => {
          ev.stopPropagation();
          void removeWorkspaceProjectFromList(proj.slug, displayName, false);
        },
      }),
      el("button", {
        type: "button",
        className: "repertoire-overflow-item is-danger",
        role: "menuitem",
        text: "Remove list & cache",
        title: "Unregister from list and delete derived cache only (never deletes repository files on disk)",
        onClick: (ev) => {
          ev.stopPropagation();
          const confirmed = window.confirm(
            `Remove '${displayName}' from list and delete derived cache? Your Git repository files at ${fullLoc} will NOT be deleted.`
          );
          if (!confirmed) return;
          void removeWorkspaceProjectFromList(proj.slug, displayName, true);
        },
      }),
    ];

    const overflowMenu = el("details", { className: "repertoire-overflow" },
      el("summary", {
        className: "btn btn-sm repertoire-overflow-trigger",
        "aria-label": `More actions for ${displayName}`,
        text: "⋯",
      }),
      el("div", { className: "repertoire-overflow-menu", role: "menu" }, ...menuItems)
    );

    return el(
      "div",
      {
        className: `repertoire-row${isActive ? " is-active" : ""}`,
        role: "listitem",
        title: fullLoc,
        "data-slug": String(proj.slug || ""),
        "data-cache-state": cacheState,
      },
      el("div", { className: "repertoire-row-main" },
        titleLine,
        renameControls,
        el("div", { className: "repertoire-row-meta" }, ...metaParts)
      ),
      el("div", { className: "repertoire-row-controls" },
        el("button", {
          type: "button",
          className: "btn btn-sm btn-active",
          text: "Open",
          onClick: (ev) => {
            ev.stopPropagation();
            const picker = document.getElementById("project-picker-dialog");
            if (picker && picker.open) picker.close();
            void loadWorkspaceProject(proj.repo_path, false);
          },
        }),
        overflowMenu
      )
    );
  }

  function renderProjectRepertoireModal() {
    const continueList = document.getElementById("repertoire-continue-list");
    const continueEmpty = document.getElementById("repertoire-continue-empty");
    const continueCount = document.getElementById("repertoire-continue-count");
    const discoveredSummary = document.getElementById("repertoire-discovered-summary");
    const discoveredList = document.getElementById("repertoire-discovered-list");
    const discoveredEmpty = document.getElementById("repertoire-discovered-empty");
    const remoteList = document.getElementById("repertoire-remote-list");
    const remoteEmpty = document.getElementById("repertoire-remote-empty");
    const remoteCount = document.getElementById("repertoire-remote-count");
    const emptyEl = document.getElementById("project-card-empty");
    const summaryEl = document.getElementById("project-repertoire-summary");
    const rootsEl = document.getElementById("workspace-roots-list");
    if (!continueList || !discoveredList || !remoteList) return;

    const allProjects = Array.isArray(workspaceState.projects) ? workspaceState.projects : [];
    const total = allProjects.length;
    const cachedCount = allProjects.filter((p) => {
      const st = resolveProjectCacheState(p);
      return p.is_cached === true || st === "ready" || st === "updating" || st === "stale";
    }).length;
    if (summaryEl) {
      summaryEl.textContent = `${total} total · ${cachedCount} cached`;
    }

    if (rootsEl) {
      clear(rootsEl);
      const roots = Array.isArray(workspaceState.workspaceRoots) ? workspaceState.workspaceRoots : [];
      for (const rootPath of roots) {
        rootsEl.appendChild(el("span", { className: "pill pill-slate mono", title: rootPath, text: `Folder: ${rootPath}` }));
      }
    }

    const nameCounts = new Map();
    for (const p of allProjects) {
      const key = String(p.display_name || p.repo_name || p.slug || "").toLowerCase();
      nameCounts.set(key, (nameCounts.get(key) || 0) + 1);
    }

    const query = String(workspaceState.repertoireSearch || "").trim().toLowerCase();
    const filtered = allProjects.filter((proj) => {
      if (!query) return true;
      const parentDir = getProjectParentDir(proj);
      const hay = `${proj.display_name || ""} ${proj.repo_name || ""} ${parentDir} ${proj.repo_path || ""} ${proj.full_path || ""} ${proj.source_url || ""} ${proj.remote_url || ""} ${proj.slug || ""}`.toLowerCase();
      return hay.includes(query);
    });

    const sorted = sortRepertoireProjects(filtered, workspaceState.repertoireSort || "recent");
    const continueItems = [];
    const discoveredItems = [];
    const remoteItems = [];

    for (const proj of sorted) {
      const isRemote = proj.source_kind === "remote" || proj.section === "remote";
      const cacheState = resolveProjectCacheState(proj);
      const isCached = Boolean(
        proj.is_cached === true || cacheState === "ready" || cacheState === "updating" || cacheState === "stale"
      );
      if (isRemote) {
        remoteItems.push(proj);
      } else if (proj.section === "continue" || isCached || Boolean(proj.last_opened_at || proj.last_accessed_at)) {
        continueItems.push(proj);
      } else {
        discoveredItems.push(proj);
      }
    }

    clear(continueList);
    clear(discoveredList);
    clear(remoteList);

    for (const proj of continueItems) continueList.appendChild(buildRepertoireRow(proj, nameCounts));
    for (const proj of discoveredItems) discoveredList.appendChild(buildRepertoireRow(proj, nameCounts));
    for (const proj of remoteItems) remoteList.appendChild(buildRepertoireRow(proj, nameCounts));

    if (continueCount) continueCount.textContent = String(continueItems.length);
    if (continueEmpty) continueEmpty.hidden = continueItems.length > 0;
    if (discoveredSummary) discoveredSummary.textContent = `Discovered locally (${discoveredItems.length})`;
    if (discoveredEmpty) discoveredEmpty.hidden = discoveredItems.length > 0;
    if (remoteCount) remoteCount.textContent = String(remoteItems.length);
    if (remoteEmpty) remoteEmpty.hidden = remoteItems.length > 0;
    if (emptyEl) emptyEl.hidden = sorted.length > 0;
  }

  function clearProjectPollTimer() {
    if (workspaceState.projectPollTimer !== null) {
      window.clearTimeout(workspaceState.projectPollTimer);
      workspaceState.projectPollTimer = null;
    }
  }

  function clearWorkspacePollTimer() {
    if (workspaceState.workspacePollTimer !== null) {
      window.clearTimeout(workspaceState.workspacePollTimer);
      workspaceState.workspacePollTimer = null;
    }
  }

  function pollWorkspaceRefresh(attempt) {
    clearWorkspacePollTimer();
    const tries = typeof attempt === "number" ? attempt : 0;
    if (tries >= 20) return;

    workspaceState.workspacePollTimer = window.setTimeout(async () => {
      workspaceState.workspacePollTimer = null;
      try {
        const resp = await fetch("/api/projects", { headers: { Accept: "application/json" } });
        if (!resp.ok) return;
        const data = await resp.json();
        if (!data || !Array.isArray(data.projects)) return;
        workspaceState.projects = data.projects.slice();
        workspaceState.workspaceRoots = Array.isArray(data.workspace_roots)
          ? data.workspace_roots.slice()
          : [];
        renderProjectSelect();
        if (data.refreshing === true) {
          pollWorkspaceRefresh(tries + 1);
        } else if (!workspaceState.loading && workspaceState.activeRepoPath) {
          const pill = document.getElementById("project-status-pill");
          if (pill && pill.textContent === "Scanning for new repos...") {
            setProjectStatus("Repertoire updated", "ok");
          }
        }
      } catch (_err) {
        return;
      }
    }, 1500);
  }

  function pollProjectRefreshStatus(slug, targetPath, label, initialFp, initialUpdatedAt, attempt) {
    clearProjectPollTimer();
    const tries = typeof attempt === "number" ? attempt : 0;
    if (!slug || tries >= 40) return;

    workspaceState.projectPollTimer = window.setTimeout(async () => {
      workspaceState.projectPollTimer = null;
      if (workspaceState.activeSlug !== slug) return;
      try {
        const resp = await fetch(`/api/projects/${encodeURIComponent(slug)}/status`, {
          headers: { Accept: "application/json" },
        });
        if (!resp.ok) return;
        const status = await resp.json();
        if (!status || workspaceState.activeSlug !== slug) return;
        if (status.refreshing === true) {
          pollProjectRefreshStatus(slug, targetPath, label, initialFp, initialUpdatedAt, tries + 1);
          return;
        }
        if (status.error) {
          setProjectStatus(`${label} (cached)`, "ok");
          return;
        }
        const changed =
          String(status.branch_tips_fingerprint || "") !== String(initialFp || "") ||
          String(status.updated_at || "") !== String(initialUpdatedAt || "");
        if (changed) {
          const updated = await loadWorkspaceProject(targetPath, false, {
            silent: true,
            backgroundRefresh: false,
          });
          if (updated && workspaceState.activeSlug === slug) {
            setProjectStatus(`${label} updated`, "ok");
            announce(`Background refresh updated ${label}`);
          }
        } else {
          setProjectStatus(`${label} ready`, "ok");
        }
      } catch (_err) {
        setProjectStatus(`${label} (cached)`, "ok");
      }
    }, 1500);
  }

  async function refreshWorkspaceProjects(forceScan) {
    try {
      const endpoint = forceScan ? "/api/projects?refresh=1" : "/api/projects";
      const resp = await fetch(endpoint, { headers: { Accept: "application/json" } });
      if (!resp.ok) return false;
      const data = await resp.json();
      if (!data || !Array.isArray(data.projects)) return false;
      workspaceState.projects = data.projects.slice();
      workspaceState.workspaceRoots = Array.isArray(data.workspace_roots) ? data.workspace_roots.slice() : [];
      renderProjectSelect();
      if (data.refreshing === true) {
        pollWorkspaceRefresh(0);
      }
      return true;
    } catch (_err) {
      return false;
    }
  }

  async function addWorkspaceFolder(dirPath) {
    const cleaned = String(dirPath || "").trim();
    if (!cleaned) return { ok: false, error: "Please enter a local directory path." };
    try {
      const resp = await fetch("/api/workspaces/add", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ dir_path: cleaned }),
      });
      const body = await resp.json().catch(() => null);
      if (!resp.ok || !body) {
        return { ok: false, error: (body && body.error) ? String(body.error) : `Failed (HTTP ${resp.status})` };
      }
      if (Array.isArray(body.projects)) workspaceState.projects = body.projects.slice();
      if (Array.isArray(body.workspace_roots)) workspaceState.workspaceRoots = body.workspace_roots.slice();
      renderProjectSelect();
      announce(`Tracked workspace folder ${cleaned}`);
      return { ok: true, error: "" };
    } catch (err) {
      return { ok: false, error: err && err.message ? String(err.message) : "Network error" };
    }
  }

  function installDialogLightDismissFallback(dialog) {
    if (!dialog || ("closedBy" in HTMLDialogElement.prototype)) return;
    const isOutside = (ev) => {
      const r = dialog.getBoundingClientRect();
      return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom;
    };
    let pressedOutside = false;
    dialog.addEventListener("pointerdown", (ev) => { pressedOutside = isOutside(ev); });
    dialog.addEventListener("pointerup", (ev) => {
      if (pressedOutside && isOutside(ev)) dialog.close();
    });
  }

  function upsertProjectMetadata(meta) {
    if (!meta || !meta.repo_path) return;
    const idx = workspaceState.projects.findIndex(
      (p) => p.repo_path === meta.repo_path || (meta.slug && p.slug === meta.slug)
    );
    if (idx >= 0) {
      workspaceState.projects[idx] = Object.assign({}, workspaceState.projects[idx], meta);
    } else {
      workspaceState.projects.push(meta);
    }
  }

  async function loadWorkspaceProject(repoPath, forceRebuild, options) {
    const targetPath = String(repoPath || "").trim();
    if (!targetPath) return false;
    const opts = options && typeof options === "object" ? options : {};
    const silent = Boolean(opts.silent);
    const backgroundRefresh = opts.backgroundRefresh !== false;

    const matchedProj = workspaceState.projects.find((p) => p.repo_path === targetPath);
    const isCachedFastPath = !forceRebuild && Boolean(matchedProj && matchedProj.status === "cached");
    const displayLabel = matchedProj && matchedProj.repo_name
      ? String(matchedProj.repo_name)
      : targetPath.replace(/[/\\]+$/, "").split(/[/\\]/).pop() || targetPath;
    const isRemote = /^(?:https?|ssh):\/\//i.test(targetPath) || /^[^\s@]+@[^\s:]+:/.test(targetPath);
    const buildSlug = matchedProj && matchedProj.slug ? String(matchedProj.slug) : workspaceState.activeSlug;
    let controller = null;

    if (!silent) {
      clearProjectPollTimer();
      stopProgressPolling();
      setProjectControlsBusy(true);
      controller = typeof AbortController === "function" ? new AbortController() : null;
      workspaceState.activeAbortController = controller;
      workspaceState.activeBuildSlug = buildSlug;
      if (isCachedFastPath) {
        setProjectStatus("Loading cached...", "loading");
      } else if (forceRebuild && commits.length > 0) {
        resetMonotonicProgress(buildSlug || displayLabel);
        setProjectStatus("Rebuilding...", "loading");
        showStagedBanner(`Rebuilding ${displayLabel}...`);
        startProgressPolling(buildSlug);
      } else {
        setProjectStatus(forceRebuild ? "Rebuilding..." : (isRemote ? "Cloning..." : "Loading..."), "loading");
        const prevProjLabel = workspaceState.activeSlug || (payload && payload.repo_name) || "";
        showLoadingOverlay(
          forceRebuild
            ? `Rebuilding ${displayLabel}...`
            : (isRemote ? `Cloning & analyzing ${displayLabel}...` : `Loading ${displayLabel}...`),
          isRemote
            ? "Checking remote refs via ls-remote, using a self-cleaning ephemeral bare clone (or GitHub API fallback), and building the 5-axis Atlas."
            : "Walking Git branches, parsing AST snapshots, and computing 5-axis metrics. First load caches automatically.",
          true,
          prevProjLabel,
          displayLabel
        );
        startProgressPolling(buildSlug);
      }
      announce(forceRebuild ? `Rebuilding ${targetPath}` : `Loading ${targetPath}`);
    }

    try {
      const fetchOpts = {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({
          repo_path: targetPath,
          force_rebuild: Boolean(forceRebuild),
          background_refresh: backgroundRefresh,
        }),
      };
      if (controller) fetchOpts.signal = controller.signal;
      const resp = await fetch("/api/projects/load", fetchOpts);
      let body = null;
      try {
        body = await resp.json();
      } catch (_parseErr) {
        body = null;
      }
      if (resp.status === 409 && body && body.cancelled) {
        if (!silent) {
          setProjectStatus("Analysis cancelled", "ok");
          announce("Analysis cancelled");
        }
        return false;
      }
      if (!resp.ok || !body) {
        const errMsg = (body && body.error) ? String(body.error) : `Load failed (HTTP ${resp.status})`;
        if (!silent) {
          setProjectStatus(errMsg, "error");
          announce(errMsg);
        }
        return false;
      }

      const nextPayload = body.payload && typeof body.payload === "object" ? body.payload : body;
      const meta = body.metadata || body.project || null;
      if (meta && typeof meta === "object") {
        upsertProjectMetadata(meta);
        workspaceState.activeSlug = String(meta.slug || workspaceState.activeSlug);
        workspaceState.activeRepoPath = String(meta.repo_path || targetPath);
      } else {
        workspaceState.activeRepoPath = targetPath;
        const matched = workspaceState.projects.find((p) => p.repo_path === targetPath);
        if (matched) {
          matched.status = "cached";
          workspaceState.activeSlug = String(matched.slug || workspaceState.activeSlug);
        }
      }

      const metaForBadge = meta && typeof meta === "object"
        ? Object.assign({}, meta, typeof body.cache_hit === "boolean" ? { cache_hit: body.cache_hit } : {})
        : (typeof body.cache_hit === "boolean" ? { cache_hit: body.cache_hit } : null);
      workspaceState.lastLoadMeta = metaForBadge;

      renderProjectSelect();
      hydratePayload(nextPayload);
      renderSnapshotAgeBadge(metaForBadge, nextPayload);
      hideLoadingOverlay();
      hideStagedBanner();
      const label = String(nextPayload.repo_name || workspaceState.activeSlug || targetPath);
      const isProvisional = Boolean(nextPayload.provisional_metrics === true);
      if ((body.refreshing === true || isProvisional) && workspaceState.activeSlug) {
        setProjectStatus(isProvisional ? "Backfilling history..." : "Updating in background...", "loading");
        renderBackfillStatusStrip(body, nextPayload);
        startProgressPolling(workspaceState.activeSlug);
      } else if (!silent) {
        setProjectStatus(`${label} ready`, "ok");
      }
      if (!silent) announce(`Loaded project ${label}`);
      return true;
    } catch (err) {
      if (err && err.name === "AbortError") {
        if (!silent) {
          setProjectStatus("Analysis cancelled", "ok");
          announce("Analysis cancelled");
        }
        return false;
      }
      const msg = err && err.message ? String(err.message) : "Network error loading repository";
      if (!silent) {
        setProjectStatus(msg, "error");
        announce(msg);
      }
      return false;
    } finally {
      if (!silent) {
        if (!workspaceState.provisionalMetrics) {
          stopProgressPolling();
        }
        if (workspaceState.activeAbortController === controller) {
          workspaceState.activeAbortController = null;
        }
        workspaceState.activeBuildSlug = "";
        hideLoadingOverlay();
        hideStagedBanner();
        setProjectControlsBusy(false);
      }
    }
  }

  async function exportWorkspaceProjectHtml() {
    const slug = workspaceState.activeSlug;
    if (!slug) {
      setProjectStatus("Load a project first", "error");
      return;
    }
    setProjectControlsBusy(true);
    setProjectStatus("Exporting HTML...", "loading");
    showLoadingOverlay(
      "Exporting offline atlas.html...",
      "Bundling self-contained 5-axis HTML artifact into project cache..."
    );
    try {
      const resp = await fetch(`/api/projects/${encodeURIComponent(slug)}/export`, {
        method: "POST",
        headers: { Accept: "application/json" },
      });
      let body = null;
      try {
        body = await resp.json();
      } catch (_parseErr) {
        body = null;
      }
      if (!resp.ok || !body) {
        const errMsg = (body && body.error) ? String(body.error) : `Export failed (HTTP ${resp.status})`;
        setProjectStatus(errMsg, "error");
        announce(errMsg);
        return;
      }
      const savedPath = String(body.output_path || body.path || body.html_path || "atlas.html");
      setProjectStatus(`Saved: ${savedPath}`, "ok");
      announce(`Exported offline HTML to ${savedPath}`);
    } catch (err) {
      const msg = err && err.message ? String(err.message) : "Export network error";
      setProjectStatus(msg, "error");
      announce(msg);
    } finally {
      hideLoadingOverlay();
      setProjectControlsBusy(false);
    }
  }

  function bindWorkspaceControls() {
    if (workspaceControlsBound) return;
    workspaceControlsBound = true;

    const projSel = document.getElementById("project-select");
    const openProjectsBtn = document.getElementById("btn-open-projects");
    const pickerDialog = document.getElementById("project-picker-dialog");
    const rescanBtn = document.getElementById("btn-rescan-projects");
    const repAddForm = document.getElementById("repertoire-add-form");
    const repAddInput = document.getElementById("repertoire-add-input");
    const repAddErr = document.getElementById("repertoire-add-error");
    const repGitForm = document.getElementById("repertoire-git-form");
    const repGitInput = document.getElementById("repertoire-git-input");
    const repGitErr = document.getElementById("repertoire-git-error");
    const repWsForm = document.getElementById("repertoire-workspace-form");
    const repWsInput = document.getElementById("repertoire-workspace-input");
    const repWsErr = document.getElementById("repertoire-workspace-error");
    const repSearch = document.getElementById("project-card-search");
    const repSort = document.getElementById("project-sort-select");
    const addBtn = document.getElementById("btn-add-repo");
    const rebuildBtn = document.getElementById("btn-rebuild-project");
    const dialog = document.getElementById("repo-path-dialog");
    const form = document.getElementById("repo-path-form");
    const input = document.getElementById("repo-path-input");
    const errNode = document.getElementById("repo-path-error");
    const cancelBtn = document.getElementById("btn-repo-path-cancel");

    if (openProjectsBtn && pickerDialog) {
      openProjectsBtn.addEventListener("click", () => {
        if (repAddErr) {
          repAddErr.textContent = "";
          repAddErr.hidden = true;
        }
        renderProjectRepertoireModal();
        if (!pickerDialog.open) pickerDialog.showModal();
        if (repSearch) repSearch.focus();
      });
    }
    if (rescanBtn) {
      rescanBtn.addEventListener("click", () => {
        void refreshWorkspaceProjects(true);
      });
    }
    if (repSearch) {
      repSearch.addEventListener("input", () => {
        workspaceState.repertoireSearch = repSearch.value;
        renderProjectRepertoireModal();
      });
    }
    if (repSort) {
      repSort.addEventListener("change", () => {
        workspaceState.repertoireSort = repSort.value || "recent";
        renderProjectRepertoireModal();
      });
    }
    if (repAddForm && repAddInput && repAddErr) {
      repAddInput.addEventListener("input", () => {
        const raw = repAddInput.value;
        if (!raw.trim()) {
          repAddErr.textContent = "";
          repAddErr.hidden = true;
          return;
        }
        const check = validateRepoInput(raw);
        if (!check.ok || check.kind !== "local") {
          repAddErr.textContent = check.ok ? "Enter a local filesystem path here." : check.error;
          repAddErr.hidden = false;
        } else {
          repAddErr.textContent = "";
          repAddErr.hidden = true;
        }
      });
      repAddForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const check = validateRepoInput(repAddInput.value);
        if (!check.ok || check.kind !== "local") {
          repAddErr.textContent = check.ok ? "Enter a local filesystem path here." : check.error;
          repAddErr.hidden = false;
          return;
        }
        repAddErr.textContent = "";
        repAddErr.hidden = true;
        if (pickerDialog && pickerDialog.open) pickerDialog.close();
        const ok = await loadWorkspaceProject(check.value, false);
        if (ok) {
          repAddInput.value = "";
        } else if (pickerDialog) {
          const pill = document.getElementById("project-status-pill");
          repAddErr.textContent = (pill && pill.textContent) || "Failed to load local repository.";
          repAddErr.hidden = false;
          if (!pickerDialog.open) pickerDialog.showModal();
        }
      });
    }
    if (repGitForm && repGitInput && repGitErr) {
      repGitInput.addEventListener("input", () => {
        const raw = repGitInput.value;
        if (!raw.trim()) {
          repGitErr.textContent = "";
          repGitErr.hidden = true;
          return;
        }
        const check = validateRepoInput(raw);
        if (!check.ok || check.kind !== "remote") {
          repGitErr.textContent = check.ok ? "Enter a valid Git URL (HTTPS, SSH, or git@)." : check.error;
          repGitErr.hidden = false;
        } else {
          repGitErr.textContent = "";
          repGitErr.hidden = true;
        }
      });
      repGitForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const check = validateRepoInput(repGitInput.value);
        if (!check.ok || check.kind !== "remote") {
          repGitErr.textContent = check.ok ? "Enter a valid Git URL (HTTPS, SSH, or git@)." : check.error;
          repGitErr.hidden = false;
          return;
        }
        repGitErr.textContent = "";
        repGitErr.hidden = true;
        if (pickerDialog && pickerDialog.open) pickerDialog.close();
        const ok = await loadWorkspaceProject(check.value, false);
        if (ok) {
          repGitInput.value = "";
        } else if (pickerDialog) {
          const pill = document.getElementById("project-status-pill");
          repGitErr.textContent = (pill && pill.textContent) || "Failed to load remote repository.";
          repGitErr.hidden = false;
          if (!pickerDialog.open) pickerDialog.showModal();
        }
      });
    }
    if (repWsForm && repWsInput) {
      const wsErrTarget = repWsErr || repAddErr;
      repWsInput.addEventListener("input", () => {
        if (!wsErrTarget) return;
        const raw = repWsInput.value;
        if (!raw.trim()) {
          wsErrTarget.textContent = "";
          wsErrTarget.hidden = true;
          return;
        }
        const check = validateRepoInput(raw);
        if (!check.ok || check.kind !== "local") {
          wsErrTarget.textContent = check.ok ? "Enter a local folder path to track." : check.error;
          wsErrTarget.hidden = false;
        } else {
          wsErrTarget.textContent = "";
          wsErrTarget.hidden = true;
        }
      });
      repWsForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (wsErrTarget) {
          wsErrTarget.textContent = "";
          wsErrTarget.hidden = true;
        }
        const check = validateRepoInput(repWsInput.value);
        if (!check.ok || check.kind !== "local") {
          if (wsErrTarget) {
            wsErrTarget.textContent = check.ok ? "Enter a local folder path to track." : check.error;
            wsErrTarget.hidden = false;
          }
          return;
        }
        const result = await addWorkspaceFolder(check.value);
        if (result.ok) {
          repWsInput.value = "";
        } else if (wsErrTarget) {
          wsErrTarget.textContent = result.error;
          wsErrTarget.hidden = false;
        }
      });
    }
    installDialogLightDismissFallback(pickerDialog);
    installDialogLightDismissFallback(dialog);

    if (projSel) {
      projSel.addEventListener("change", () => {
        if (projSel.value) void loadWorkspaceProject(projSel.value, false);
      });
    }
    if (rebuildBtn) {
      rebuildBtn.addEventListener("click", () => {
        if (workspaceState.activeRepoPath) void loadWorkspaceProject(workspaceState.activeRepoPath, true);
      });
    }
    if (addBtn && dialog && input && errNode) {
      addBtn.addEventListener("click", () => {
        errNode.textContent = "";
        errNode.hidden = true;
        input.value = "";
        if (!dialog.open) dialog.showModal();
        input.focus();
      });
    }
    if (cancelBtn && dialog) {
      cancelBtn.addEventListener("click", () => dialog.close());
    }
    if (dialog && !("closedBy" in HTMLDialogElement.prototype)) {
      dialog.addEventListener("click", (event) => {
        if (event.target !== dialog) return;
        const rect = dialog.getBoundingClientRect();
        const inside = rect.top <= event.clientY && event.clientY <= rect.top + rect.height &&
                       rect.left <= event.clientX && event.clientX <= rect.left + rect.width;
        if (!inside) dialog.close();
      });
    }
    if (form && input && errNode && dialog) {
      input.addEventListener("input", () => {
        const raw = input.value;
        if (!raw.trim()) {
          errNode.textContent = "";
          errNode.hidden = true;
          return;
        }
        const check = validateRepoInput(raw);
        if (!check.ok) {
          errNode.textContent = check.error;
          errNode.hidden = false;
        } else {
          errNode.textContent = "";
          errNode.hidden = true;
        }
      });
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const check = validateRepoInput(input.value);
        if (!check.ok) {
          errNode.textContent = check.error;
          errNode.hidden = false;
          return;
        }
        errNode.textContent = "";
        errNode.hidden = true;
        const ok = await loadWorkspaceProject(check.value, false);
        if (ok) {
          dialog.close();
        } else {
          const pill = document.getElementById("project-status-pill");
          errNode.textContent = (pill && pill.textContent) || "Failed to load repository.";
          errNode.hidden = false;
        }
      });
    }
  }

  async function initWorkspaceServerMode() {
    // Stay strictly in offline static mode when opened from disk.
    if (window.location.protocol === "file:") return;

    if (commits.length === 0) {
      showLoadingOverlay(
        "Connecting to ATL Workspace...",
        "Discovering local Git repositories..."
      );
    }

    let data = null;
    try {
      const resp = await fetch("/api/projects", { headers: { Accept: "application/json" } });
      if (!resp.ok) {
        hideLoadingOverlay();
        return;
      }
      data = await resp.json();
    } catch (_err) {
      hideLoadingOverlay();
      return;
    }

    if (!data || !Array.isArray(data.projects)) {
      hideLoadingOverlay();
      return;
    }

    workspaceState.serverMode = true;
    workspaceState.projects = data.projects.slice();
    workspaceState.workspaceRoots = Array.isArray(data.workspace_roots) ? data.workspace_roots.slice() : [];
    workspaceState.defaultRepo = String(data.default_repo || payload.default_repo || "");

    const controls = document.getElementById("project-controls");
    if (controls) controls.hidden = false;
    const htmlExportBtn = document.getElementById("btn-export-offline-html");
    if (htmlExportBtn) htmlExportBtn.hidden = false;
    bindWorkspaceControls();

    const matchingInitial = workspaceState.projects.find(
      (p) => (repoRoot && p.repo_path === repoRoot) || (workspaceState.defaultRepo && (p.repo_path === workspaceState.defaultRepo || p.slug === workspaceState.defaultRepo))
    ) || workspaceState.projects[0] || null;

    if (matchingInitial) {
      workspaceState.activeSlug = String(matchingInitial.slug || "");
      workspaceState.activeRepoPath = String(matchingInitial.repo_path || "");
    }
    renderProjectSelect();

    // Auto-load default repository when the server shell starts with an empty payload.
    if (commits.length === 0 && matchingInitial && matchingInitial.repo_path) {
      if (matchingInitial.status === "cached") {
        hideLoadingOverlay();
      }
      await loadWorkspaceProject(matchingInitial.repo_path, false);
    } else {
      hideLoadingOverlay();
    }

    if (data.refreshing === true) {
      if (!workspaceState.loading && !workspaceState.projectPollTimer) {
        setProjectStatus("Scanning for new repos...", "loading");
      }
      pollWorkspaceRefresh(0);
    }
  }

  // ── Wave 20a: Investigate Workbench (N7 Query & Table, N8 Comparator) ───────
  const SAVED_QUERIES_KEY = "atl_saved_queries_v1";
  const QUERY_FIELDS = [
    "context",
    "layer",
    "name",
    "loc",
    "complexity_max",
    "complexity_sum",
    "churn",
    "recent_churn_20",
    "docstring_coverage",
    "mapped_tests_count",
    "dependents_count",
    "dependencies_count",
    "age_commits",
    "commits_since_last_touch",
    "quality_state",
    "is_generated",
  ];
  const QUERY_OPS = ["=", "!=", ">=", "<=", ">", "<", "contains", "is_present", "is_absent"];
  const QUERY_NUMERIC_FIELDS = new Set([
    "loc",
    "complexity_max",
    "complexity_sum",
    "churn",
    "recent_churn_20",
    "docstring_coverage",
    "mapped_tests_count",
    "dependents_count",
    "dependencies_count",
    "age_commits",
    "commits_since_last_touch",
  ]);

  function evaluateDeterministicQuery(commit, querySpec) {
    const supportedFields = new Set([
      "context",
      "layer",
      "name",
      "loc",
      "complexity_max",
      "complexity_sum",
      "churn",
      "recent_churn_20",
      "docstring_coverage",
      "mapped_tests_count",
      "dependents_count",
      "dependencies_count",
      "age_commits",
      "commits_since_last_touch",
      "quality_state",
      "is_generated",
    ]);
    const supportedOps = new Set(["=", "!=", ">=", "<=", ">", "<", "contains", "is_present", "is_absent"]);
    const numericFields = new Set([
      "loc",
      "complexity_max",
      "complexity_sum",
      "churn",
      "recent_churn_20",
      "docstring_coverage",
      "mapped_tests_count",
      "dependents_count",
      "dependencies_count",
      "age_commits",
      "commits_since_last_touch",
    ]);

    const spec = querySpec && typeof querySpec === "object" ? querySpec : {};
    const entityKind = ["module", "context", "class", "function"].includes(spec.entityKind)
      ? spec.entityKind
      : "module";
    const combinator = spec.combinator === "OR" ? "OR" : "AND";
    const clauses = Array.isArray(spec.clauses) ? spec.clauses : [];
    const safeCommit = commit && typeof commit === "object" ? commit : {};
    const edgesObj = safeCommit.edges && typeof safeCommit.edges === "object" ? safeCommit.edges : {};

    const churnState = typeof getCommitChurnState === "function"
      ? getCommitChurnState(safeCommit)
      : { available: false, reason: "Churn unavailable on snapshot." };

    const countEdges = (edgeList) => {
      const fanIn = new Map();
      const fanOut = new Map();
      for (const e of Array.isArray(edgeList) ? edgeList : []) {
        const s = e && (e.source || e[0]);
        const t = e && (e.target || e[1]);
        if (!s || !t) continue;
        fanOut.set(s, (fanOut.get(s) || 0) + 1);
        fanIn.set(t, (fanIn.get(t) || 0) + 1);
      }
      return { fanIn, fanOut };
    };

    const modCounts = countEdges(edgesObj.module_deps);
    const ctxCounts = countEdges(edgesObj.context_deps);
    const callCounts = countEdges(edgesObj.call_edges);

    const buildRowsForKind = () => {
      const out = [];
      if (entityKind === "context") {
        for (const c of safeCommit.contexts || []) {
          if (!c || !c.id) continue;
          out.push({
            id: c.id,
            entityKind: "context",
            name: c.name || c.id,
            context: c.id,
            layer: c.zone || null,
            loc: c.loc !== undefined ? c.loc : null,
            complexity_max: c.complexity_max !== undefined ? c.complexity_max : null,
            complexity_sum: c.complexity_sum !== undefined ? c.complexity_sum : null,
            churn: churnState.available && c.churn !== undefined ? c.churn : null,
            recent_churn_20: churnState.available && c.recent_churn_20 !== undefined ? c.recent_churn_20 : null,
            docstring_coverage: c.docstring_coverage !== undefined ? c.docstring_coverage : null,
            mapped_tests_count: c.mapped_tests_count !== undefined ? c.mapped_tests_count : null,
            dependents_count: ctxCounts.fanIn.get(c.id) || 0,
            dependencies_count: ctxCounts.fanOut.get(c.id) || 0,
            age_commits: c.age_commits !== undefined ? c.age_commits : null,
            commits_since_last_touch: c.commits_since_last_touch !== undefined ? c.commits_since_last_touch : null,
            quality_state: c.quality_state || null,
            is_generated: c.is_generated === true,
            _entity: { kind: "context", id: c.id, name: c.name || c.id, context: c.id, data: c },
          });
        }
      } else if (entityKind === "module") {
        for (const m of safeCommit.modules || []) {
          if (!m || !m.id) continue;
          const mappedTestsCount = Array.isArray(m.mapped_tests)
            ? m.mapped_tests.length
            : (m.mapped_tests_count !== undefined ? m.mapped_tests_count : null);
          const recentChurn = m.recent_churn_20 !== undefined
            ? m.recent_churn_20
            : (m.recent_churn !== undefined ? m.recent_churn : null);
          out.push({
            id: m.id,
            entityKind: "module",
            name: m.module_name || m.short_name || m.id,
            context: m.context || null,
            layer: m.layer || m.zone || null,
            loc: m.loc !== undefined ? m.loc : null,
            complexity_max: m.complexity_max !== undefined ? m.complexity_max : null,
            complexity_sum: m.complexity_sum !== undefined ? m.complexity_sum : null,
            churn: churnState.available && m.churn !== undefined ? m.churn : null,
            recent_churn_20: churnState.available && recentChurn !== null ? recentChurn : null,
            docstring_coverage: m.docstring_coverage !== undefined ? m.docstring_coverage : null,
            mapped_tests_count: mappedTestsCount,
            dependents_count: modCounts.fanIn.get(m.id) || 0,
            dependencies_count: modCounts.fanOut.get(m.id) || 0,
            age_commits: m.age_commits !== undefined ? m.age_commits : null,
            commits_since_last_touch: m.commits_since_last_touch !== undefined ? m.commits_since_last_touch : null,
            quality_state: m.quality_state || null,
            is_generated: m.is_generated === true,
            _entity: { kind: "module", id: m.id, name: m.short_name || m.module_name || m.id, module: m.id, context: m.context, data: m },
          });
        }
      } else if (entityKind === "class") {
        for (const m of safeCommit.modules || []) {
          for (const cls of (m && m.classes) || []) {
            if (!cls || !cls.id) continue;
            out.push({
              id: cls.id,
              entityKind: "class",
              name: cls.qualified_name || cls.name || cls.id,
              context: m.context || null,
              layer: m.layer || m.zone || null,
              loc: cls.loc !== undefined ? cls.loc : null,
              complexity_max: cls.complexity_max !== undefined ? cls.complexity_max : null,
              complexity_sum: cls.complexity_sum !== undefined ? cls.complexity_sum : null,
              churn: churnState.available && cls.churn !== undefined ? cls.churn : null,
              recent_churn_20: churnState.available && cls.recent_churn_20 !== undefined ? cls.recent_churn_20 : null,
              docstring_coverage: cls.has_docstring !== undefined ? (cls.has_docstring ? 1 : 0) : null,
              mapped_tests_count: null,
              dependents_count: callCounts.fanIn.get(cls.id) || 0,
              dependencies_count: callCounts.fanOut.get(cls.id) || 0,
              age_commits: cls.age_commits !== undefined ? cls.age_commits : null,
              commits_since_last_touch: cls.commits_since_last_touch !== undefined ? cls.commits_since_last_touch : null,
              quality_state: m.quality_state || null,
              is_generated: m.is_generated === true,
              _entity: { kind: "class", id: cls.id, name: cls.name || cls.id, module: m.id, context: m.context, data: cls },
            });
          }
        }
      } else if (entityKind === "function") {
        for (const m of safeCommit.modules || []) {
          for (const fn of (m && m.functions) || []) {
            if (!fn || !fn.id) continue;
            out.push({
              id: fn.id,
              entityKind: "function",
              name: fn.qualified_name || fn.name || fn.id,
              context: m.context || null,
              layer: m.layer || m.zone || null,
              loc: fn.loc !== undefined ? fn.loc : null,
              complexity_max: fn.complexity !== undefined ? fn.complexity : null,
              complexity_sum: fn.complexity !== undefined ? fn.complexity : null,
              churn: churnState.available && fn.churn !== undefined ? fn.churn : null,
              recent_churn_20: churnState.available && fn.recent_churn_20 !== undefined ? fn.recent_churn_20 : null,
              docstring_coverage: fn.has_docstring !== undefined ? (fn.has_docstring ? 1 : 0) : null,
              mapped_tests_count: null,
              dependents_count: callCounts.fanIn.get(fn.id) || 0,
              dependencies_count: callCounts.fanOut.get(fn.id) || 0,
              age_commits: fn.age_commits !== undefined ? fn.age_commits : null,
              commits_since_last_touch: fn.commits_since_last_touch !== undefined ? fn.commits_since_last_touch : null,
              quality_state: m.quality_state || null,
              is_generated: m.is_generated === true,
              _entity: { kind: "function", id: fn.id, name: fn.name || fn.id, module: m.id, context: m.context, data: fn },
            });
          }
        }
      }
      return out;
    };

    const allRows = buildRowsForKind();
    const missingMap = new Map();
    const recordMissing = (field, reason) => {
      if (!missingMap.has(field)) missingMap.set(field, reason);
    };

    const formatClauseText = (cl) => {
      const prefix = cl.negate ? "NOT " : "";
      if (cl.op === "is_present" || cl.op === "is_absent") {
        return `${prefix}${cl.field} ${cl.op}`;
      }
      return `${prefix}${cl.field} ${cl.op} ${cl.value}`;
    };

    const validClauses = [];
    for (const rawCl of clauses) {
      if (!rawCl || typeof rawCl !== "object") continue;
      const field = String(rawCl.field || "").trim();
      const op = String(rawCl.op || "").trim();
      const value = rawCl.value !== undefined && rawCl.value !== null ? String(rawCl.value) : "";
      const negate = Boolean(rawCl.negate);
      if (!supportedFields.has(field)) {
        recordMissing(field || "(empty)", `Unknown query field '${field}'.`);
        continue;
      }
      if (!supportedOps.has(op)) {
        recordMissing(field, `Unsupported operator '${op}' for field '${field}'.`);
        continue;
      }
      if ((field === "churn" || field === "recent_churn_20") && !churnState.available) {
        recordMissing(field, churnState.reason || `Field '${field}' is unavailable on this snapshot.`);
      }
      validClauses.push({ field, op, value, negate });
    }

    const conditionsText = validClauses.length
      ? validClauses.map(formatClauseText).join(` ${combinator} `)
      : "(all)";

    const isAbsentValue = (v) => v === null || v === undefined || (typeof v === "number" && !Number.isFinite(v)) || v === "";

    const evalClauseOnRow = (row, cl) => {
      const rawVal = row[cl.field];
      const absent = isAbsentValue(rawVal);

      if (cl.op === "is_present") {
        const res = !absent;
        return cl.negate ? !res : res;
      }
      if (cl.op === "is_absent") {
        const res = absent;
        return cl.negate ? !res : res;
      }
      if ((cl.field === "churn" || cl.field === "recent_churn_20") && !churnState.available) {
        return false;
      }
      if (absent) {
        recordMissing(cl.field, `Field '${cl.field}' is absent on one or more ${entityKind} records and was never coerced to 0.`);
        return false;
      }

      let matched = false;
      if (numericFields.has(cl.field) && [">=", "<=", ">", "<", "=", "!="].includes(cl.op)) {
        const left = Number(rawVal);
        const right = Number(cl.value);
        if (!Number.isFinite(left) || !Number.isFinite(right) || cl.value.trim() === "") {
          return false;
        }
        if (cl.op === "=") matched = left === right;
        else if (cl.op === "!=") matched = left !== right;
        else if (cl.op === ">=") matched = left >= right;
        else if (cl.op === "<=") matched = left <= right;
        else if (cl.op === ">") matched = left > right;
        else if (cl.op === "<") matched = left < right;
      } else if (cl.op === "contains") {
        matched = String(rawVal).toLowerCase().includes(cl.value.toLowerCase());
      } else if (cl.op === "=") {
        matched = String(rawVal).toLowerCase() === cl.value.trim().toLowerCase();
      } else if (cl.op === "!=") {
        matched = String(rawVal).toLowerCase() !== cl.value.trim().toLowerCase();
      } else if ([">=", "<=", ">", "<"].includes(cl.op)) {
        const left = Number(rawVal);
        const right = Number(cl.value);
        if (!Number.isFinite(left) || !Number.isFinite(right) || cl.value.trim() === "") {
          return false;
        }
        if (cl.op === ">=") matched = left >= right;
        else if (cl.op === "<=") matched = left <= right;
        else if (cl.op === ">") matched = left > right;
        else if (cl.op === "<") matched = left < right;
      }

      return cl.negate ? !matched : matched;
    };

    const matchedRows = clauses.length === 0
      ? allRows
      : allRows.filter((row) => {
          if (validClauses.length === 0) return false;
          if (combinator === "OR") {
            return validClauses.some((cl) => evalClauseOnRow(row, cl));
          }
          return validClauses.every((cl) => evalClauseOnRow(row, cl));
        });

    const missingFields = Array.from(missingMap.entries()).map(([field, reason]) => ({ field, reason }));
    return {
      rows: matchedRows,
      totalEvaluated: allRows.length,
      matchedCount: matchedRows.length,
      missingFields,
      conditionsText,
    };
  }

  function buildQueryCsv(result, meta) {
    const res = result && typeof result === "object" ? result : {};
    const m = meta && typeof meta === "object" ? meta : {};
    const rows = Array.isArray(res.rows) ? res.rows : [];
    const matched = res.matchedCount !== undefined ? res.matchedCount : rows.length;
    const total = res.totalEvaluated !== undefined ? res.totalEvaluated : rows.length;
    const conditions = res.conditionsText !== undefined ? String(res.conditionsText) : "(all)";

    const neutralizeAndQuote = (raw) => {
      if (raw === null || raw === undefined) return "";
      let str = String(raw);
      if (/^[=+\-@\t\r]/.test(str)) {
        str = "'" + str;
      }
      if (/[",\r\n]/.test(str)) {
        return '"' + str.replace(/"/g, '""') + '"';
      }
      return str;
    };

    const comments = [
      `# repo: ${m.repo || ""}`,
      `# branch: ${m.branch || ""}`,
      `# commit_sha: ${m.commit_sha || ""}`,
      `# commit_date: ${m.commit_date || ""}`,
      `# exported_at: ${m.exported_at || new Date().toISOString()}`,
      `# conditions: ${conditions}`,
      `# matched_of_total: ${matched} of ${total}`,
    ];

    const columns = [
      "id",
      "name",
      "context",
      "layer",
      "loc",
      "complexity_max",
      "complexity_sum",
      "churn",
      "recent_churn_20",
      "docstring_coverage",
      "mapped_tests_count",
      "dependents_count",
      "dependencies_count",
      "age_commits",
      "commits_since_last_touch",
      "quality_state",
      "is_generated",
    ];

    const lines = comments.slice();
    lines.push(columns.join(","));
    for (const row of rows) {
      lines.push(columns.map((col) => neutralizeAndQuote(row ? row[col] : "")).join(","));
    }
    return lines.join("\r\n");
  }

  function buildEntityComparisonModel(entityA, entityB, commitA, commitB) {
    const ABSENT_TEXT = "Absent / Not declared";
    const safeA = entityA && typeof entityA === "object" ? entityA : null;
    const safeB = entityB && typeof entityB === "object" ? entityB : null;
    const kindA = safeA ? String(safeA.kind || "") : "";
    const kindB = safeB ? String(safeB.kind || "") : "";
    const isCrossKind = Boolean(kindA && kindB && kindA !== kindB);

    const countDeps = (entity, commit) => {
      if (!entity || !commit || !commit.edges) return { depIn: null, depOut: null };
      const edges = entity.kind === "context"
        ? (commit.edges.context_deps || [])
        : entity.kind === "module"
          ? (commit.edges.module_deps || [])
          : (commit.edges.call_edges || []);
      let depIn = 0;
      let depOut = 0;
      for (const e of edges) {
        const s = e && (e.source || e[0]);
        const t = e && (e.target || e[1]);
        if (s === entity.id) depOut += 1;
        if (t === entity.id) depIn += 1;
      }
      return { depIn, depOut };
    };

    const depsA = countDeps(safeA, commitA);
    const depsB = countDeps(safeB, commitB);
    const dA = (safeA && safeA.data) || {};
    const dB = (safeB && safeB.data) || {};

    const toPct = (v) => {
      if (v === null || v === undefined || !Number.isFinite(Number(v))) return null;
      const num = Number(v);
      if (num > 0 && num <= 1) return Math.round(num * 100);
      return Math.round(num);
    };

    const isAbsent = (v) => v === null || v === undefined || v === "" || (typeof v === "number" && !Number.isFinite(v));

    const makeRow = (metric, unit, rawA, rawB, applicable, isNumeric) => {
      if (!applicable) {
        return {
          metric,
          unit,
          valA: "N/A",
          valB: "N/A",
          absentA: false,
          absentB: false,
          deltaText: "N/A",
          applicable: false,
        };
      }
      const absentA = isAbsent(rawA);
      const absentB = isAbsent(rawB);
      const valA = absentA ? ABSENT_TEXT : rawA;
      const valB = absentB ? ABSENT_TEXT : rawB;
      let deltaText = "—";
      if (isNumeric && !absentA && !absentB && Number.isFinite(Number(rawA)) && Number.isFinite(Number(rawB))) {
        const diff = Number(rawA) - Number(rawB);
        const sign = diff > 0 ? "+" : "";
        const rounded = Math.abs(diff - Math.round(diff)) > 1e-6 ? Number(diff.toFixed(2)) : Math.round(diff);
        deltaText = unit ? `${sign}${rounded} ${unit}` : `${sign}${rounded}`;
      }
      return { metric, unit, valA, valB, absentA, absentB, deltaText, applicable: true };
    };

    const bothCtx = kindA === "context" && kindB === "context";
    const bothMod = kindA === "module" && kindB === "module";
    const bothCtxOrMod = (kindA === "context" || kindA === "module") && (kindB === "context" || kindB === "module");

    const mappedTestsA = Array.isArray(dA.mapped_tests) ? dA.mapped_tests.length : (dA.mapped_tests_count !== undefined ? dA.mapped_tests_count : null);
    const mappedTestsB = Array.isArray(dB.mapped_tests) ? dB.mapped_tests.length : (dB.mapped_tests_count !== undefined ? dB.mapped_tests_count : null);

    const rows = [
      makeRow("Identity", "", safeA ? (safeA.name || safeA.id) : null, safeB ? (safeB.name || safeB.id) : null, true, false),
      makeRow("Kind", "", kindA || null, kindB || null, true, false),
      makeRow("Context", "", safeA ? (safeA.context || (kindA === "context" ? safeA.id : null)) : null, safeB ? (safeB.context || (kindB === "context" ? safeB.id : null)) : null, true, false),
      makeRow("Layer", "", dA.layer || dA.zone || null, dB.layer || dB.zone || null, bothMod, false),
      makeRow("Declared Responsibility", "", dA.responsibility || dA.description || null, dB.responsibility || dB.description || null, bothCtx, false),
      makeRow("LOC", "LOC", dA.loc !== undefined ? dA.loc : null, dB.loc !== undefined ? dB.loc : null, true, true),
      makeRow("Max CC", "CC", dA.complexity_max !== undefined ? dA.complexity_max : (dA.complexity !== undefined ? dA.complexity : null), dB.complexity_max !== undefined ? dB.complexity_max : (dB.complexity !== undefined ? dB.complexity : null), true, true),
      makeRow("Sum CC", "CC", dA.complexity_sum !== undefined ? dA.complexity_sum : (dA.complexity !== undefined ? dA.complexity : null), dB.complexity_sum !== undefined ? dB.complexity_sum : (dB.complexity !== undefined ? dB.complexity : null), true, true),
      makeRow("All-Time Churn", "commits", dA.churn !== undefined ? dA.churn : null, dB.churn !== undefined ? dB.churn : null, true, true),
      makeRow("Recent Churn (20c)", "commits", dA.recent_churn_20 !== undefined ? dA.recent_churn_20 : (dA.recent_churn !== undefined ? dA.recent_churn : null), dB.recent_churn_20 !== undefined ? dB.recent_churn_20 : (dB.recent_churn !== undefined ? dB.recent_churn : null), true, true),
      makeRow("Direct Dependents", "deps", depsA.depIn, depsB.depIn, true, true),
      makeRow("Direct Dependencies", "deps", depsA.depOut, depsB.depOut, true, true),
      makeRow("Mapped Tests", "tests", mappedTestsA, mappedTestsB, bothMod, true),
      makeRow("Doc Coverage", "%", toPct(dA.docstring_coverage), toPct(dB.docstring_coverage), bothCtxOrMod, true),
      makeRow("Line Coverage", "%", toPct(dA.line_coverage !== undefined ? dA.line_coverage : dA.coverage_percent), toPct(dB.line_coverage !== undefined ? dB.line_coverage : dB.coverage_percent), bothMod, true),
      makeRow("Quality State", "", dA.quality_state || null, dB.quality_state || null, bothMod, false),
      makeRow("Symbols", "symbols", dA.symbols_count !== undefined ? dA.symbols_count : (dA.symbols !== undefined ? dA.symbols : null), dB.symbols_count !== undefined ? dB.symbols_count : (dB.symbols !== undefined ? dB.symbols : null), bothCtxOrMod, true),
      makeRow("First Seen", "", dA.first_seen || dA.created_at || null, dB.first_seen || dB.created_at || null, true, false),
      makeRow("Last Touch", "", dA.last_touch || dA.last_changed_at || null, dB.last_touch || dB.last_changed_at || null, true, false),
    ];

    return {
      entityA: safeA ? safeA.id : "",
      entityB: safeB ? safeB.id : "",
      kindA,
      kindB,
      isCrossKind,
      rows,
    };
  }

  function buildComparisonMarkdown(model, meta) {
    const m = meta && typeof meta === "object" ? meta : {};
    const lines = [
      "# Entity Comparison",
      "",
      `- Repository: ${m.repo || ""}`,
      `- Branch: ${m.branch || ""}`,
      `- Commit SHA: ${m.commit_sha || ""}`,
      `- Exported at: ${m.exported_at || new Date().toISOString()}`,
      `- Entity A: ${model.entityA || "(none)"} (${model.kindA || "unknown"})`,
      `- Entity B: ${model.entityB || "(none)"} (${model.kindB || "unknown"})`,
      "",
      "| Metric | Entity A | Entity B | Delta |",
      "| :--- | :--- | :--- | :--- |",
    ];
    for (const row of model.rows || []) {
      const unitSuffix = row.unit && !row.absentA && row.applicable && typeof row.valA === "number" ? ` ${row.unit}` : "";
      const unitSuffixB = row.unit && !row.absentB && row.applicable && typeof row.valB === "number" ? ` ${row.unit}` : "";
      lines.push(`| ${row.metric} | ${row.valA}${unitSuffix} | ${row.valB}${unitSuffixB} | ${row.deltaText} |`);
    }
    return lines.join("\n") + "\n";
  }

  function buildComparisonJson(model, meta) {
    const m = meta && typeof meta === "object" ? meta : {};
    return JSON.stringify({
      provenance: {
        repo: m.repo || "",
        branch: m.branch || "",
        commit_sha: m.commit_sha || "",
        exported_at: m.exported_at || new Date().toISOString(),
      },
      comparison: model,
    }, null, 2);
  }

  function loadSavedQueries() {
    try {
      const raw = window.localStorage.getItem(SAVED_QUERIES_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed.filter((q) => q && typeof q.name === "string" && q.spec && typeof q.spec === "object") : [];
    } catch (_err) {
      return [];
    }
  }

  function saveSavedQueries(list) {
    try {
      window.localStorage.setItem(SAVED_QUERIES_KEY, JSON.stringify(list));
    } catch (_err) {
      // Ignore storage quota or disabled storage environments.
    }
  }

  function getActiveExportMeta() {
    const commit = getActiveCommit();
    return {
      repo: String(payload.repo_name || ""),
      branch: String(state.activeBranch || ""),
      commit_sha: commit ? String(commit.short_sha || (commit.sha ? String(commit.sha).slice(0, 7) : "")) : "",
      commit_date: commit ? String(commit.timestamp || commit.date || "") : "",
      exported_at: new Date().toISOString(),
    };
  }

  function renderEffectsInspectorSection(body, sel, commit, repoRoot) {
    if (!body || !sel || !commit) return;
    const data = sel.data || {};
    const tableVer = getEffectsTableVersion(commit);
    const visual = classifyEntityEffectsVisual(data, sel.kind);
    const section = el("div", { className: "insp-section" });
    section.appendChild(el("h4", {
      className: "insp-section-title",
      text: `Effects & Purity · Table v${tableVer}`,
    }));

    const makePurityBadge = (vis) => el("span", {
      className: `purity-badge ${vis.cssClass}`,
      text: `${vis.icon} ${vis.label}`,
    });

    if (sel.kind === "context") {
      const ctxEff = data.effects || (commit.effects_summary && commit.effects_summary.by_context && commit.effects_summary.by_context[sel.id]) || null;
      if (!ctxEff) {
        body.appendChild(el("div", {
          className: "insp-section insp-zero-line",
          text: `Effects: 0 collected · 0 analyzed (Table v${tableVer})`,
        }));
        return;
      }
      const aMod = Number(ctxEff.analyzed_modules ?? 0);
      const tMod = Number(ctxEff.total_modules ?? aMod);
      const aFn = Number(ctxEff.analyzed_functions ?? 0);
      const tFn = Number(ctxEff.total_functions ?? aFn);
      section.appendChild(el("div", { className: "pill-list" },
        makePurityBadge(visual),
        el("span", { className: "pill pill-slate mono", text: `Analyzed ${aMod}/${tMod} modules · ${aFn}/${tFn} functions · Table v${tableVer}` })
      ));
      const catCounts = ctxEff.category_counts || {};
      const catChips = [];
      for (const [cat, meta] of Object.entries(EFFECT_CATEGORY_META)) {
        const cnt = Number(catCounts[cat] || 0);
        if (cnt > 0) {
          catChips.push(el("span", { className: "effects-cat-chip", text: `${meta.icon} ${meta.label}: ${cnt}` }));
        }
      }
      if (catChips.length) {
        section.appendChild(el("div", { className: "pill-list" }, catChips));
      } else {
        section.appendChild(el("div", { className: "insp-meta", text: "○ Zero known effect calls collected in analyzed entities." }));
      }
      body.appendChild(section);
      return;
    }

    const modObj = sel.kind === "module"
      ? data
      : (commit.modules || []).find((m) => m.id === sel.module || m.module_name === sel.module) || null;
    const modEff = modObj && modObj.effects ? modObj.effects : null;
    const fallbackRepoPath = data.repo_path || (modObj && modObj.repo_path) || "";

    let effectsList = [];
    let unknownCalls = [];
    let boundaryPaths = [];
    if (sel.kind === "module") {
      effectsList = modEff && Array.isArray(modEff.module_effects) ? modEff.module_effects : [];
      if (modEff && modEff.by_function && typeof modEff.by_function === "object") {
        for (const fnInfo of Object.values(modEff.by_function)) {
          if (fnInfo && Array.isArray(fnInfo.unknown_calls)) {
            unknownCalls.push(...fnInfo.unknown_calls);
          }
          if (fnInfo && Array.isArray(fnInfo.boundary_paths)) {
            boundaryPaths.push(...fnInfo.boundary_paths);
          }
        }
      }
    } else {
      effectsList = Array.isArray(data.effects) ? data.effects : [];
      unknownCalls = Array.isArray(data.unknown_calls) ? data.unknown_calls : [];
      boundaryPaths = Array.isArray(data.boundary_paths) ? data.boundary_paths : [];
      const fnEntry = modEff && modEff.by_function ? (modEff.by_function[sel.name] || modEff.by_function[data.qualified_name] || null) : null;
      if (fnEntry) {
        if (!effectsList.length && Array.isArray(fnEntry.effects)) effectsList = fnEntry.effects;
        if (!unknownCalls.length && Array.isArray(fnEntry.unknown_calls)) unknownCalls = fnEntry.unknown_calls;
        if (!boundaryPaths.length && Array.isArray(fnEntry.boundary_paths)) boundaryPaths = fnEntry.boundary_paths;
      }
    }

    section.appendChild(el("div", { className: "pill-list" },
      makePurityBadge(visual),
      el("span", { className: "pill pill-slate mono", text: `Table v${tableVer}` }),
      ...visual.categories.map((c) => {
        const meta = EFFECT_CATEGORY_META[c];
        return el("span", { className: "effects-cat-chip", text: `${meta.icon} ${meta.label}` });
      })
    ));

    if (effectsList.length) {
      const evListEl = el("div", { className: "effects-ev-list" });
      for (const ev of effectsList) {
        const catKey = String(ev.category || "").toLowerCase();
        const catMeta = EFFECT_CATEGORY_META[catKey] || { icon: "•", label: catKey.toUpperCase() || "EFFECT" };
        const evFile = ev.file || ev.repo_path || fallbackRepoPath;
        const evLine = Number(ev.line || ev.lineno || 1);
        const evLoc = evFile ? `${evFile}:${evLine}` : `L${evLine}`;
        const apiName = String(ev.api || ev.pattern || ev.call || "unknown_api");
        const safeHref = evFile ? buildSafeEditorHref(repoRoot, evFile, evLine, getConfiguredEditorUriTemplate()) : "";
        const copyBtn = evFile
          ? el("button", {
              type: "button",
              className: "btn btn-sm",
              text: "Copy",
              onClick: () => copyTextToClipboard(evLoc, copyBtn),
            })
          : null;
        evListEl.appendChild(el("div", { className: "effects-ev-row" },
          el("span", { className: "effects-cat-chip", text: `${catMeta.icon} ${catMeta.label}` }),
          el("code", { className: "mono", text: apiName }),
          safeHref
            ? el("a", { className: "insp-link mono", href: safeHref, text: evLoc })
            : el("span", { className: "mono", text: evLoc }),
          copyBtn
        ));
      }
      section.appendChild(evListEl);
    } else {
      const fnCount = modEff && modEff.by_function ? Object.keys(modEff.by_function).length : (sel.kind === "module" ? (Array.isArray(data.functions) ? data.functions.length : 0) : 1);
      section.appendChild(el("div", {
        className: "insp-meta",
        text: `0 known effects collected across ${fnCount} analyzed functions`,
      }));
    }

    if (unknownCalls.length) {
      section.appendChild(el("div", { className: "insp-meta", text: `Unknown dynamic calls (${unknownCalls.length}):` }));
      const unkList = el("div", { className: "effects-ev-list" });
      for (const u of unknownCalls.slice(0, 20)) {
        const uFile = u.file || fallbackRepoPath;
        const uLine = Number(u.line || u.lineno || 1);
        unkList.appendChild(el("div", { className: "effects-ev-row" },
          el("span", { className: "purity-badge purity-unknown-dynamic", text: "? unknown_dynamic" }),
          el("code", { className: "mono", text: String(u.api || u.call || "dynamic_call") }),
          el("span", { className: "mono", text: uFile ? `${uFile}:${uLine}` : `L${uLine}` })
        ));
      }
      section.appendChild(unkList);
    }

    if (boundaryPaths.length) {
      section.appendChild(el("div", { className: "insp-meta", text: `Boundary Call Paths (${boundaryPaths.length}):` }));
      for (const bp of boundaryPaths.slice(0, 12)) {
        const chain = Array.isArray(bp.path) ? bp.path.join(" -> ") : String(bp.chain || bp.caller || "");
        const catKey = String(bp.category || "").toLowerCase();
        const catTag = catKey ? ` [${catKey}]` : "";
        const apiTag = bp.api ? ` -> ${bp.api}` : "";
        section.appendChild(el("div", {
          className: "effects-boundary-path",
          text: `${chain}${apiTag}${catTag}`,
        }));
      }
    }

    body.appendChild(section);
  }

  function collectEffectsExplorerRows(commit) {
    const rows = [];
    if (!commit) return rows;
    const tableVer = getEffectsTableVersion(commit);
    const mods = getVisibleModules(commit);
    for (const m of mods) {
      const mVis = classifyEntityEffectsVisual(m, "module");
      const mEff = m.effects || {};
      const mEffCount = Array.isArray(mEff.module_effects) ? mEff.module_effects.length : 0;
      let mUnkCount = 0;
      let mBpCount = 0;
      if (mEff.by_function && typeof mEff.by_function === "object") {
        for (const fnInfo of Object.values(mEff.by_function)) {
          if (fnInfo && Array.isArray(fnInfo.unknown_calls)) mUnkCount += fnInfo.unknown_calls.length;
          if (fnInfo && Array.isArray(fnInfo.boundary_paths)) mBpCount += fnInfo.boundary_paths.length;
        }
      }
      rows.push({
        kind: "module",
        id: m.id,
        name: m.short_name || m.module_name || m.id,
        module: m.id,
        context: m.context || "",
        repoPath: m.repo_path || "",
        lineno: 1,
        purityState: mVis.state,
        visual: mVis,
        categories: mVis.categories,
        effectsCount: mEffCount,
        unknownCount: mUnkCount,
        boundaryPathsCount: mBpCount,
        tableVersion: tableVer,
        entity: { kind: "module", id: m.id, name: m.short_name || m.module_name || m.id, module: m.id, context: m.context, data: m },
      });

      const addFnRow = (fnObj, kindLabel, displayName) => {
        const fVis = classifyEntityEffectsVisual(fnObj, kindLabel);
        const effList = Array.isArray(fnObj.effects) ? fnObj.effects : [];
        const unkList = Array.isArray(fnObj.unknown_calls) ? fnObj.unknown_calls : [];
        const bpList = Array.isArray(fnObj.boundary_paths) ? fnObj.boundary_paths : [];
        rows.push({
          kind: kindLabel,
          id: fnObj.id,
          name: displayName,
          module: m.id,
          context: m.context || "",
          repoPath: fnObj.repo_path || m.repo_path || "",
          lineno: Number(fnObj.lineno || 1),
          purityState: fVis.state,
          visual: fVis,
          categories: fVis.categories,
          effectsCount: effList.length,
          unknownCount: unkList.length,
          boundaryPathsCount: bpList.length,
          tableVersion: tableVer,
          entity: { kind: kindLabel, id: fnObj.id, name: fnObj.name, module: m.id, context: m.context, data: fnObj },
        });
      };

      for (const fn of m.functions || []) {
        addFnRow(fn, "function", `${m.short_name || m.module_name}.${fn.name}`);
      }
      for (const cls of m.classes || []) {
        for (const meth of cls.methods || []) {
          addFnRow(meth, "method", `${m.short_name || m.module_name}.${cls.name}.${meth.name}`);
        }
      }
    }
    return rows;
  }

  function renderEffectsPane() {
    const commit = getActiveCommit();
    const tableVer = getEffectsTableVersion(commit);
    const verBadge = document.getElementById("effects-table-version-badge");
    if (verBadge) verBadge.textContent = `Effects Table v${tableVer}`;

    const repoEl = document.getElementById("effects-repo-summary");
    const ctxGrid = document.getElementById("effects-context-summary");
    const tbody = document.getElementById("effects-tbody");
    if (!tbody) return;

    const effSummary = commit && commit.effects_summary ? commit.effects_summary : null;
    if (repoEl) {
      clear(repoEl);
      if (effSummary) {
        repoEl.appendChild(el("span", {
          className: "pill pill-slate mono",
          text: `Analyzed ${effSummary.analyzed_modules ?? 0}/${effSummary.total_modules ?? 0} modules · ${effSummary.analyzed_functions ?? 0}/${effSummary.total_functions ?? 0} functions · Table v${tableVer}`,
        }));
        const byCat = effSummary.by_category || {};
        for (const [cat, meta] of Object.entries(EFFECT_CATEGORY_META)) {
          const cnt = Number(byCat[cat] || 0);
          if (cnt > 0) repoEl.appendChild(el("span", { className: "effects-cat-chip", text: `${meta.icon} ${meta.label}: ${cnt}` }));
        }
      } else {
        repoEl.appendChild(el("span", {
          className: "pill pill-slate",
          text: `Effects summary unavailable for this snapshot · Table v${tableVer}`,
        }));
      }
    }

    if (ctxGrid) {
      clear(ctxGrid);
      const ctxs = getEffectiveContexts(commit);
      for (const c of ctxs) {
        const cEff = c.effects || (effSummary && effSummary.by_context && effSummary.by_context[c.id]) || null;
        const cVis = classifyEntityEffectsVisual(c, "context");
        const denomText = cEff
          ? `Analyzed ${cEff.analyzed_modules ?? 0}/${cEff.total_modules ?? 0} modules · ${cEff.analyzed_functions ?? 0}/${cEff.total_functions ?? 0} functions`
          : "Effects not collected";
        const catCounts = (cEff && cEff.category_counts) || {};
        const chips = [];
        for (const [cat, meta] of Object.entries(EFFECT_CATEGORY_META)) {
          const cnt = Number(catCounts[cat] || 0);
          if (cnt > 0) chips.push(el("span", { className: "effects-cat-chip", text: `${meta.icon} ${meta.label}: ${cnt}` }));
        }
        ctxGrid.appendChild(el("div", { className: "effects-context-card" },
          el("div", { className: "effects-context-card-head" },
            el("span", { text: c.name || c.id }),
            el("span", { className: `purity-badge ${cVis.cssClass}`, text: `${cVis.icon} ${cVis.shortLabel}` })
          ),
          el("div", { className: "effects-context-denom", text: denomText }),
          chips.length ? el("div", { className: "pill-list" }, chips) : el("div", { className: "effects-context-denom", text: "○ No known effect collected" })
        ));
      }
    }

    const kindF = state.effectsKindFilter || "all";
    const catF = state.effectsCategoryFilter || "all";
    const purF = state.effectsPurityFilter || "all";
    const q = String(state.effectsSearchQuery || "").trim().toLowerCase();
    const purityRank = {
      declared_pure_conflict: 5,
      unknown_dynamic_effect: 4,
      has_known_effects: 3,
      no_known_effect_collected: 2,
      declared_pure: 1,
    };

    const filtered = collectEffectsExplorerRows(commit).filter((row) => {
      if (kindF === "module" && row.kind !== "module") return false;
      if (kindF === "function" && row.kind === "module") return false;
      if (catF !== "all" && !row.categories.includes(catF)) return false;
      if (purF !== "all" && row.purityState !== purF) return false;
      if (q) {
        const hay = `${row.name} ${row.context} ${row.repoPath} ${row.categories.join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const sortKey = state.effectsSortKey || "purity";
    const dir = state.effectsSortDir === "asc" ? 1 : -1;
    filtered.sort((a, b) => {
      if (sortKey === "name") return dir * a.name.localeCompare(b.name);
      if (sortKey === "kind") return dir * a.kind.localeCompare(b.kind);
      if (sortKey === "context") return dir * a.context.localeCompare(b.context);
      if (sortKey === "categories") return dir * (a.categories.length - b.categories.length);
      if (sortKey === "count") return dir * ((a.effectsCount + a.unknownCount) - (b.effectsCount + b.unknownCount));
      return dir * ((purityRank[a.purityState] || 0) - (purityRank[b.purityState] || 0));
    });

    clear(tbody);
    if (!filtered.length) {
      tbody.appendChild(el("tr", {},
        el("td", { colspan: "7", className: "empty-copy", text: "No modules or functions match the current Effects & Purity filters." })
      ));
      return;
    }

    for (const row of filtered.slice(0, 400)) {
      tbody.appendChild(el("tr", {
        className: "effects-row",
        onClick: () => selectEntity(row.entity),
      },
        el("td", { className: "mono", text: row.name }),
        el("td", { text: row.kind }),
        el("td", { text: row.context }),
        el("td", {}, el("span", { className: `purity-badge ${row.visual.cssClass}`, text: `${row.visual.icon} ${row.visual.label}` })),
        el("td", {}, el("div", { className: "pill-list" }, row.categories.map((c) => {
          const meta = EFFECT_CATEGORY_META[c];
          return el("span", { className: "effects-cat-chip", text: `${meta.icon} ${meta.label}` });
        }))),
        el("td", { className: "mono", text: `${row.effectsCount}${row.unknownCount ? ` (+${row.unknownCount}?)` : ""}` }),
        el("td", {}, el("div", { className: "pill-list" },
          el("button", {
            type: "button",
            className: "btn btn-sm",
            text: "Inspector",
            onClick: (ev) => {
              ev.stopPropagation();
              selectEntity(row.entity);
            },
          }),
          el("button", {
            type: "button",
            className: "btn btn-sm",
            text: "Blueprint",
            onClick: (ev) => {
              ev.stopPropagation();
              selectEntity(row.entity);
              state.zoomLevel = row.kind === "module" ? 1 : 3;
              const graphTab = document.getElementById("tab-graph");
              if (graphTab) activateTab(graphTab);
            },
          })
        ))
      ));
    }
  }

  function renderRefEvidencesSection(body, sel, commit, repoRoot) {
    const data = (sel && sel.data) || {};
    const refs = Array.isArray(data.refs) ? data.refs : [];
    const evMap = {};

    const mergeEv = (raw) => {
      if (!raw) return;
      if (Array.isArray(raw)) {
        for (const item of raw) {
          if (!item || typeof item !== "object") continue;
          const id = normalizeDocId(item.ref_id || item.doc_id || "");
          if (!id) continue;
          if (item.entity_id && sel && sel.id && item.entity_id !== sel.id) continue;
          if (!evMap[id]) evMap[id] = [];
          evMap[id].push(item);
        }
      } else if (typeof raw === "object") {
        for (const [k, list] of Object.entries(raw)) {
          const id = normalizeDocId(k);
          if (!id || !Array.isArray(list)) continue;
          if (!evMap[id]) evMap[id] = [];
          evMap[id].push(...list.filter((it) => it && typeof it === "object"));
        }
      }
    };

    mergeEv(data.ref_evidences);
    if (commit && commit.ref_evidences) {
      if (Array.isArray(commit.ref_evidences)) {
        mergeEv(commit.ref_evidences);
      } else if (typeof commit.ref_evidences === "object") {
        for (const [k, list] of Object.entries(commit.ref_evidences)) {
          if (!Array.isArray(list)) continue;
          const matching = list.filter((it) => it && (!it.entity_id || !sel || it.entity_id === sel.id));
          if (matching.length) {
            const id = normalizeDocId(k);
            if (!evMap[id]) evMap[id] = [];
            evMap[id].push(...matching);
          }
        }
      }
    }

    const docIds = Array.from(new Set([
      ...refs.map((r) => normalizeDocId(r)).filter(Boolean),
      ...Object.keys(evMap),
    ])).sort();
    if (!docIds.length) return;

    const section = el("div", { className: "insp-section" },
      el("h4", { className: "insp-section-title", text: `Linked ADRs & SPECs (${docIds.length})` })
    );
    const listWrap = el("div", { className: "ref-evidence-list" });
    for (const docId of docIds) {
      const evidences = evMap[docId] || [];
      const card = el("div", { className: "ref-evidence-card" },
        el("div", { className: "ref-evidence-head" },
          el("span", { className: "pill pill-purple mono", text: docId }),
          el("button", {
            type: "button",
            className: "btn btn-sm",
            text: "Read Document",
            onClick: () => openDocumentReader(docId),
          })
        )
      );
      for (const ev of evidences.slice(0, 6)) {
        const srcKind = String(ev.source_kind || "reference");
        const evFile = ev.file ? String(ev.file) : "";
        const evLine = Number(ev.line || 0);
        const locText = evFile
          ? (evLine > 0 ? `${evFile}:${evLine}` : evFile)
          : (ev.commit_sha ? String(ev.commit_sha).slice(0, 7) : "");
        const safeHref = evFile && evLine > 0 && repoRoot
          ? buildSafeEditorHref(repoRoot, evFile, evLine, getConfiguredEditorUriTemplate())
          : "";
        card.appendChild(el("div", { className: "effects-ev-row" },
          el("span", { className: "pill pill-slate", text: srcKind }),
          locText
            ? (safeHref
              ? el("a", { className: "insp-link mono", href: safeHref, text: locText })
              : el("span", { className: "mono insp-meta", text: locText }))
            : null
        ));
        if (ev.excerpt) {
          card.appendChild(el("div", { className: "ref-evidence-excerpt", text: String(ev.excerpt) }));
        }
      }
      listWrap.appendChild(card);
    }
    section.appendChild(listWrap);
    body.appendChild(section);
  }

  function renderConfigInspectorSection(body, sel, commit, repoRoot) {
    if (!body || !sel || !commit) return;
    const data = sel.data || {};
    const visual = classifyEntityConfigVisual(data, sel.kind, commit);
    const cfgInfo = collectConfigMapSummary(commit);
    const modPath = String(data.repo_path || data.path || "");
    const modId = String(sel.id || "");

    const section = el("div", { className: "insp-section" });
    section.appendChild(el("h4", { className: "insp-section-title", text: "Configuration & Secret References" }));
    section.appendChild(el("div", { className: "pill-list" },
      el("span", { className: `config-role-badge ${visual.cssClass}`, text: `${visual.icon} ${visual.label}` }),
      visual.refCount ? el("span", { className: "pill pill-slate", text: `${visual.refCount} refs` }) : null
    ));

    // Match config entries defined or consumed by this module.
    const related = [];
    for (const entry of cfgInfo.entries) {
      if (!entry || typeof entry !== "object") continue;
      const isDef = Boolean(modPath && entry.definition_path === modPath);
      const consumers = Array.isArray(entry.consumers) ? entry.consumers : [];
      const isConsumer = consumers.some((c) => c && (c.module === modId || (modPath && c.path === modPath)));
      if (isDef || isConsumer) {
        related.push({ entry, role: isDef ? "definition" : "consumer" });
      }
    }

    if (!related.length && !visual.refs.length) {
      const analyzedCount = cfgInfo && Array.isArray(cfgInfo.entries) ? cfgInfo.entries.length : 0;
      body.appendChild(el("div", {
        className: "insp-section insp-zero-line",
        text: `Configuration: 0 collected · ${analyzedCount} keys analyzed`,
      }));
      return;
    }
    if (!related.length) {
      section.appendChild(el("div", { className: "pill-list" },
        visual.refs.map((r) => el("span", { className: "pill pill-indigo mono", text: r }))
      ));
      body.appendChild(section);
      return;
    }

    const listEl = el("div", { className: "effects-ev-list" });
    for (const item of related) {
      const e = item.entry;
      const labelName = String(e.env_name || e.name || "");
      const defPath = String(e.definition_path || "");
      const defLine = Number(e.definition_line || 0);
      const locText = defPath ? (defLine > 0 ? `${defPath}:${defLine}` : defPath) : "";
      const editorHref = repoRoot && defPath && defLine > 0 ? buildSafeEditorHref(repoRoot, defPath, defLine) : "";

      listEl.appendChild(el("div", { className: "effects-ev-row" },
        el("span", { className: "mono", text: labelName }),
        el("span", { className: "pill pill-slate", text: item.role === "definition" ? "defined" : "consumed" }),
        e.is_secret_ref ? el("span", { className: "config-secret-pill", text: "🔑 Secret Ref" }) : null,
        e.doc_gap ? el("span", { className: "config-doc-gap-pill", text: "Doc gap" }) : null,
        locText
          ? (editorHref
            ? el("a", { className: "mono", href: editorHref, text: locText, title: "Open definition in editor" })
            : el("span", { className: "mono insp-meta", text: locText }))
          : null
      ));
    }
    section.appendChild(listEl);
    body.appendChild(section);
  }

  function renderConfigPane() {
    const commit = getActiveCommit();
    const bannerEl = document.getElementById("config-security-banner");
    const pillsEl = document.getElementById("config-summary-pills");
    const tbody = document.getElementById("config-tbody");
    const dynTbody = document.getElementById("config-dynamic-tbody");
    const verList = document.getElementById("config-versioned-files-list");
    if (!tbody || !dynTbody || !verList) return;

    const cfgInfo = collectConfigMapSummary(commit);
    const repoRoot = (payload && payload.repo_root) ? String(payload.repo_root) : "";
    const modById = new Map(((commit && commit.modules) || []).map((m) => [m.id, m]));
    const modByPath = new Map(((commit && commit.modules) || []).map((m) => [m.repo_path || m.path || "", m]));

    if (bannerEl) {
      bannerEl.textContent = "Secret References show logical names and code locations only. No secret values or local .env files are ever collected.";
    }

    if (pillsEl) {
      clear(pillsEl);
      const s = cfgInfo.summary;
      pillsEl.appendChild(el("span", { className: "pill pill-indigo", text: `Total Configs: ${s.total_entries}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-blue", text: `Required: ${s.required_count}` }));
      pillsEl.appendChild(el("span", { className: s.doc_gap_count > 0 ? "config-doc-gap-pill" : "pill pill-slate", text: `Doc Gaps: ${s.doc_gap_count}` }));
      pillsEl.appendChild(el("span", { className: s.secret_ref_count > 0 ? "config-secret-pill" : "pill pill-slate", text: `Secret Refs: ${s.secret_ref_count}` }));
      pillsEl.appendChild(el("span", { className: s.unresolved_dynamic_count > 0 ? "pill pill-amber" : "pill pill-slate", text: `Unresolved Dynamic: ${s.unresolved_dynamic_count}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-slate", text: `Settings Classes: ${cfgInfo.settingsClasses.length}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-slate", text: `Analyzed: ${cfgInfo.analyzed_modules} mod / ${cfgInfo.analyzed_classes} cls` }));
    }

    const settingsTbody = document.getElementById("config-settings-tbody");
    const settingsCountPill = document.getElementById("config-settings-count-pill");
    const scopeSummaryEl = document.getElementById("config-scope-summary");
    if (settingsCountPill) {
      settingsCountPill.textContent = `${cfgInfo.settingsClasses.length} classes`;
    }
    if (scopeSummaryEl) {
      const markerText = cfgInfo.markersSearched.length ? cfgInfo.markersSearched.join(", ") : "none";
      scopeSummaryEl.textContent = `Analyzed ${cfgInfo.analyzed_modules} modules · ${cfgInfo.analyzed_classes} classes · Markers searched: ${markerText}`;
    }
    if (settingsTbody) {
      clear(settingsTbody);
      if (!cfgInfo.settingsClasses.length) {
        settingsTbody.appendChild(el("tr", {},
          el("td", { colspan: "6", className: "empty-copy", text: "0 Settings classes discovered in this snapshot." })
        ));
      } else {
        for (const sc of cfgInfo.settingsClasses) {
          if (!sc || typeof sc !== "object") continue;
          const scName = String(sc.class_name || sc.name || "");
          const scMod = String(sc.module || "");
          const scFile = String(sc.file || sc.path || "");
          const scLine = Number(sc.line || sc.lineno || 0);
          const scLoc = scFile ? (scLine > 0 ? `${scFile}:${scLine}` : scFile) : "—";
          const scHref = repoRoot && scFile && scLine > 0 ? buildSafeEditorHref(repoRoot, scFile, scLine) : "";
          const fieldCount = Number(sc.field_count ?? 0);
          const isStub = Boolean(sc.is_stub) || fieldCount === 0;
          const bases = Array.isArray(sc.bases) ? sc.bases.join(", ") : "—";
          settingsTbody.appendChild(el("tr", {},
            el("td", { className: "mono", text: scName }),
            el("td", { className: "mono", text: scMod }),
            el("td", {}, scHref
              ? el("a", { className: "mono", href: scHref, text: scLoc })
              : el("span", { className: "mono", text: scLoc })),
            el("td", { className: "mono", text: String(fieldCount) }),
            el("td", {}, el("span", {
              className: isStub ? "pill config-role-definition-stub" : "pill config-role-definition",
              text: isStub ? "definition_stub" : "definition",
            })),
            el("td", { className: "mono", text: bases || "—" })
          ));
        }
      }
    }

    // Filter configuration entries according to active dropdown and search query.
    const filterKey = state.configFilter || "all";
    const q = String(state.configSearchQuery || "").trim().toLowerCase();
    const filtered = cfgInfo.entries.filter((e) => {
      if (!e || typeof e !== "object") return false;
      if (filterKey === "required" && !e.required) return false;
      if (filterKey === "doc_gaps" && !e.doc_gap) return false;
      if (filterKey === "secret_only" && !e.is_secret_ref) return false;
      if (q) {
        const hay = [
          e.name || "",
          e.env_name || "",
          e.type_annotation || "",
          e.definition_path || "",
          e.source_kind || "",
        ].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    // Sort entries deterministically by selected column.
    const sortKey = state.configSortKey || "name";
    const dirMul = state.configSortDir === "desc" ? -1 : 1;
    filtered.sort((a, b) => {
      let cmp = 0;
      if (sortKey === "name") cmp = String(a.env_name || a.name || "").localeCompare(String(b.env_name || b.name || ""));
      else if (sortKey === "type") cmp = String(a.type_annotation || "").localeCompare(String(b.type_annotation || ""));
      else if (sortKey === "default") cmp = String(a.default_value || "").localeCompare(String(b.default_value || ""));
      else if (sortKey === "required") cmp = Number(Boolean(a.required)) - Number(Boolean(b.required));
      else if (sortKey === "doc") cmp = Number(Boolean(a.doc_gap)) - Number(Boolean(b.doc_gap));
      else if (sortKey === "secret") cmp = Number(Boolean(a.is_secret_ref)) - Number(Boolean(b.is_secret_ref));
      else if (sortKey === "definition") cmp = `${a.definition_path || ""}:${a.definition_line || 0}`.localeCompare(`${b.definition_path || ""}:${b.definition_line || 0}`);
      else if (sortKey === "consumers") cmp = ((a.consumers || []).length) - ((b.consumers || []).length);
      if (cmp === 0) cmp = String(a.name || "").localeCompare(String(b.name || ""));
      return cmp * dirMul;
    });

    clear(tbody);
    if (!filtered.length) {
      tbody.appendChild(el("tr", {},
        el("td", {
          colspan: "8",
          className: "empty-copy",
          text: cfgInfo.available
            ? "No configuration entries match the current filters."
            : "No configuration metadata collected for this snapshot.",
        })
      ));
    } else {
      for (const e of filtered) {
        const displayName = e.env_name && e.name && e.env_name !== e.name
          ? `${e.env_name} (${e.name})`
          : String(e.env_name || e.name || "");
        const defaultText = e.is_secret_ref && e.default_declared
          ? "[REDACTED_SECRET_DEFAULT]"
          : (e.default_declared && e.default_value !== null && e.default_value !== undefined && String(e.default_value) !== ""
            ? String(e.default_value)
            : "No default declared");
        const defPath = String(e.definition_path || "");
        const defLine = Number(e.definition_line || 0);
        const defLoc = defPath ? (defLine > 0 ? `${defPath}:${defLine}` : defPath) : "—";
        const defHref = repoRoot && defPath && defLine > 0 ? buildSafeEditorHref(repoRoot, defPath, defLine) : "";
        const defMod = modByPath.get(defPath) || null;
        const consumers = Array.isArray(e.consumers) ? e.consumers : [];

        const consumerCell = el("div", { className: "config-consumer-list" });
        if (!consumers.length) {
          consumerCell.appendChild(el("span", { className: "insp-meta", text: "0" }));
        } else {
          consumerCell.appendChild(el("span", { className: "pill pill-slate", text: String(consumers.length) }));
          for (const c of consumers.slice(0, 6)) {
            if (!c) continue;
            const cMod = modById.get(c.module) || modByPath.get(c.path) || null;
            const cLabel = c.path && c.lineno ? `${c.path}:${c.lineno}` : String(c.module || c.path || "");
            consumerCell.appendChild(el("button", {
              type: "button",
              className: "btn btn-sm mono",
              text: cLabel,
              title: `Inspect consumer (${c.access_kind || "read"})`,
              onClick: () => {
                if (cMod) selectEntity({ kind: "module", id: cMod.id, data: cMod });
              },
            }));
          }
          if (consumers.length > 6) {
            consumerCell.appendChild(el("span", { className: "insp-meta", text: `+${consumers.length - 6} more` }));
          }
        }

        const defNode = defHref
          ? el("a", {
            className: "mono",
            href: defHref,
            text: defLoc,
            title: "Open definition in editor",
          })
          : el("button", {
            type: "button",
            className: "btn btn-sm mono",
            text: defLoc,
            disabled: !defMod,
            onClick: () => {
              if (defMod) selectEntity({ kind: "module", id: defMod.id, data: defMod });
            },
          });

        tbody.appendChild(el("tr", {},
          el("td", { className: "mono", text: displayName }),
          el("td", { className: "mono", text: String(e.type_annotation || "Any") }),
          el("td", { className: "mono", text: defaultText }),
          el("td", {}, el("span", {
            className: e.required ? "pill pill-amber" : "pill pill-slate",
            text: e.required ? "Required" : "Optional",
          })),
          el("td", {}, e.doc_gap
            ? el("span", { className: "config-doc-gap-pill", text: "Doc gap" })
            : el("span", { className: "pill pill-green", text: e.has_doc ? "Documented" : "Optional" })),
          el("td", {}, e.is_secret_ref
            ? el("span", { className: "config-secret-pill", text: "🔑 Secret Ref" })
            : el("span", { className: "insp-meta", text: "No" })),
          el("td", {}, defNode),
          el("td", {}, consumerCell)
        ));
      }
    }

    // Populate Unresolved Dynamic Lookups table with honest zero-count message.
    clear(dynTbody);
    if (!cfgInfo.unresolvedDynamic.length) {
      dynTbody.appendChild(el("tr", {},
        el("td", { colspan: "4", className: "empty-copy", text: "0 dynamic configuration lookups detected" })
      ));
    } else {
      for (const d of cfgInfo.unresolvedDynamic) {
        if (!d || typeof d !== "object") continue;
        const dPath = String(d.path || "");
        const dLine = Number(d.lineno || 0);
        const dLoc = dPath ? (dLine > 0 ? `${dPath}:${dLine}` : dPath) : "—";
        const dHref = repoRoot && dPath && dLine > 0 ? buildSafeEditorHref(repoRoot, dPath, dLine) : "";
        dynTbody.appendChild(el("tr", {},
          el("td", {}, dHref
            ? el("a", { className: "mono", href: dHref, text: dLoc })
            : el("span", { className: "mono", text: dLoc })),
          el("td", { className: "mono", text: String(d.api || "") }),
          el("td", { className: "mono", text: String(d.expression || "") }),
          el("td", { text: String(d.reason || "Dynamic configuration key cannot be resolved statically") })
        ));
      }
    }

    // Populate Versioned Configuration Files list (e.g., pyproject.toml sections).
    clear(verList);
    if (!cfgInfo.versionedFiles.length) {
      verList.appendChild(el("div", { className: "empty-copy", text: "No versioned configuration files detected." }));
    } else {
      for (const f of cfgInfo.versionedFiles) {
        if (!f || typeof f !== "object") continue;
        const sections = Array.isArray(f.sections) ? f.sections : [];
        verList.appendChild(el("div", { className: "config-versioned-card" },
          el("div", { className: "effects-context-card-head" },
            el("span", { className: "mono", text: String(f.path || "") }),
            el("span", { className: "pill pill-slate", text: String(f.format || "toml") })
          ),
          sections.length
            ? el("div", { className: "pill-list" }, sections.map((sec) => el("span", { className: "pill pill-indigo mono", text: String(sec) })))
            : el("div", { className: "insp-meta", text: "No sections declared." })
        ));
      }
    }
  }

  const COMPAT_RULES_VERSION = "1.0.0";

  function diffPublicSurfacesJs(baseSurface, targetSurface) {
    const version = (targetSurface && (targetSurface.compat_rules_version || targetSurface.rules_version))
      || (baseSurface && (baseSurface.compat_rules_version || baseSurface.rules_version))
      || COMPAT_RULES_VERSION;
    const rawPolicy = (targetSurface && targetSurface.versioning_policy)
      || (baseSurface && baseSurface.versioning_policy)
      || "";
    const policyDeclared =
      (targetSurface && targetSurface.versioning_policy_declared === true) ||
      (baseSurface && baseSurface.versioning_policy_declared === true) ||
      String(rawPolicy).toLowerCase() === "declared";
    const versioningPolicy = policyDeclared ? "declared" : "undeclared";

    function normEntries(surf) {
      const list = surf && Array.isArray(surf.symbols)
        ? surf.symbols
        : (surf && Array.isArray(surf.entries) ? surf.entries : []);
      const out = [];
      for (const item of list) {
        if (!item || typeof item !== "object") continue;
        const symbol = String(item.symbol || item.qualified_name || item.name || "").trim();
        if (!symbol) continue;
        const file = String(item.file || item.path || "");
        const line = Number(item.line || item.lineno || 0);
        const kind = String(item.kind || "export");
        const exportSource = String(item.export_source || "public_convention");
        out.push({
          symbol,
          kind,
          export_source: exportSource,
          file,
          line,
          loc: file ? (line > 0 ? `${file}:${line}` : file) : "",
          signature: String(item.signature || ""),
          params: Array.isArray(item.params) ? item.params : [],
          return_annotation: item.returns != null
            ? String(item.returns)
            : (item.return_annotation != null
              ? String(item.return_annotation)
              : (item.return_type != null ? String(item.return_type) : "")),
          fields: Array.isArray(item.fields) ? item.fields : [],
          members: Array.isArray(item.enum_members)
            ? item.enum_members
            : (Array.isArray(item.members) ? item.members : []),
        });
      }
      out.sort((a, b) => a.symbol.localeCompare(b.symbol) || a.kind.localeCompare(b.kind));
      return out;
    }

    function makeFinding(ruleId, changeType, kind, symbol, beforeE, afterE, beforeDetail, afterDetail, isAdditive) {
      let classification = "Additive";
      let isPotentiallyIncompatible = false;
      if (!isAdditive) {
        if (ruleId && versioningPolicy === "declared") {
          classification = `potentially incompatible under rule ${ruleId}`;
          isPotentiallyIncompatible = true;
        } else {
          classification = "Structural change (versioning policy undeclared)";
        }
      }
      return {
        rule_id: ruleId || null,
        rules_version: version,
        kind: String(kind || "export"),
        symbol: String(symbol || ""),
        change_type: changeType,
        classification,
        is_potentially_incompatible: isPotentiallyIncompatible,
        is_additive: Boolean(isAdditive),
        before_loc: beforeE ? beforeE.loc : "",
        after_loc: afterE ? afterE.loc : "",
        before_file: beforeE ? beforeE.file : "",
        before_line: beforeE ? beforeE.line : 0,
        after_file: afterE ? afterE.file : "",
        after_line: afterE ? afterE.line : 0,
        before_detail: String(beforeDetail || ""),
        after_detail: String(afterDetail || ""),
      };
    }

    function isCliKind(kind) {
      return kind === "cli_command" || kind === "project_script";
    }

    const baseEntries = normEntries(baseSurface);
    const targetEntries = normEntries(targetSurface);
    const baseMap = new Map(baseEntries.map((e) => [e.symbol, e]));
    const targetMap = new Map(targetEntries.map((e) => [e.symbol, e]));
    const allSymbols = Array.from(new Set([...baseMap.keys(), ...targetMap.keys()])).sort();
    const changes = [];

    for (const sym of allSymbols) {
      const b = baseMap.get(sym) || null;
      const t = targetMap.get(sym) || null;

      // Symbol removed: PS010 for CLI/scripts, PS001 for other public symbols.
      if (b && !t) {
        const ruleId = isCliKind(b.kind) ? "PS010" : "PS001";
        changes.push(makeFinding(ruleId, "removed", b.kind, sym, b, null, b.signature || b.kind, "(removed)", false));
        continue;
      }

      // Symbol added: additive change.
      if (!b && t) {
        changes.push(makeFinding(null, "added", t.kind, sym, null, t, "(absent)", t.signature || t.kind, true));
        continue;
      }

      let emittedSpecific = false;

      // Compare callable parameters and return annotations (PS002..PS007).
      if (b.params.length || t.params.length) {
        const bParams = new Map(b.params.filter((p) => p && p.name).map((p) => [String(p.name), p]));
        const tParams = new Map(t.params.filter((p) => p && p.name).map((p) => [String(p.name), p]));

        // PS003: parameter removed or renamed.
        for (const [pName, bp] of bParams.entries()) {
          if (!tParams.has(pName)) {
            emittedSpecific = true;
            changes.push(makeFinding(
              "PS003",
              "modified",
              t.kind,
              sym,
              b,
              t,
              `param ${pName}: ${bp.annotation || "Any"}`,
              `param ${pName} removed`,
              false
            ));
          }
        }

        // PS002: required parameter added; optional parameter added is additive.
        for (const [pName, tp] of tParams.entries()) {
          if (!bParams.has(pName)) {
            const hasDefault = Boolean(tp.has_default);
            const pKind = String(tp.kind || "POSITIONAL_OR_KEYWORD");
            const isVariadic = pKind === "VAR_POSITIONAL" || pKind === "VAR_KEYWORD";
            if (!hasDefault && !isVariadic) {
              emittedSpecific = true;
              changes.push(makeFinding(
                "PS002",
                "modified",
                t.kind,
                sym,
                b,
                t,
                "(absent)",
                `required param ${pName}: ${tp.annotation || "Any"}`,
                false
              ));
            } else {
              emittedSpecific = true;
              changes.push(makeFinding(
                null,
                "modified",
                t.kind,
                sym,
                b,
                t,
                "(absent)",
                `optional param ${pName}${tp.default != null ? "=" + String(tp.default) : ""}`,
                true
              ));
            }
          }
        }

        // PS004: positional parameter reordered or parameter kind narrowed.
        const posKinds = new Set(["POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD"]);
        const bPosNames = b.params
          .filter((p) => p && p.name && posKinds.has(String(p.kind || "POSITIONAL_OR_KEYWORD")) && tParams.has(String(p.name)))
          .map((p) => String(p.name));
        const tPosNames = t.params
          .filter((p) => p && p.name && posKinds.has(String(p.kind || "POSITIONAL_OR_KEYWORD")) && bParams.has(String(p.name)))
          .map((p) => String(p.name));

        let orderChanged = false;
        const sharedPosCount = Math.min(bPosNames.length, tPosNames.length);
        for (let i = 0; i < sharedPosCount; i += 1) {
          if (bPosNames[i] !== tPosNames[i]) {
            orderChanged = true;
            break;
          }
        }
        if (orderChanged) {
          emittedSpecific = true;
          changes.push(makeFinding(
            "PS004",
            "modified",
            t.kind,
            sym,
            b,
            t,
            `positional order: (${bPosNames.join(", ")})`,
            `positional order: (${tPosNames.join(", ")})`,
            false
          ));
        }

        for (const [pName, bp] of bParams.entries()) {
          const tp = tParams.get(pName);
          if (!tp) continue;
          const bKind = String(bp.kind || "POSITIONAL_OR_KEYWORD");
          const tKind = String(tp.kind || "POSITIONAL_OR_KEYWORD");
          if (bKind !== tKind && posKinds.has(bKind) && tKind === "KEYWORD_ONLY") {
            emittedSpecific = true;
            changes.push(makeFinding(
              "PS004",
              "modified",
              t.kind,
              sym,
              b,
              t,
              `param ${pName} kind: ${bKind}`,
              `param ${pName} kind: ${tKind}`,
              false
            ));
          }

          // PS005: default removed or changed.
          const bHasDef = Boolean(bp.has_default);
          const tHasDef = Boolean(tp.has_default);
          const bDef = bp.default != null ? String(bp.default) : "";
          const tDef = tp.default != null ? String(tp.default) : "";
          if ((bHasDef && !tHasDef) || (bHasDef && tHasDef && bDef !== tDef)) {
            emittedSpecific = true;
            changes.push(makeFinding(
              "PS005",
              "modified",
              t.kind,
              sym,
              b,
              t,
              `param ${pName} default: ${bDef || "(present)"}`,
              tHasDef ? `param ${pName} default: ${tDef}` : `param ${pName} default removed`,
              false
            ));
          }

          // PS006: parameter type annotation narrowed or changed.
          const bAnn = bp.annotation != null ? String(bp.annotation) : "";
          const tAnn = tp.annotation != null ? String(tp.annotation) : "";
          if (bAnn !== tAnn && (bAnn || tAnn)) {
            emittedSpecific = true;
            changes.push(makeFinding(
              "PS006",
              "modified",
              t.kind,
              sym,
              b,
              t,
              `param ${pName}: ${bAnn || "untyped"}`,
              `param ${pName}: ${tAnn || "untyped"}`,
              false
            ));
          }
        }
      }

      // PS007: return type annotation changed.
      if (b.return_annotation !== t.return_annotation && (b.return_annotation || t.return_annotation)) {
        emittedSpecific = true;
        changes.push(makeFinding(
          "PS007",
          "modified",
          t.kind,
          sym,
          b,
          t,
          `returns ${b.return_annotation || "untyped"}`,
          `returns ${t.return_annotation || "untyped"}`,
          false
        ));
      }

      // PS008: DTO field removed, made required, or type changed.
      if (b.fields.length || t.fields.length) {
        const bFields = new Map(b.fields.filter((f) => f && f.name).map((f) => [String(f.name), f]));
        const tFields = new Map(t.fields.filter((f) => f && f.name).map((f) => [String(f.name), f]));
        for (const [fName, bf] of bFields.entries()) {
          const tf = tFields.get(fName);
          if (!tf) {
            emittedSpecific = true;
            changes.push(makeFinding(
              "PS008",
              "modified",
              t.kind,
              sym,
              b,
              t,
              `field ${fName}: ${bf.annotation || "Any"}`,
              `field ${fName} removed`,
              false
            ));
            continue;
          }
          const bReq = Boolean(bf.required);
          const tReq = Boolean(tf.required);
          const bFType = bf.annotation != null ? String(bf.annotation) : "";
          const tFType = tf.annotation != null ? String(tf.annotation) : "";
          if ((!bReq && tReq) || (bFType !== tFType && (bFType || tFType))) {
            emittedSpecific = true;
            changes.push(makeFinding(
              "PS008",
              "modified",
              t.kind,
              sym,
              b,
              t,
              `field ${fName}: ${bFType || "Any"}${bReq ? " (required)" : " (optional)"}`,
              `field ${fName}: ${tFType || "Any"}${tReq ? " (required)" : " (optional)"}`,
              false
            ));
          }
        }
        for (const [fName, tf] of tFields.entries()) {
          if (!bFields.has(fName)) {
            emittedSpecific = true;
            if (tf.required) {
              changes.push(makeFinding(
                "PS008",
                "modified",
                t.kind,
                sym,
                b,
                t,
                "(absent)",
                `required field ${fName}: ${tf.annotation || "Any"}`,
                false
              ));
            } else {
              changes.push(makeFinding(
                null,
                "modified",
                t.kind,
                sym,
                b,
                t,
                "(absent)",
                `optional field ${fName}: ${tf.annotation || "Any"}`,
                true
              ));
            }
          }
        }
      }

      // PS009: Enum member removed or value changed.
      if (b.members.length || t.members.length) {
        const bMembers = new Map(b.members.filter((m) => m && m.name).map((m) => [String(m.name), m]));
        const tMembers = new Map(t.members.filter((m) => m && m.name).map((m) => [String(m.name), m]));
        for (const [mName, bm] of bMembers.entries()) {
          const tm = tMembers.get(mName);
          if (!tm) {
            emittedSpecific = true;
            changes.push(makeFinding(
              "PS009",
              "modified",
              t.kind,
              sym,
              b,
              t,
              `member ${mName}=${String(bm.value)}`,
              `member ${mName} removed`,
              false
            ));
          } else if (String(bm.value) !== String(tm.value)) {
            emittedSpecific = true;
            changes.push(makeFinding(
              "PS009",
              "modified",
              t.kind,
              sym,
              b,
              t,
              `member ${mName}=${String(bm.value)}`,
              `member ${mName}=${String(tm.value)}`,
              false
            ));
          }
        }
        for (const [mName, tm] of tMembers.entries()) {
          if (!bMembers.has(mName)) {
            emittedSpecific = true;
            changes.push(makeFinding(
              null,
              "modified",
              t.kind,
              sym,
              b,
              t,
              "(absent)",
              `member ${mName}=${String(tm.value)}`,
              true
            ));
          }
        }
      }

      // Fallback when signature string changed without structured parameter/field/member detail.
      if (!emittedSpecific && b.signature !== t.signature) {
        changes.push(makeFinding(
          null,
          "modified",
          t.kind,
          sym,
          b,
          t,
          b.signature,
          t.signature,
          false
        ));
      }
    }

    const cliScripts = targetEntries.filter((e) => isCliKind(e.kind)).length;
    const potentiallyIncompatible = changes.filter((c) => c.is_potentially_incompatible).length;
    const additive = changes.filter((c) => c.is_additive).length;
    const structuralChanges = changes.filter((c) => !c.is_additive).length;

    return {
      rules_version: version,
      versioning_policy: versioningPolicy,
      changes,
      summary: {
        exported_symbols: targetEntries.length,
        potentially_incompatible: potentiallyIncompatible,
        structural_changes: structuralChanges,
        additive,
        cli_scripts: cliScripts,
      },
    };
  }

  function renderSurfacePane() {
    const versionBadge = document.getElementById("surface-rules-version-badge");
    const policyBanner = document.getElementById("surface-policy-banner");
    const baseSel = document.getElementById("surface-base-select");
    const targetSel = document.getElementById("surface-target-select");
    const pillsEl = document.getElementById("surface-summary-pills");
    const changesTbody = document.getElementById("surface-changes-tbody");
    const invTbody = document.getElementById("surface-inventory-tbody");
    if (!baseSel || !targetSel || !changesTbody || !invTbody) return;

    const repoRoot = (payload && payload.repo_root) ? String(payload.repo_root) : "";
    const activeCommit = getActiveCommit();
    const activeIdx = activeCommit ? activeCommit.index : (commits.length ? commits.length - 1 : 0);

    // Default target to active commit and base to parent[0] (or prior commit index).
    if (state.surfaceTargetIndex === null || !commits[state.surfaceTargetIndex]) {
      state.surfaceTargetIndex = activeIdx;
    }
    if (state.surfaceBaseIndex === null || !commits[state.surfaceBaseIndex]) {
      const targetC = commits[state.surfaceTargetIndex] || activeCommit;
      const parentSha = targetC && Array.isArray(targetC.parents) && targetC.parents.length
        ? targetC.parents[0]
        : null;
      const parentCommit = parentSha ? commits.find((c) => c.sha === parentSha) : null;
      if (parentCommit) state.surfaceBaseIndex = parentCommit.index;
      else if (state.surfaceTargetIndex > 0) state.surfaceBaseIndex = state.surfaceTargetIndex - 1;
      else state.surfaceBaseIndex = state.surfaceTargetIndex;
    }

    // Populate base and target commit selectors.
    const populateSelect = (sel, selectedIdx) => {
      clear(sel);
      for (const c of commits) {
        const shortSha = String(c.sha || "").slice(0, 7);
        const subj = String(c.subject || "").slice(0, 48);
        sel.appendChild(el("option", {
          value: String(c.index),
          text: `#${c.index} ${shortSha} ${subj}`,
          selected: c.index === selectedIdx,
        }));
      }
      sel.value = String(selectedIdx);
    };
    populateSelect(baseSel, state.surfaceBaseIndex);
    populateSelect(targetSel, state.surfaceTargetIndex);

    const baseCommit = commits[state.surfaceBaseIndex] || null;
    const targetCommit = commits[state.surfaceTargetIndex] || null;
    const baseSurface = baseCommit && baseCommit.public_surface ? baseCommit.public_surface : null;
    const targetSurface = targetCommit && targetCommit.public_surface ? targetCommit.public_surface : null;
    const diff = diffPublicSurfacesJs(baseSurface, targetSurface);

    if (versionBadge) {
      versionBadge.textContent = `Rules v${diff.rules_version}`;
    }
    if (policyBanner) {
      if (diff.versioning_policy === "declared") {
        policyBanner.textContent = "Versioning policy declared: potentially incompatible structural changes are labeled with their compatibility rule ID.";
      } else {
        policyBanner.textContent = "Versioning policy undeclared: structural changes are reported neutrally with rule references and zero contract-break verdict.";
      }
    }

    if (pillsEl) {
      clear(pillsEl);
      const s = diff.summary;
      pillsEl.appendChild(el("span", { className: "pill pill-indigo", text: `Exported Symbols: ${s.exported_symbols}` }));
      pillsEl.appendChild(el("span", {
        className: s.potentially_incompatible > 0 ? "surface-badge-incompat" : "pill pill-slate",
        text: `Potentially Incompatible: ${s.potentially_incompatible}`,
      }));
      pillsEl.appendChild(el("span", {
        className: s.structural_changes > 0 ? "surface-badge-structural" : "pill pill-slate",
        text: `Structural Changes: ${s.structural_changes}`,
      }));
      pillsEl.appendChild(el("span", {
        className: s.additive > 0 ? "surface-badge-additive" : "pill pill-slate",
        text: `Additive: ${s.additive}`,
      }));
      pillsEl.appendChild(el("span", { className: "pill pill-blue", text: `CLI / Scripts: ${s.cli_scripts}` }));
    }

    const filterKey = state.surfaceFilter || "all";
    const q = String(state.surfaceSearchQuery || "").trim().toLowerCase();
    const isCliEntry = (kind, exportSource) =>
      kind === "cli_command" ||
      kind === "cli_script" ||
      kind === "project_script" ||
      exportSource === "cli_command" ||
      exportSource === "project.scripts";
    const isDtoEnumEntry = (kind) => kind === "dto" || kind === "enum";

    function buildLocNode(loc, file, line) {
      if (!loc) return el("span", { className: "insp-meta", text: "—" });
      const href = repoRoot && file && line > 0 ? buildSafeEditorHref(repoRoot, file, line) : "";
      if (href) {
        return el("a", { className: "mono", href, text: loc, title: "Open in editor" });
      }
      return el("span", { className: "mono", text: loc });
    }

    // Filter and render Structural Changes Table.
    const filteredChanges = diff.changes.filter((c) => {
      if (filterKey === "potentially_incompatible" && !c.is_potentially_incompatible) return false;
      if (filterKey === "additive" && !c.is_additive) return false;
      if (filterKey === "cli" && !isCliEntry(c.kind)) return false;
      if (filterKey === "dto_enum" && !isDtoEnumEntry(c.kind)) return false;
      if (q) {
        const hay = [
          c.rule_id || "",
          c.symbol || "",
          c.kind || "",
          c.classification || "",
          c.before_loc || "",
          c.after_loc || "",
          c.before_detail || "",
          c.after_detail || "",
        ].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    clear(changesTbody);
    if (!filteredChanges.length) {
      const msg = (baseSurface || targetSurface)
        ? "No public surface changes match the current filters."
        : "No public surface metadata collected for this snapshot pair.";
      changesTbody.appendChild(el("tr", {},
        el("td", { colspan: "5", className: "empty-copy", text: msg })
      ));
    } else {
      for (const c of filteredChanges) {
        const badgeCls = c.is_potentially_incompatible
          ? "surface-badge-incompat"
          : (c.is_additive ? "surface-badge-additive" : "surface-badge-structural");
        const locsNode = el("div", { className: "surface-loc-links" },
          el("div", {}, el("span", { className: "insp-meta", text: "Before: " }), buildLocNode(c.before_loc, c.before_file, c.before_line)),
          el("div", {}, el("span", { className: "insp-meta", text: "After: " }), buildLocNode(c.after_loc, c.after_file, c.after_line))
        );
        changesTbody.appendChild(el("tr", {},
          el("td", {},
            c.rule_id
              ? el("span", { className: "surface-rule-pill", text: `${c.rule_id} · v${c.rules_version}` })
              : el("span", { className: "pill pill-slate mono", text: `v${c.rules_version}` })
          ),
          el("td", { className: "mono", text: c.symbol }),
          el("td", {}, el("span", { className: badgeCls, text: c.classification })),
          el("td", { className: "mono", text: `${c.before_detail || "—"} → ${c.after_detail || "—"}` }),
          el("td", {}, locsNode)
        ));
      }
    }

    // Filter, sort, and render Declared Public Surface Inventory Table.
    const rawEntries = targetSurface && Array.isArray(targetSurface.symbols)
      ? targetSurface.symbols
      : (targetSurface && Array.isArray(targetSurface.entries) ? targetSurface.entries : []);
    const filteredEntries = rawEntries.filter((item) => {
      if (!item || typeof item !== "object") return false;
      const kind = String(item.kind || "export");
      if (filterKey === "cli" && !isCliEntry(kind, item.export_source)) return false;
      if (filterKey === "dto_enum" && !isDtoEnumEntry(kind)) return false;
      if (filterKey === "potentially_incompatible" || filterKey === "additive") return false;
      if (q) {
        const hay = [
          item.symbol || item.name || "",
          kind,
          item.export_source || "",
          item.signature || "",
          item.file || item.path || "",
        ].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const sortKey = state.surfaceSortKey || "symbol";
    const dirMul = state.surfaceSortDir === "desc" ? -1 : 1;
    filteredEntries.sort((a, b) => {
      let cmp = 0;
      if (sortKey === "symbol") cmp = String(a.symbol || a.name || "").localeCompare(String(b.symbol || b.name || ""));
      else if (sortKey === "kind") cmp = String(a.kind || "").localeCompare(String(b.kind || ""));
      else if (sortKey === "export_source") cmp = String(a.export_source || "").localeCompare(String(b.export_source || ""));
      else if (sortKey === "location") cmp = `${a.file || a.path || ""}:${a.line || a.lineno || 0}`.localeCompare(`${b.file || b.path || ""}:${b.line || b.lineno || 0}`);
      return cmp * dirMul;
    });

    clear(invTbody);
    if (!filteredEntries.length) {
      const msg = targetSurface
        ? "No declared public surface symbols match the current filters."
        : "No public surface metadata collected for this snapshot.";
      invTbody.appendChild(el("tr", {},
        el("td", { colspan: "5", className: "empty-copy", text: msg })
      ));
    } else {
      for (const item of filteredEntries) {
        const file = String(item.file || item.path || "");
        const line = Number(item.line || item.lineno || 0);
        const loc = file ? (line > 0 ? `${file}:${line}` : file) : "";
        const enumList = Array.isArray(item.enum_members)
          ? item.enum_members
          : (Array.isArray(item.members) ? item.members : []);
        const fieldsSummary = Array.isArray(item.fields) && item.fields.length
          ? item.fields.map((f) => `${f.name}: ${f.annotation || "Any"}`).join(", ")
          : (enumList.length
            ? enumList.map((m) => `${m.name}=${String(m.value)}`).join(", ")
            : "");
        const sigText = String(item.signature || fieldsSummary || "—");
        invTbody.appendChild(el("tr", {},
          el("td", { className: "mono", text: String(item.symbol || item.name || "") }),
          el("td", {}, el("span", { className: "pill pill-slate mono", text: String(item.kind || "export") })),
          el("td", { className: "mono", text: String(item.export_source || "public_convention") }),
          el("td", { className: "mono", text: sigText }),
          el("td", {}, buildLocNode(loc, file, line))
        ));
      }
    }
  }

  function diffExternalDepsJs(baseDeps, targetDeps) {
    const baseList = baseDeps && Array.isArray(baseDeps.packages) ? baseDeps.packages : [];
    const targetList = targetDeps && Array.isArray(targetDeps.packages) ? targetDeps.packages : [];

    // Normalize package identity by ecosystem and lowercased distribution name.
    const pkgKey = (p) => `${String(p.ecosystem || "pypi").toLowerCase()}:${String(p.name || "").toLowerCase()}`;
    const pkgVer = (p) => String(p.resolved_version || p.version || "");
    const pkgScope = (p) => String(p.scope || ((p.direct === true || p.is_direct === true || p.relation === "direct") ? "production" : "transitive"));

    const baseMap = new Map();
    for (const p of baseList) {
      if (p && p.name) baseMap.set(pkgKey(p), p);
    }
    const targetMap = new Map();
    for (const p of targetList) {
      if (p && p.name) targetMap.set(pkgKey(p), p);
    }

    const keys = Array.from(new Set([...baseMap.keys(), ...targetMap.keys()])).sort();
    const changes = [];
    for (const key of keys) {
      const b = baseMap.get(key) || null;
      const t = targetMap.get(key) || null;
      if (b && !t) {
        changes.push({
          name: String(b.name),
          ecosystem: String(b.ecosystem || "pypi"),
          change_type: "removed",
          before_version: pkgVer(b),
          after_version: "",
          scope_before: pkgScope(b),
          scope_after: "",
          license_before: String(b.license || b.license_value || ""),
          license_after: "",
        });
      } else if (!b && t) {
        changes.push({
          name: String(t.name),
          ecosystem: String(t.ecosystem || "pypi"),
          change_type: "added",
          before_version: "",
          after_version: pkgVer(t),
          scope_before: "",
          scope_after: pkgScope(t),
          license_before: "",
          license_after: String(t.license || t.license_value || ""),
        });
      } else if (b && t) {
        const bv = pkgVer(b);
        const tv = pkgVer(t);
        if (bv !== tv) {
          changes.push({
            name: String(t.name || b.name),
            ecosystem: String(t.ecosystem || b.ecosystem || "pypi"),
            change_type: "changed",
            before_version: bv,
            after_version: tv,
            scope_before: pkgScope(b),
            scope_after: pkgScope(t),
            license_before: String(b.license || b.license_value || ""),
            license_after: String(t.license || t.license_value || ""),
          });
        }
      }
    }
    return changes;
  }

  function renderDepsPane() {
    const vulnBadge = document.getElementById("deps-vulnerability-badge");
    const vulnBanner = document.getElementById("deps-vulnerability-banner");
    const baseSel = document.getElementById("deps-base-select");
    const pillsEl = document.getElementById("deps-summary-pills");
    const tbody = document.getElementById("deps-tbody");
    const diffTbody = document.getElementById("deps-diff-tbody");
    const unresTbody = document.getElementById("deps-unresolved-tbody");
    if (!baseSel || !tbody || !diffTbody || !unresTbody) return;

    const activeCommit = getActiveCommit();
    const activeIdx = activeCommit ? activeCommit.index : (commits.length ? commits.length - 1 : 0);

    // Default base snapshot to parent[0] or prior commit index.
    if (state.depsBaseIndex === null || !commits[state.depsBaseIndex]) {
      const parentSha = activeCommit && Array.isArray(activeCommit.parents) && activeCommit.parents.length
        ? activeCommit.parents[0]
        : null;
      const parentCommit = parentSha ? commits.find((c) => c.sha === parentSha) : null;
      if (parentCommit) state.depsBaseIndex = parentCommit.index;
      else if (activeIdx > 0) state.depsBaseIndex = activeIdx - 1;
      else state.depsBaseIndex = activeIdx;
    }

    // Populate base snapshot selector.
    clear(baseSel);
    for (const c of commits) {
      const shortSha = String(c.sha || "").slice(0, 7);
      const subj = String(c.subject || "").slice(0, 48);
      baseSel.appendChild(el("option", {
        value: String(c.index),
        text: `#${c.index} ${shortSha} ${subj}`,
        selected: c.index === state.depsBaseIndex,
      }));
    }
    baseSel.value = String(state.depsBaseIndex);

    const baseCommit = commits[state.depsBaseIndex] || null;
    const baseDeps = baseCommit && baseCommit.external_deps ? baseCommit.external_deps : null;
    const targetDeps = activeCommit && activeCommit.external_deps ? activeCommit.external_deps : null;
    const rawPackages = targetDeps && Array.isArray(targetDeps.packages) ? targetDeps.packages : [];
    const unresolved = targetDeps && Array.isArray(targetDeps.unresolved_imports) ? targetDeps.unresolved_imports : [];

    // Compute live version diff against selected base snapshot.
    const versionDiff = diffExternalDepsJs(baseDeps, targetDeps);
    const changedNameSet = new Set(versionDiff.map((d) => String(d.name || "").toLowerCase()));

    // Render explicit fail-closed vulnerability banner.
    const vuln = targetDeps && targetDeps.vulnerability_status ? targetDeps.vulnerability_status : null;
    const isAssessed = Boolean(vuln && vuln.assessed === true && (vuln.source || vuln.updated_at));
    if (vulnBadge) {
      vulnBadge.className = isAssessed ? "pill pill-blue" : "pill pill-amber";
      vulnBadge.textContent = isAssessed
        ? `Assessed: ${vuln.source || "artifact"}`
        : "No vulnerability assessment";
    }
    if (vulnBanner) {
      vulnBanner.className = isAssessed ? "deps-vuln-banner deps-vuln-banner-assessed" : "deps-vuln-banner";
      if (isAssessed) {
        const count = Array.isArray(vuln.findings) ? vuln.findings.length : Number(vuln.finding_count || 0);
        vulnBanner.textContent = `Vulnerability report supplied (${vuln.source || "unknown source"}, updated ${vuln.updated_at || "unknown date"}): ${count} reported finding(s).`;
      } else {
        const reason = (vuln && vuln.reason)
          ? String(vuln.reason)
          : "No structured vulnerability artifact supplied; absence of warnings does not prove safety.";
        vulnBanner.textContent = `No vulnerability assessment: ${reason}`;
      }
    }

    // Compute summary metrics across target packages.
    const isDirectPkg = (p) => p.direct === true || p.is_direct === true || p.relation === "direct";
    const isLicenseMissing = (p) => {
      if (p.license_missing === true || p.license_status === "License missing") return true;
      const val = String(p.license || p.license_value || "").trim();
      return !val || val === "License missing";
    };
    const directCount = rawPackages.filter(isDirectPkg).length;
    const transitiveCount = rawPackages.length - directCount;
    const missingLicCount = rawPackages.filter(isLicenseMissing).length;

    if (pillsEl) {
      clear(pillsEl);
      pillsEl.appendChild(el("span", { className: "pill pill-indigo", text: `Total Packages: ${rawPackages.length}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-blue", text: `Direct: ${directCount}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-slate", text: `Transitive: ${transitiveCount}` }));
      pillsEl.appendChild(el("span", {
        className: missingLicCount > 0 ? "deps-license-missing" : "pill pill-slate",
        text: `Missing License: ${missingLicCount}`,
      }));
      pillsEl.appendChild(el("span", {
        className: unresolved.length > 0 ? "deps-diff-changed" : "pill pill-slate",
        text: `Unresolved Imports: ${unresolved.length}`,
      }));
      pillsEl.appendChild(el("span", {
        className: versionDiff.length > 0 ? "pill pill-blue" : "pill pill-slate",
        text: `Version Changes: ${versionDiff.length}`,
      }));
    }

    // Build lookup for clickable consumer module links.
    const modById = new Map(((activeCommit && activeCommit.modules) || []).map((m) => [m.id, m]));
    const modByPath = new Map(((activeCommit && activeCommit.modules) || []).map((m) => [m.path, m]));

    const filterKey = state.depsFilter || "all";
    const q = String(state.depsSearchQuery || "").trim().toLowerCase();
    const filtered = rawPackages.filter((p) => {
      if (!p || !p.name) return false;
      const direct = isDirectPkg(p);
      const scope = String(p.scope || (direct ? "production" : "transitive")).toLowerCase();
      const missingLic = isLicenseMissing(p);
      if (filterKey === "direct" && !direct) return false;
      if (filterKey === "transitive" && direct) return false;
      if (filterKey === "production" && scope !== "production") return false;
      if (filterKey === "dev" && scope !== "dev") return false;
      if (filterKey === "vendored" && scope !== "vendored") return false;
      if (filterKey === "missing_license" && !missingLic) return false;
      if (filterKey === "changed" && !changedNameSet.has(String(p.name).toLowerCase())) return false;
      if (q) {
        const consumerStr = Array.isArray(p.consumers)
          ? p.consumers.map((c) => (typeof c === "string" ? c : `${c.module || ""} ${c.path || ""}`)).join(" ")
          : "";
        const hay = [
          p.name || "",
          p.ecosystem || "",
          p.declared_spec || p.spec || "",
          p.resolved_version || p.version || "",
          scope,
          missingLic ? "license missing" : String(p.license || p.license_value || ""),
          p.manifest_source || p.source || "",
          consumerStr,
        ].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const sortKey = state.depsSortKey || "name";
    const dirMul = state.depsSortDir === "desc" ? -1 : 1;
    filtered.sort((a, b) => {
      let cmp = 0;
      if (sortKey === "name") cmp = String(a.name || "").localeCompare(String(b.name || ""));
      else if (sortKey === "spec") cmp = String(a.declared_spec || a.spec || "").localeCompare(String(b.declared_spec || b.spec || ""));
      else if (sortKey === "version") cmp = String(a.resolved_version || a.version || "").localeCompare(String(b.resolved_version || b.version || ""));
      else if (sortKey === "relation") cmp = Number(isDirectPkg(b)) - Number(isDirectPkg(a));
      else if (sortKey === "scope") cmp = String(a.scope || "").localeCompare(String(b.scope || ""));
      else if (sortKey === "license") cmp = String(isLicenseMissing(a) ? "License missing" : (a.license || a.license_value || "")).localeCompare(String(isLicenseMissing(b) ? "License missing" : (b.license || b.license_value || "")));
      else if (sortKey === "consumers") cmp = (Array.isArray(a.consumers) ? a.consumers.length : 0) - (Array.isArray(b.consumers) ? b.consumers.length : 0);
      else if (sortKey === "source") cmp = String(a.manifest_source || a.source || "").localeCompare(String(b.manifest_source || b.source || ""));
      return cmp * dirMul;
    });

    clear(tbody);
    if (!filtered.length) {
      const msg = targetDeps
        ? "No external dependencies match the current filters."
        : "No external dependency metadata collected for this snapshot.";
      tbody.appendChild(el("tr", {}, el("td", { colspan: "8", className: "empty-copy", text: msg })));
    } else {
      for (const p of filtered) {
        const direct = isDirectPkg(p);
        const scope = String(p.scope || (direct ? "production" : "transitive"));
        const missingLic = isLicenseMissing(p);
        const licText = missingLic ? "License missing" : String(p.license || p.license_value || "");
        const paths = Array.isArray(p.dependency_paths)
          ? p.dependency_paths
          : (Array.isArray(p.transitive_paths)
            ? p.transitive_paths
            : (Array.isArray(p.shortest_path) && p.shortest_path.length ? [p.shortest_path] : (Array.isArray(p.dependency_path) && p.dependency_path.length ? [p.dependency_path] : [])));

        const relCell = el("td", {},
          el("span", { className: direct ? "pill pill-blue" : "pill pill-slate", text: direct ? "Direct" : "Transitive" })
        );
        if (!direct && paths.length) {
          const pathWrap = el("div", { className: "deps-path-badges" });
          for (const chain of paths.slice(0, 2)) {
            const chainText = Array.isArray(chain) ? chain.join(" → ") : String(chain);
            pathWrap.appendChild(el("span", { className: "deps-path-badge", text: chainText }));
          }
          relCell.appendChild(pathWrap);
        }

        const consumersWrap = el("div", { className: "deps-consumer-links" });
        const consumers = Array.isArray(p.consumers) ? p.consumers : [];
        if (!consumers.length) {
          consumersWrap.appendChild(el("span", { className: "insp-meta", text: "—" }));
        } else {
          for (const c of consumers.slice(0, 6)) {
            const modId = typeof c === "string" ? c : String(c.module || "");
            const modPath = typeof c === "string" ? "" : String(c.path || "");
            const rec = modById.get(modId) || (modPath ? modByPath.get(modPath) : null);
            const label = (rec && (rec.short_name || rec.module_name)) || modId || modPath;
            if (rec) {
              consumersWrap.appendChild(el("button", {
                type: "button",
                className: "deps-consumer-link",
                text: label,
                onClick: () => selectEntity({
                  kind: "module",
                  id: rec.id,
                  name: rec.short_name || rec.module_name || rec.id,
                  context: rec.context,
                  module: rec.id,
                  data: rec,
                }),
              }));
            } else {
              consumersWrap.appendChild(el("span", { className: "mono", text: label }));
            }
          }
          if (consumers.length > 6) {
            consumersWrap.appendChild(el("span", { className: "insp-meta", text: `+${consumers.length - 6}` }));
          }
        }

        tbody.appendChild(el("tr", {},
          el("td", { className: "mono", text: String(p.name) }),
          el("td", { className: "mono", text: String(p.declared_spec || p.spec || "—") }),
          el("td", { className: "mono", text: String(p.resolved_version || p.version || "—") }),
          relCell,
          el("td", {}, el("span", { className: "pill pill-slate mono", text: scope })),
          el("td", {}, el("span", { className: missingLic ? "deps-license-missing" : "deps-license-ok", text: licText })),
          el("td", {}, consumersWrap),
          el("td", { className: "mono", text: String(p.manifest_source || p.source || "—") })
        ));
      }
    }

    // Render version diff table (before -> after).
    clear(diffTbody);
    if (!versionDiff.length) {
      diffTbody.appendChild(el("tr", {},
        el("td", { colspan: "5", className: "empty-copy", text: "No external dependency version changes between selected snapshots." })
      ));
    } else {
      for (const d of versionDiff) {
        const badgeCls = d.change_type === "added"
          ? "deps-diff-added"
          : (d.change_type === "removed" ? "deps-diff-removed" : "deps-diff-changed");
        diffTbody.appendChild(el("tr", {},
          el("td", { className: "mono", text: d.name }),
          el("td", { className: "mono", text: d.ecosystem }),
          el("td", {}, el("span", { className: badgeCls, text: d.change_type })),
          el("td", { className: "mono", text: `${d.before_version || "—"} → ${d.after_version || "—"}` }),
          el("td", { className: "mono", text: d.scope_after || d.scope_before || "—" })
        ));
      }
    }

    // Render explicit unresolved external imports table.
    clear(unresTbody);
    if (!unresolved.length) {
      unresTbody.appendChild(el("tr", {},
        el("td", { colspan: "2", className: "empty-copy", text: "No unresolved external imports detected." })
      ));
    } else {
      for (const item of unresolved) {
        const impName = String(item.import_name || item.name || "");
        const modsText = Array.isArray(item.modules)
          ? item.modules.join(", ")
          : (item.file ? (item.line ? `${item.file}:${item.line}` : item.file) : String(item.module || ""));
        unresTbody.appendChild(el("tr", {},
          el("td", { className: "mono", text: impName }),
          el("td", { className: "mono", text: modsText || "—" })
        ));
      }
    }
  }

  function renderPersistenceLocationList(items, repoRoot, modByPath) {
    const wrap = el("div", { className: "persistence-loc-list" });
    if (!Array.isArray(items) || !items.length) {
      wrap.appendChild(el("span", { className: "empty-copy", text: "None" }));
      return wrap;
    }
    for (const item of items) {
      if (!item || typeof item !== "object") continue;
      const filePath = String(item.file || "");
      const lineNum = Number(item.line || 0);
      const locText = filePath ? (lineNum > 0 ? `${filePath}:${lineNum}` : filePath) : (item.module || "—");
      const label = item.function ? `${item.function} (${locText})` : locText;
      const href = repoRoot && filePath && lineNum > 0 ? buildSafeEditorHref(repoRoot, filePath, lineNum) : "";
      if (href) {
        wrap.appendChild(el("a", { className: "mono link-btn", href, text: label }));
      } else {
        const mod = modByPath ? modByPath.get(filePath) : null;
        const btn = el("button", { type: "button", className: "btn btn-sm mono", text: label });
        if (mod) {
          btn.addEventListener("click", () => selectEntity(mod.id, "module", { switchToInspector: true }));
        } else {
          btn.disabled = true;
        }
        wrap.appendChild(btn);
      }
    }
    return wrap;
  }

  function renderPersistencePane() {
    const commit = getActiveCommit();
    const bannerEl = document.getElementById("persistence-security-banner");
    const pillsEl = document.getElementById("persistence-summary-pills");
    const tbody = document.getElementById("persistence-stores-tbody");
    const diffsTbody = document.getElementById("persistence-schema-diffs-tbody");
    const dynTbody = document.getElementById("persistence-dynamic-tbody");
    if (!tbody || !diffsTbody || !dynTbody) return;

    const info = collectPersistenceMapSummary(commit);
    const repoRoot = (payload && payload.repo_root) ? String(payload.repo_root) : "";
    const modByPath = new Map(((commit && commit.modules) || []).map((m) => [m.repo_path || m.path || "", m]));

    if (bannerEl) {
      bannerEl.textContent = info.securityNotice;
    }

    if (pillsEl) {
      clear(pillsEl);
      const s = info.summary;
      pillsEl.appendChild(el("span", { className: "pill pill-teal", text: `Total Stores: ${s.total_stores}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-green", text: `Balanced: ${s.balanced_count}` }));
      pillsEl.appendChild(el("span", { className: s.write_only_count > 0 ? "pill pill-amber" : "pill pill-slate", text: `Write-only: ${s.write_only_count}` }));
      pillsEl.appendChild(el("span", { className: s.read_only_count > 0 ? "pill pill-amber" : "pill pill-slate", text: `Read-only: ${s.read_only_count}` }));
      pillsEl.appendChild(el("span", { className: s.schema_mismatch_count > 0 ? "pill pill-rose" : "pill pill-slate", text: `Schema Mismatch: ${s.schema_mismatch_count}` }));
      pillsEl.appendChild(el("span", { className: s.caches_without_invalidation > 0 ? "pill pill-amber" : "pill pill-slate", text: `Caches w/o Invalidation: ${s.caches_without_invalidation}` }));
      pillsEl.appendChild(el("span", { className: s.schema_diff_count > 0 ? "pill pill-indigo" : "pill pill-slate", text: `Schema Diffs: ${s.schema_diff_count}` }));
      pillsEl.appendChild(el("span", { className: s.unresolved_dynamic_count > 0 ? "pill pill-amber" : "pill pill-slate", text: `Unresolved Dynamic: ${s.unresolved_dynamic_count}` }));
    }

    // Filter persistence stores by selected category and text query.
    const filterKey = state.persistenceFilter || "all";
    const q = String(state.persistenceSearchQuery || "").trim().toLowerCase();
    const filtered = info.stores.filter((st) => {
      if (!st || typeof st !== "object") return false;
      if (filterKey === "balanced" && st.asymmetry !== "balanced") return false;
      if (filterKey === "write_only" && st.asymmetry !== "write_only") return false;
      if (filterKey === "read_only" && st.asymmetry !== "read_only") return false;
      if (filterKey === "schema_mismatch" && st.asymmetry !== "schema_mismatch") return false;
      if (filterKey === "no_invalidation" && !(st.kind === "cache" && !st.cache_invalidation_declared)) return false;
      if (q) {
        const writersText = (st.writers || []).map((w) => `${w.module || ""} ${w.function || ""} ${w.file || ""}`).join(" ");
        const readersText = (st.readers || []).map((r) => `${r.module || ""} ${r.function || ""} ${r.file || ""}`).join(" ");
        const hay = [st.name || "", st.kind || "", st.format || "", st.schema_ref || "", st.asymmetry || "", writersText, readersText].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    clear(tbody);
    if (!filtered.length) {
      tbody.appendChild(el("tr", {},
        el("td", {
          colspan: "8",
          className: "empty-copy",
          text: info.available
            ? "No persistence stores match the current filters."
            : "Persistence map unavailable for this snapshot.",
        })
      ));
    } else {
      for (const st of filtered) {
        const schemaFields = Array.isArray(st.schema_fields) ? st.schema_fields : [];
        const schemaParts = [];
        if (st.schema_ref) schemaParts.push(String(st.schema_ref));
        if (st.schema_version) schemaParts.push(`v${st.schema_version}`);
        if (schemaFields.length) schemaParts.push(`${schemaFields.length} fields`);
        const schemaText = schemaParts.length ? schemaParts.join(" · ") : "—";

        const asym = String(st.asymmetry || "balanced");
        const asymClass = asym === "balanced"
          ? "persistence-asymmetry-balanced"
          : (asym === "schema_mismatch" ? "persistence-asymmetry-mismatch" : "persistence-asymmetry-warn");
        const asymLabels = {
          balanced: "✓ Balanced",
          write_only: "✎ Write-only",
          read_only: "📖 Read-only",
          schema_mismatch: "⚠ Schema Mismatch",
        };

        const cacheCell = el("td", {});
        if (st.kind === "cache") {
          const declared = Boolean(st.cache_invalidation_declared);
          cacheCell.appendChild(el("span", {
            className: `persistence-cache-badge ${declared ? "persistence-cache-declared" : "persistence-cache-missing"}`,
            text: declared ? "✓ Invalidation Declared" : "○ No Invalidation Declared",
            title: st.cache_invalidation_note ? String(st.cache_invalidation_note) : "",
          }));
          if (!declared && st.cache_invalidation_note) {
            cacheCell.appendChild(el("div", { className: "events-caveat-note", text: String(st.cache_invalidation_note) }));
          }
        } else {
          cacheCell.appendChild(el("span", { className: "empty-copy", text: "N/A" }));
        }

        tbody.appendChild(el("tr", {},
          el("td", { className: "mono", text: String(st.name || st.id || "") }),
          el("td", { text: String(st.kind || "other") }),
          el("td", { className: "mono", text: String(st.format || "—") }),
          el("td", { className: "mono", text: schemaText }),
          el("td", {}, renderPersistenceLocationList(st.writers, repoRoot, modByPath)),
          el("td", {}, renderPersistenceLocationList(st.readers, repoRoot, modByPath)),
          el("td", {}, el("span", { className: `persistence-asymmetry-badge ${asymClass}`, text: asymLabels[asym] || asym })),
          cacheCell
        ));
      }
    }

    // Populate schema diffs table comparing fields across snapshots.
    clear(diffsTbody);
    if (!info.schemaDiffs.length) {
      diffsTbody.appendChild(el("tr", {},
        el("td", { colspan: "5", className: "empty-copy", text: "No schema diffs detected for this snapshot." })
      ));
    } else {
      for (const sd of info.schemaDiffs) {
        if (!sd || typeof sd !== "object") continue;
        const added = Array.isArray(sd.added_fields) ? sd.added_fields.join(", ") : "";
        const removed = Array.isArray(sd.removed_fields) ? sd.removed_fields.join(", ") : "";
        const changed = Array.isArray(sd.changed_fields)
          ? sd.changed_fields.map((c) => `${c.field}: ${c.before} -> ${c.after}`).join("; ")
          : "";
        const snapRange = [sd.base_commit ? String(sd.base_commit).slice(0, 7) : "?", sd.head_commit ? String(sd.head_commit).slice(0, 7) : "?"].join(" → ");
        diffsTbody.appendChild(el("tr", {},
          el("td", { className: "mono", text: String(sd.store_name || sd.store_id || "") }),
          el("td", { className: "mono", text: snapRange }),
          el("td", { className: "mono", text: added || "—" }),
          el("td", { className: "mono", text: removed || "—" }),
          el("td", { className: "mono", text: changed || "—" })
        ));
      }
    }

    // Populate unresolved dynamic persistence paths table.
    clear(dynTbody);
    if (!info.unresolvedDynamic.length) {
      dynTbody.appendChild(el("tr", {},
        el("td", { colspan: "3", className: "empty-copy", text: "No unresolved dynamic persistence paths." })
      ));
    } else {
      for (const item of info.unresolvedDynamic) {
        if (!item || typeof item !== "object") continue;
        const loc = item.file ? (item.line ? `${item.file}:${item.line}` : String(item.file)) : "—";
        const modFn = [item.module || "", item.function || ""].filter(Boolean).join(".");
        dynTbody.appendChild(el("tr", {},
          el("td", { className: "mono", text: loc }),
          el("td", { className: "mono", text: modFn || "—" }),
          el("td", { className: "mono", text: String(item.expression || "—") })
        ));
      }
    }
  }

  function renderEventsPane() {
    const commit = getActiveCommit();
    const bannerEl = document.getElementById("events-delivery-banner");
    const pillsEl = document.getElementById("events-summary-pills");
    const tbody = document.getElementById("events-flows-tbody");
    const dynTbody = document.getElementById("events-dynamic-tbody");
    if (!tbody || !dynTbody) return;

    const info = collectEventsMapSummary(commit);
    const repoRoot = (payload && payload.repo_root) ? String(payload.repo_root) : "";
    const modByPath = new Map(((commit && commit.modules) || []).map((m) => [m.repo_path || m.path || "", m]));

    if (bannerEl) {
      bannerEl.textContent = info.deliveryNotice;
    }

    if (pillsEl) {
      clear(pillsEl);
      const s = info.summary;
      pillsEl.appendChild(el("span", { className: "pill pill-indigo", text: `Total Events: ${s.total_events}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-green", text: `Paired: ${s.paired_count}` }));
      pillsEl.appendChild(el("span", { className: s.producer_only_count > 0 ? "pill pill-amber" : "pill pill-slate", text: `Producer-only: ${s.producer_only_count}` }));
      pillsEl.appendChild(el("span", { className: s.handler_only_count > 0 ? "pill pill-amber" : "pill pill-slate", text: `Handler-only: ${s.handler_only_count}` }));
      pillsEl.appendChild(el("span", { className: s.undeclared_delivery_count > 0 ? "pill pill-slate" : "pill pill-green", text: `Undeclared Delivery: ${s.undeclared_delivery_count}` }));
      pillsEl.appendChild(el("span", { className: s.unresolved_dynamic_count > 0 ? "pill pill-amber" : "pill pill-slate", text: `Unresolved Dynamic: ${s.unresolved_dynamic_count}` }));
    }

    // Filter events by orphan state and free-text query.
    const filterKey = state.eventsFilter || "all";
    const q = String(state.eventsSearchQuery || "").trim().toLowerCase();
    const filtered = info.events.filter((ev) => {
      if (!ev || typeof ev !== "object") return false;
      const os = String(ev.orphan_state || "");
      const normOrphan = (os === "matched" || os === "paired")
        ? "paired"
        : ((os === "orphan_published" || os === "producer_only")
          ? "producer_only"
          : ((os === "orphan_handled" || os === "handler_only") ? "handler_only" : os));
      if (filterKey !== "all" && normOrphan !== filterKey) return false;
      if (q) {
        const prodText = (ev.producers || []).map((p) => `${p.module || ""} ${p.function || ""} ${p.path || p.file || ""}`).join(" ");
        const handText = (ev.handlers || []).map((h) => `${h.module || ""} ${h.function || ""} ${h.path || h.file || ""}`).join(" ");
        const hay = [ev.name || ev.channel || "", ev.channel_kind || "", ev.dto_name || "", ev.orphan_state || "", ev.delivery_guarantee || "", prodText, handText].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    clear(tbody);
    if (!filtered.length) {
      tbody.appendChild(el("tr", {},
        el("td", {
          colspan: "3",
          className: "empty-copy",
          text: info.available
            ? "No event flows match the current filters."
            : "Events map unavailable for this snapshot.",
        })
      ));
    } else {
      for (const ev of filtered) {
        const orphan = String(ev.orphan_state || "matched");
        const isPaired = orphan === "paired" || orphan === "matched";
        const orphanLabels = {
          paired: "✓ Paired",
          matched: "✓ Matched",
          producer_only: "⚠ Producer-only",
          orphan_published: "⚠ Producer-only",
          handler_only: "⚠ Handler-only",
          orphan_handled: "⚠ Handler-only",
        };
        const delivery = String(ev.delivery_guarantee || "undeclared");
        const dtoText = ev.dto_name ? ` (${ev.dto_name})` : "";
        const chanName = String(ev.name || ev.channel || ev.id || "");
        const chanPrefix = ev.channel_kind ? `[${ev.channel_kind}] ` : "";
        const caveatText = ev.external_caveat || ev.orphan_caveat
          ? String(ev.external_caveat || ev.orphan_caveat)
          : (isPaired ? "" : "Counterpart may live in external repositories.");

        const centerCard = el("div", { className: "events-channel-card" },
          el("div", { className: "mono", text: `${chanPrefix}${chanName}${dtoText}` }),
          el("div", { className: "pill-list" },
            el("span", {
              className: `events-orphan-badge ${isPaired ? "events-orphan-paired" : "events-orphan-single"}`,
              text: orphanLabels[orphan] || orphan,
            }),
            el("span", {
              className: "events-delivery-badge",
              text: `Delivery: ${delivery}`,
            })
          )
        );
        if (!isPaired && caveatText) {
          centerCard.appendChild(el("div", { className: "events-caveat-note", text: caveatText }));
        }

        tbody.appendChild(el("tr", {},
          el("td", {}, el("div", { className: "events-flow-cell" }, renderPersistenceLocationList(ev.producers, repoRoot, modByPath))),
          el("td", {}, centerCard),
          el("td", {}, el("div", { className: "events-flow-cell" }, renderPersistenceLocationList(ev.handlers, repoRoot, modByPath)))
        ));
      }
    }

    // Populate unresolved dynamic topics table.
    clear(dynTbody);
    if (!info.unresolvedDynamic.length) {
      dynTbody.appendChild(el("tr", {},
        el("td", { colspan: "3", className: "empty-copy", text: "No unresolved dynamic event topics." })
      ));
    } else {
      for (const item of info.unresolvedDynamic) {
        if (!item || typeof item !== "object") continue;
        const loc = item.file ? (item.line ? `${item.file}:${item.line}` : String(item.file)) : "—";
        const modFn = [item.module || "", item.function || ""].filter(Boolean).join(".");
        dynTbody.appendChild(el("tr", {},
          el("td", { className: "mono", text: loc }),
          el("td", { className: "mono", text: modFn || "—" }),
          el("td", { className: "mono", text: String(item.expression || "—") })
        ));
      }
    }
  }

  function renderErrorLocationLink(filePath, lineNum, label, repoRoot, modByPath) {
    const safePath = String(filePath || "");
    const safeLine = Number(lineNum || 0);
    const text = label || (safePath ? (safeLine > 0 ? `${safePath}:${safeLine}` : safePath) : "—");
    const href = repoRoot && safePath && safeLine > 0 ? buildSafeEditorHref(repoRoot, safePath, safeLine) : "";
    if (href) {
      return el("a", { className: "mono link-btn", href, text });
    }
    const mod = modByPath ? modByPath.get(safePath) : null;
    const btn = el("button", { type: "button", className: "btn btn-sm mono", text });
    if (mod) {
      btn.addEventListener("click", () => selectEntity(mod.id, "module", { switchToInspector: true }));
    } else {
      btn.disabled = true;
    }
    return btn;
  }

  function renderErrorPropagationInspectorSection(body, sel, commit, repoRoot) {
    const info = collectErrorsMapSummary(commit);
    if (!info.available) return;
    const modByPath = new Map(((commit && commit.modules) || []).map((m) => [m.repo_path || m.path || "", m]));
    const section = el("div", { className: "insp-section" },
      el("h4", { className: "insp-section-title", text: "Error Propagation" })
    );

    if (sel.kind === "module") {
      const mod = (commit.modules || []).find((m) => m.id === sel.id || m.module_name === sel.id);
      const es = mod && mod.error_summary && typeof mod.error_summary === "object" ? mod.error_summary : {};
      section.appendChild(el("div", { className: "pill-list" },
        el("span", { className: "errors-badge-ast", text: `AST Raises: ${Number(es.raises_count ?? es.raise_count ?? 0)}` }),
        el("span", { className: "errors-badge-doc", text: `Docstring Raises: ${Number(es.docstring_raise_count || 0)}` }),
        el("span", { className: "pill pill-teal", text: `Catches: ${Number(es.catches_count ?? es.catch_count ?? 0)}` }),
        Number(es.broad_catch_count || 0) > 0
          ? el("span", { className: "errors-badge-broad", text: `Broad: ${Number(es.broad_catch_count || 0)}` })
          : el("span", { className: "pill pill-slate", text: "Broad: 0" })
      ));
      const modName = mod ? String(mod.module_name || "") : "";
      const modFns = Object.entries(info.byFunction).filter(([, rec]) => rec && rec.module === modName);
      const astList = [];
      const docList = [];
      for (const [, rec] of modFns) {
        const rPath = rec.path || rec.file || "";
        for (const r of (rec.ast_raises || [])) astList.push(`${r.exc_type || r.type || "raise"} (${rPath}:${r.lineno ?? r.line ?? "?"})`);
        for (const d of (rec.docstring_raises || [])) docList.push(String(d));
      }
      section.appendChild(el("div", { className: "insp-error-subsection" },
        el("div", { className: "insp-subsection-label", text: "AST Raises" }),
        el("div", { className: "mono events-caveat-note", text: astList.length ? astList.join(", ") : "None observed in AST" })
      ));
      section.appendChild(el("div", { className: "insp-error-subsection" },
        el("div", { className: "insp-subsection-label", text: "Docstring Raises" }),
        el("div", { className: "mono events-caveat-note", text: docList.length ? Array.from(new Set(docList)).join(", ") : "None declared in docstrings" })
      ));
      body.appendChild(section);
      return;
    }

    const sym = sel.data || {};
    const qual = String(sym.qualname || sym.id || sym.name || "");
    const rec = info.byFunction[qual] || Object.entries(info.byFunction).find(([k]) => k === qual || k.endsWith(`.${qual}`))?.[1];
    if (!rec) {
      const analyzedFns = Object.keys(info.byFunction || {}).length;
      body.appendChild(el("div", {
        className: "insp-section insp-zero-line",
        text: `Errors: 0 collected · ${analyzedFns} functions analyzed`,
      }));
      return;
    }

    const astRaises = Array.isArray(rec.ast_raises) ? rec.ast_raises : [];
    const docRaises = Array.isArray(rec.docstring_raises) ? rec.docstring_raises : [];
    const catches = Array.isArray(rec.catches) ? rec.catches : [];
    const calledRaises = Array.isArray(rec.called_declared_raises) ? rec.called_declared_raises : [];
    const recPath = rec.path || rec.file || "";

    section.appendChild(el("div", { className: "insp-error-subsection" },
      el("div", { className: "insp-subsection-label", text: `AST Raises (${astRaises.length})` }),
      astRaises.length
        ? el("div", { className: "pill-list" }, astRaises.map((r) => renderErrorLocationLink(recPath, r.lineno ?? r.line, `${r.exc_type || r.type || "bare raise"}:${r.lineno ?? r.line ?? "?"}`, repoRoot, modByPath)))
        : el("span", { className: "empty-copy", text: "None observed in AST" })
    ));

    section.appendChild(el("div", { className: "insp-error-subsection" },
      el("div", { className: "insp-subsection-label", text: `Docstring Raises (${docRaises.length})` }),
      docRaises.length
        ? el("div", { className: "pill-list" }, docRaises.map((d) => el("span", { className: "errors-badge-doc", text: String(d) })))
        : el("span", { className: "empty-copy", text: "None declared in docstrings" })
    ));

    if (catches.length) {
      section.appendChild(el("div", { className: "insp-error-subsection" },
        el("div", { className: "insp-subsection-label", text: `Catches (${catches.length})` }),
        el("div", { className: "errors-catch-list" }, catches.map((c) => el("div", { className: "errors-catch-item" },
          el("span", {
            className: c.is_broad ? "errors-badge-broad" : "pill pill-teal",
            text: `${((c.exc_types && c.exc_types.length ? c.exc_types : c.types) || ["bare"]).join(", ")} · ${c.behavior || "other"}`,
          }),
          c.factual_summary ? el("span", { className: "events-caveat-note", text: String(c.factual_summary) }) : null
        )))
      ));
    }

    if (calledRaises.length) {
      section.appendChild(el("div", { className: "insp-error-subsection" },
        el("div", { className: "insp-subsection-label", text: `Called Declared Raises (${calledRaises.length})` }),
        el("div", { className: "errors-catch-list" }, calledRaises.map((cr) => {
          const typesStr = cr.exc_type ? String(cr.exc_type) : (cr.types || []).join(", ");
          const lineSuffix = (cr.lineno ?? cr.line) ? ` (line ${cr.lineno ?? cr.line})` : "";
          return el("div", { className: "mono events-caveat-note", text: `${cr.callee}: ${typesStr}${lineSuffix}` });
        }))
      ));
    }

    body.appendChild(section);
  }

  function renderConcurrencyInspectorSection(body, sel, commit, repoRoot) {
    const info = collectConcurrencyMapSummary(commit);
    if (!info.available) return;
    const mod = (commit.modules || []).find((m) => m.id === sel.id || m.module_name === sel.id);
    if (!mod) return;
    const modName = String(mod.module_name || "");
    const rec = info.byModule[modName] || {};
    const cs = mod.concurrency_summary && typeof mod.concurrency_summary === "object" ? mod.concurrency_summary : rec;
    const modByPath = new Map(((commit && commit.modules) || []).map((m) => [m.repo_path || m.path || "", m]));

    const section = el("div", { className: "insp-section" },
      el("h4", { className: "insp-section-title", text: "Concurrency" }),
      el("div", { className: "events-caveat-note", text: info.caveat })
    );

    const flags = [];
    if (cs.has_async) flags.push(el("span", { className: "concurrency-flag-badge", text: "⚡ async" }));
    if (cs.has_threads) flags.push(el("span", { className: "concurrency-flag-badge", text: "⇶ threads" }));
    if (cs.has_processes) flags.push(el("span", { className: "concurrency-flag-badge", text: "⇶ processes" }));
    if (cs.has_locks) flags.push(el("span", { className: "concurrency-flag-badge", text: "🔒 locks" }));
    if (cs.has_shared_mutable_state) flags.push(el("span", { className: "concurrency-shared-badge", text: "◈ shared mutable state" }));
    const markers = Array.isArray(rec.markers) ? rec.markers : [];
    const shared = Array.isArray(rec.shared_states) ? rec.shared_states : [];
    if (!flags.length && !markers.length && !shared.length) {
      const analyzedMods = Object.keys(info.byModule || {}).length;
      body.appendChild(el("div", {
        className: "insp-section insp-zero-line",
        text: `Concurrency: 0 collected · ${analyzedMods} modules analyzed`,
      }));
      return;
    }
    section.appendChild(el("div", { className: "pill-list" }, flags.length ? flags : [el("span", { className: "pill pill-slate", text: "No static markers" })]));

    if (markers.length) {
      section.appendChild(el("div", { className: "insp-conc-subsection" },
        el("div", { className: "insp-subsection-label", text: `Markers (${markers.length})` }),
        el("div", { className: "persistence-loc-list" }, markers.map((mk) => {
          const mkLine = mk.lineno ?? mk.line ?? 0;
          return renderErrorLocationLink(
            mod.repo_path || mod.path || "",
            mkLine,
            `[${mk.kind}] ${mk.symbol || mk.api || ""} (:${mkLine})`,
            repoRoot,
            modByPath
          );
        }))
      ));
    }
    if (shared.length) {
      section.appendChild(el("div", { className: "insp-conc-subsection" },
        el("div", { className: "insp-subsection-label", text: `Shared Mutable State (${shared.length})` }),
        el("div", { className: "errors-catch-list" }, shared.map((st) => el("div", { className: "errors-catch-item" },
          el("span", { className: "concurrency-shared-badge", text: `${st.name} (${st.scope})` }),
          el("span", {
            className: "events-caveat-note",
            text: `Readers: ${(st.readers || []).length} · Writers: ${(st.writers || []).length} · Nearby sync: ${(st.nearby_sync || []).join(", ") || "none"}`,
          })
        )))
      ));
    }

    body.appendChild(section);
  }

  function renderErrorsPane() {
    const commit = getActiveCommit();
    const bannerEl = document.getElementById("errors-caveat-banner");
    const pillsEl = document.getElementById("errors-summary-pills");
    const fnTbody = document.getElementById("errors-functions-tbody");
    const broadTbody = document.getElementById("errors-broad-tbody");
    const hierTbody = document.getElementById("errors-hierarchy-tbody");
    const unresTbody = document.getElementById("errors-unresolved-tbody");
    if (!fnTbody || !broadTbody || !hierTbody || !unresTbody) return;

    const info = collectErrorsMapSummary(commit);
    const repoRoot = (payload && payload.repo_root) ? String(payload.repo_root) : "";
    const modByPath = new Map(((commit && commit.modules) || []).map((m) => [m.repo_path || m.path || "", m]));

    if (bannerEl) bannerEl.textContent = info.caveat;
    if (pillsEl) {
      clear(pillsEl);
      const s = info.summary;
      pillsEl.appendChild(el("span", { className: "pill pill-indigo", text: `Total Raises: ${s.functions_with_raises}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-teal", text: `Total Catches: ${s.functions_with_catches}` }));
      pillsEl.appendChild(el("span", { className: s.broad_catch_count > 0 ? "pill pill-rose" : "pill pill-slate", text: `Broad Catches: ${s.broad_catch_count}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-purple", text: `Exception Classes: ${s.exception_classes}` }));
      pillsEl.appendChild(el("span", { className: s.unresolved_external_count > 0 ? "pill pill-amber" : "pill pill-slate", text: `Unresolved External: ${s.unresolved_external_count}` }));
    }

    // Filter function propagation entries by mode and search text.
    const filterKey = state.errorsFilter || "all";
    const q = String(state.errorsSearchQuery || "").trim().toLowerCase();
    const fnEntries = Object.entries(info.byFunction).filter(([qual, rec]) => {
      if (!rec || typeof rec !== "object") return false;
      const astR = Array.isArray(rec.ast_raises) ? rec.ast_raises : [];
      const docR = Array.isArray(rec.docstring_raises) ? rec.docstring_raises : [];
      const cats = Array.isArray(rec.catches) ? rec.catches : [];
      if (filterKey === "broad_catches" && !cats.some((c) => c && c.is_broad)) return false;
      if (filterKey === "conversions" && !cats.some((c) => c && (c.behavior === "wrap" || c.behavior === "translate" || c.behavior === "convert"))) return false;
      if (filterKey === "docstring_vs_ast") {
        const astSet = new Set(astR.map((r) => String(r.exc_type || r.type || "")).filter(Boolean));
        const docSet = new Set(docR.map((d) => String(d || "")).filter(Boolean));
        const same = astSet.size === docSet.size && [...astSet].every((x) => docSet.has(x));
        if (same) return false;
      }
      if (q) {
        const hay = [
          qual,
          rec.module || "",
          rec.path || rec.file || "",
          astR.map((r) => r.exc_type || r.type || "").join(" "),
          docR.join(" "),
          cats.map((c) => `${((c.exc_types && c.exc_types.length ? c.exc_types : c.types) || []).join(" ")} ${c.behavior || ""} ${c.factual_summary || ""}`).join(" "),
        ].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    clear(fnTbody);
    if (!fnEntries.length) {
      fnTbody.appendChild(el("tr", {}, el("td", {
        colspan: "5",
        className: "empty-copy",
        text: info.available ? "No function error propagation records match the current filters." : "Errors map unavailable for this snapshot.",
      })));
    } else {
      for (const [qual, rec] of fnEntries) {
        const astR = Array.isArray(rec.ast_raises) ? rec.ast_raises : [];
        const docR = Array.isArray(rec.docstring_raises) ? rec.docstring_raises : [];
        const cats = Array.isArray(rec.catches) ? rec.catches : [];
        const called = Array.isArray(rec.called_declared_raises) ? rec.called_declared_raises : [];
        const recPath = rec.path || rec.file || "";
        const recLine = rec.lineno ?? rec.line ?? 0;

        const catchCell = el("td", {});
        if (!cats.length) {
          catchCell.appendChild(el("span", { className: "empty-copy", text: "None" }));
        } else {
          const list = el("div", { className: "errors-catch-list" });
          for (const c of cats) {
            const cTypes = (c.exc_types && c.exc_types.length ? c.exc_types : c.types) || ["bare"];
            const cLine = c.lineno ?? c.line ?? "?";
            list.appendChild(el("div", { className: "errors-catch-item" },
              el("span", {
                className: c.is_broad ? "errors-badge-broad" : "pill pill-teal",
                text: `${cTypes.join(", ")} · ${c.behavior || "other"} (:${cLine})`,
              }),
              c.factual_summary ? el("span", { className: "events-caveat-note", text: String(c.factual_summary) }) : null
            ));
          }
          catchCell.appendChild(list);
        }

        fnTbody.appendChild(el("tr", {},
          el("td", {}, renderErrorLocationLink(recPath, recLine, `${qual} (${recPath || rec.module || "?"}:${recLine})`, repoRoot, modByPath)),
          el("td", {}, astR.length ? el("div", { className: "pill-list" }, astR.map((r) => el("span", { className: "errors-badge-ast", text: `${r.exc_type || r.type || "bare"}:${r.lineno ?? r.line ?? "?"}` }))) : el("span", { className: "empty-copy", text: "—" })),
          el("td", {}, docR.length ? el("div", { className: "pill-list" }, docR.map((d) => el("span", { className: "errors-badge-doc", text: String(d) }))) : el("span", { className: "empty-copy", text: "—" })),
          catchCell,
          el("td", { className: "mono", text: called.length ? called.map((cr) => `${cr.callee}: ${cr.exc_type || (cr.types || []).join("/")}`).join("; ") : "—" })
        ));
      }
    }

    // Populate broad catches factual table with clickable file:line links.
    clear(broadTbody);
    if (!info.broadCatches.length) {
      broadTbody.appendChild(el("tr", {}, el("td", { colspan: "4", className: "empty-copy", text: "No broad catches detected." })));
    } else {
      for (const bc of info.broadCatches) {
        if (!bc || typeof bc !== "object") continue;
        const bcPath = bc.path || bc.file || "";
        const bcLine = bc.lineno ?? bc.line ?? 0;
        const bcTypes = (bc.exc_types && bc.exc_types.length ? bc.exc_types : bc.types) || ["bare"];
        const bcFn = bc.fn_id || [bc.module || "", bc.function || ""].filter(Boolean).join(".") || "—";
        broadTbody.appendChild(el("tr", {},
          el("td", {}, renderErrorLocationLink(bcPath, bcLine, `${bcPath}:${bcLine}`, repoRoot, modByPath)),
          el("td", { className: "mono", text: String(bcFn) }),
          el("td", {}, el("span", { className: "errors-badge-broad", text: bcTypes.join(", ") })),
          el("td", { className: "mono", text: String(bc.behavior || "other") })
        ));
      }
    }

    // Populate exception hierarchy table.
    clear(hierTbody);
    const hierEntries = Object.entries(info.exceptionHierarchy);
    if (!hierEntries.length) {
      hierTbody.appendChild(el("tr", {}, el("td", { colspan: "2", className: "empty-copy", text: "No custom exception hierarchy detected." })));
    } else {
      for (const [base, subs] of hierEntries) {
        hierTbody.appendChild(el("tr", {},
          el("td", { className: "mono", text: String(base) }),
          el("td", { className: "mono", text: Array.isArray(subs) && subs.length ? subs.join(", ") : "—" })
        ));
      }
    }

    // Populate unresolved external callees table.
    clear(unresTbody);
    if (!info.unresolvedExternal.length) {
      unresTbody.appendChild(el("tr", {}, el("td", { colspan: "3", className: "empty-copy", text: "No unresolved external callees recorded." })));
    } else {
      for (const item of info.unresolvedExternal) {
        if (!item || typeof item !== "object") continue;
        unresTbody.appendChild(el("tr", {},
          el("td", {}, renderErrorLocationLink(item.file, item.line, `${item.file}:${item.line}`, repoRoot, modByPath)),
          el("td", { className: "mono", text: [item.module || "", item.function || ""].filter(Boolean).join(".") || "—" }),
          el("td", { className: "mono", text: String(item.callee || "—") })
        ));
      }
    }
  }

  function renderConcurrencyPane() {
    const commit = getActiveCommit();
    const bannerEl = document.getElementById("concurrency-caveat-banner");
    const pillsEl = document.getElementById("concurrency-summary-pills");
    const markersTbody = document.getElementById("concurrency-markers-tbody");
    const sharedTbody = document.getElementById("concurrency-shared-tbody");
    if (!markersTbody || !sharedTbody) return;

    const info = collectConcurrencyMapSummary(commit);
    const repoRoot = (payload && payload.repo_root) ? String(payload.repo_root) : "";
    const modByName = new Map(((commit && commit.modules) || []).map((m) => [m.module_name || "", m]));
    const modByPath = new Map(((commit && commit.modules) || []).map((m) => [m.repo_path || m.path || "", m]));

    if (bannerEl) bannerEl.textContent = info.caveat;
    if (pillsEl) {
      clear(pillsEl);
      const s = info.summary;
      pillsEl.appendChild(el("span", { className: "pill pill-slate", text: `Modules: ${s.total_modules}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-indigo", text: `Async: ${s.async_modules}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-amber", text: `Threads: ${s.thread_modules}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-amber", text: `Processes: ${s.process_modules}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-teal", text: `Locks: ${s.lock_modules}` }));
      pillsEl.appendChild(el("span", { className: s.total_shared_states > 0 ? "pill pill-rose" : "pill pill-slate", text: `Shared States: ${s.total_shared_states}` }));
    }

    const kinds = state.concurrencyKinds || { async: true, thread: true, process: true, lock: true, shared: true };
    const q = String(state.concurrencySearchQuery || "").trim().toLowerCase();

    // Populate concurrency markers table filtered by checkboxes and search.
    const markerRows = [];
    for (const [modName, rec] of Object.entries(info.byModule)) {
      if (!rec || typeof rec !== "object") continue;
      const mod = modByName.get(modName);
      const filePath = rec.path || (mod ? (mod.repo_path || mod.path || "") : "");
      for (const mk of (rec.markers || [])) {
        if (!mk || typeof mk !== "object") continue;
        const k = String(mk.kind || "");
        if (k === "async" && !kinds.async) continue;
        if (k === "thread" && !kinds.thread) continue;
        if (k === "process" && !kinds.process) continue;
        if (k === "lock" && !kinds.lock) continue;
        if (q) {
          const hay = `${modName} ${k} ${mk.symbol || mk.api || ""} ${filePath}`.toLowerCase();
          if (!hay.includes(q)) continue;
        }
        markerRows.push({ modName, filePath, kind: k, symbol: mk.symbol || mk.api || "", line: mk.lineno ?? mk.line ?? 0 });
      }
    }

    clear(markersTbody);
    if (!markerRows.length) {
      markersTbody.appendChild(el("tr", {}, el("td", {
        colspan: "4",
        className: "empty-copy",
        text: info.available ? "No concurrency markers match the current filters." : "Concurrency map unavailable for this snapshot.",
      })));
    } else {
      for (const row of markerRows) {
        markersTbody.appendChild(el("tr", {},
          el("td", { className: "mono", text: row.modName }),
          el("td", {}, el("span", { className: "concurrency-flag-badge", text: row.kind })),
          el("td", { className: "mono", text: String(row.symbol) }),
          el("td", {}, renderErrorLocationLink(row.filePath, row.line, `${row.filePath || row.modName}:${row.line}`, repoRoot, modByPath))
        ));
      }
    }

    // Populate shared mutable state table with readers, writers, and nearby sync primitives.
    const sharedRows = [];
    if (kinds.shared) {
      for (const [modName, rec] of Object.entries(info.byModule)) {
        if (!rec || typeof rec !== "object") continue;
        for (const st of (rec.shared_states || [])) {
          if (!st || typeof st !== "object") continue;
          if (q) {
            const hay = `${modName} ${st.name || ""} ${st.scope || ""} ${st.file || ""} ${(st.nearby_sync || []).join(" ")}`.toLowerCase();
            if (!hay.includes(q)) continue;
          }
          sharedRows.push({ modName, st });
        }
      }
    }

    clear(sharedTbody);
    if (!sharedRows.length) {
      sharedTbody.appendChild(el("tr", {}, el("td", {
        colspan: "6",
        className: "empty-copy",
        text: info.available ? "No shared mutable states match the current filters." : "Concurrency map unavailable for this snapshot.",
      })));
    } else {
      for (const { modName, st } of sharedRows) {
        const readersText = (st.readers || []).map((r) => `${r.fn || r.function || "?"}:${r.lineno ?? r.line ?? "?"}`).join(", ");
        const writersText = (st.writers || []).map((w) => `${w.fn || w.function || "?"}:${w.lineno ?? w.line ?? "?"}`).join(", ");
        const syncText = (st.nearby_sync || []).join(", ");
        const stPath = st.path || st.file || "";
        const stLine = st.lineno ?? st.line ?? 0;
        sharedTbody.appendChild(el("tr", {},
          el("td", {}, el("span", { className: "concurrency-shared-badge", text: String(st.name || "") })),
          el("td", { text: String(st.scope || "module") }),
          el("td", {}, renderErrorLocationLink(stPath, stLine, `${stPath || modName}:${stLine}`, repoRoot, modByPath)),
          el("td", { className: "mono", text: readersText || "—" }),
          el("td", { className: "mono", text: writersText || "—" }),
          el("td", { className: "mono", text: syncText || "none observed" })
        ));
      }
    }
  }

  function renderOwnershipInspectorSection(body, sel, commit, repoRoot) {
    const info = collectOwnershipMapSummary(commit);
    if (!info.available && !(sel && sel.data && sel.data.ownership)) return;
    const modByPath = new Map(((commit && commit.modules) || []).map((m) => [m.repo_path || m.path || "", m]));

    let own = null;
    if (sel.kind === "context") {
      const ctx = (commit.contexts || []).find((c) => c.id === sel.id || c.name === sel.id);
      own = (ctx && ctx.ownership) || info.byContext[sel.id] || null;
    } else if (sel.kind === "module") {
      const mod = (commit.modules || []).find((m) => m.id === sel.id || m.module_name === sel.id);
      own = (mod && mod.ownership) || (mod && info.byModule[mod.module_name]) || info.byModule[sel.id] || null;
    }
    if (!own || typeof own !== "object") return;

    const declaredOwners = Array.isArray(own.declared_owners) ? own.declared_owners : [];
    const sources = Array.isArray(own.declaration_sources) ? own.declaration_sources : [];
    const hasDeclared = Boolean(own.has_declared_owner || declaredOwners.length > 0);
    const periodKey = state.ownershipPeriod || "all";
    const winKey = periodKey === "recent_20" ? "authorship_recent_20" : (periodKey === "recent_90d" ? "authorship_recent_90d" : "authorship_all");
    const winSummary = formatAuthorshipWindowSummary(own[winKey]);

    const section = el("div", { className: "insp-section" },
      el("h4", { className: "insp-section-title", text: "Ownership (N9)" }),
      el("div", { className: "events-caveat-note", text: "Commit authorship != declared ownership. Zero competence, availability, or intent inference." })
    );

    // 1. Declared Owner (strictly separated from git authorship).
    const declChildren = [
      hasDeclared
        ? el("span", { className: "ownership-badge-declared", text: `[OWNED] ${declaredOwners.join(", ")}` })
        : el("span", { className: "ownership-badge-undeclared", text: "[UNDECLARED] No declared owner" }),
    ];
    for (const src of sources) {
      if (!src) continue;
      const srcLine = Number(src.line || 0);
      const srcLabel = `${src.source_kind || "source"}: ${src.file || ""}${srcLine > 0 ? ":" + srcLine : ""}`;
      declChildren.push(renderErrorLocationLink(src.file || "", srcLine, srcLabel, repoRoot, modByPath));
    }
    section.appendChild(el("div", { className: "insp-ownership-subsection" },
      el("div", { className: "insp-subsection-label", text: "Declared Owner" }),
      el("div", { className: "insp-ownership-row" }, declChildren)
    ));

    // 2. Recent Historical Authors (period + denominator).
    const authorNodes = [
      el("div", { className: "mono", text: winSummary.text }),
    ];
    for (const a of winSummary.authors.slice(0, 5)) {
      if (!a) continue;
      const botTag = a.is_bot ? " [bot]" : "";
      authorNodes.push(el("div", {
        className: "events-caveat-note",
        text: `${a.author}${botTag}: ${a.commits}/${winSummary.denominator} (${a.share_pct}%)`,
      }));
    }
    section.appendChild(el("div", { className: "insp-ownership-subsection" },
      el("div", { className: "insp-subsection-label", text: `Recent Historical Authors (${winSummary.label}, n=${winSummary.denominator})` }),
      el("div", { className: "insp-ownership-row" }, authorNodes)
    ));

    // 3. Last Author.
    const lastAuthor = own.last_author ? String(own.last_author) : "—";
    const lastSha = own.last_touch_sha ? String(own.last_touch_sha).slice(0, 7) : "";
    section.appendChild(el("div", { className: "insp-ownership-subsection" },
      el("div", { className: "insp-subsection-label", text: "Last Author" }),
      el("div", { className: "mono", text: lastSha ? `${lastAuthor} · ${lastSha}` : lastAuthor })
    ));

    body.appendChild(section);
  }

  function renderOwnershipPane() {
    const commit = getActiveCommit();
    const bannerEl = document.getElementById("ownership-caveat-banner");
    const pillsEl = document.getElementById("ownership-summary-pills");
    const maintListEl = document.getElementById("ownership-maintainers-list");
    const tbody = document.getElementById("ownership-tbody");
    if (!tbody) return;

    const info = collectOwnershipMapSummary(commit);
    if (bannerEl) {
      bannerEl.textContent = info.caveats.join(" ");
    }

    if (pillsEl) {
      clear(pillsEl);
      pillsEl.appendChild(el("span", { className: "pill pill-teal", text: `Declared Contexts: ${info.summary.declared_contexts}/${info.summary.total_contexts}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-amber", text: `Undeclared Contexts: ${info.summary.undeclared_contexts}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-teal", text: `Declared Modules: ${info.summary.declared_modules}/${info.summary.total_modules}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-amber", text: `Undeclared Modules: ${info.summary.undeclared_modules}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-slate", text: `Authors: ${info.summary.distinct_commit_authors}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-slate", text: `Bot commits: ${info.summary.bot_commit_count}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-slate", text: `Squash/Import: ${info.summary.squash_or_import_commit_count}` }));
      if (info.codeownersFile) {
        pillsEl.appendChild(el("span", { className: "pill pill-blue", text: `${info.codeownersFile} (${info.codeownersRuleCount} rules)` }));
      }
    }

    if (maintListEl) {
      clear(maintListEl);
      if (!info.packageMaintainers.length) {
        maintListEl.appendChild(el("span", { className: "pill pill-slate", text: "No package manifest maintainers declared." }));
      } else {
        for (const m of info.packageMaintainers) {
          if (!m) continue;
          const label = `${m.role || "maintainer"}: ${m.name || "unknown"} (${m.file || m.source_kind || ""})`;
          maintListEl.appendChild(el("span", { className: "pill pill-blue", text: label }));
        }
      }
    }

    const periodKey = state.ownershipPeriod || "all";
    const winKey = periodKey === "recent_20" ? "authorship_recent_20" : (periodKey === "recent_90d" ? "authorship_recent_90d" : "authorship_all");
    const filter = state.ownershipFilter || "all";
    const q = String(state.ownershipSearchQuery || "").trim().toLowerCase();
    const repoRoot = getRepoRootPath();
    const modByPath = new Map(((commit && commit.modules) || []).map((m) => [m.repo_path || m.path || "", m]));

    const rows = [];
    for (const [ctxId, own] of Object.entries(info.byContext)) {
      if (!own || typeof own !== "object") continue;
      rows.push({ kind: "context", id: ctxId, label: ctxId, own });
    }
    for (const [modName, own] of Object.entries(info.byModule)) {
      if (!own || typeof own !== "object") continue;
      rows.push({ kind: "module", id: modName, label: modName, own });
    }

    const filtered = rows.filter((row) => {
      const hasDecl = Boolean(row.own.has_declared_owner || (Array.isArray(row.own.declared_owners) && row.own.declared_owners.length > 0));
      if (filter === "declared" && !hasDecl) return false;
      if (filter === "undeclared" && hasDecl) return false;
      if (!q) return true;
      const hay = [
        row.kind,
        row.label,
        ...(Array.isArray(row.own.declared_owners) ? row.own.declared_owners : []),
        row.own.last_author || "",
        row.own.last_touch_sha || "",
        ...((row.own[winKey] && Array.isArray(row.own[winKey].authors)) ? row.own[winKey].authors.map((a) => a && a.author) : []),
      ].join(" ").toLowerCase();
      return hay.includes(q);
    });

    clear(tbody);
    if (!filtered.length) {
      tbody.appendChild(el("tr", {}, el("td", {
        colSpan: 5,
        className: "empty-copy",
        text: info.available ? "No ownership entries match the current filters." : "Ownership map unavailable for this snapshot.",
      })));
      return;
    }

    for (const row of filtered) {
      const own = row.own;
      const declaredOwners = Array.isArray(own.declared_owners) ? own.declared_owners : [];
      const hasDecl = Boolean(own.has_declared_owner || declaredOwners.length > 0);
      const sources = Array.isArray(own.declaration_sources) ? own.declaration_sources : [];
      const winSummary = formatAuthorshipWindowSummary(own[winKey]);
      const lastAuthor = own.last_author ? String(own.last_author) : "—";
      const lastSha = own.last_touch_sha ? String(own.last_touch_sha).slice(0, 7) : "";
      const rowCaveats = Array.isArray(own.caveats) ? own.caveats.join(" · ") : "";

      const entityCell = el("td", {},
        el("button", {
          type: "button",
          className: "btn btn-sm mono",
          text: `${row.kind === "context" ? "[CTX] " : ""}${row.label}`,
          onClick: () => selectEntity(row.id, row.kind, { switchToInspector: true }),
        })
      );

      const declChildren = [
        hasDecl
          ? el("span", { className: "ownership-badge-declared", text: `[OWNED] ${declaredOwners.join(", ")}` })
          : el("span", { className: "ownership-badge-undeclared", text: "[UNDECLARED]" }),
      ];
      for (const src of sources) {
        if (!src) continue;
        const srcLine = Number(src.line || 0);
        const srcLabel = `${src.file || ""}${srcLine > 0 ? ":" + srcLine : ""}`;
        declChildren.push(renderErrorLocationLink(src.file || "", srcLine, srcLabel, repoRoot, modByPath));
      }
      const declCell = el("td", {}, el("div", { className: "errors-catch-list" }, declChildren));

      const authCell = el("td", { className: "mono", text: winSummary.text });
      const lastCell = el("td", { className: "mono", text: lastSha ? `${lastAuthor} · ${lastSha}` : lastAuthor });
      const caveatCell = el("td", { className: "events-caveat-note", text: rowCaveats || "—" });

      tbody.appendChild(el("tr", {}, entityCell, declCell, authCell, lastCell, caveatCell));
    }
  }

  function renderDuplicationCompareViewer(group, commit, repoRoot) {
    const card = document.getElementById("duplication-compare-card");
    if (!card) return;
    if (!group || !Array.isArray(group.occurrences) || !group.occurrences.length) {
      card.hidden = true;
      return;
    }

    const occs = group.occurrences;
    const modByPath = new Map(((commit && commit.modules) || []).map((m) => [m.repo_path || m.path || "", m]));
    const idxA = clamp(Number(state.duplicationOccIdxA || 0), 0, occs.length - 1);
    const idxB = clamp(Number(state.duplicationOccIdxB ?? (occs.length > 1 ? 1 : 0)), 0, occs.length - 1);
    state.duplicationOccIdxA = idxA;
    state.duplicationOccIdxB = idxB;

    const titleEl = document.getElementById("dup-compare-title");
    if (titleEl) {
      titleEl.textContent = `Clone Group ${group.group_id} · ${group.clone_kind} (${Math.round(Number(group.similarity || 0) * 100)}%)`;
    }

    const selA = document.getElementById("dup-occ-select-a");
    const selB = document.getElementById("dup-occ-select-b");
    const populateSelect = (sel, selectedIdx) => {
      if (!sel) return;
      clear(sel);
      occs.forEach((occ, i) => {
        const range = `${occ.start_line ?? "?"}-${occ.end_line ?? "?"}`;
        sel.appendChild(el("option", {
          value: String(i),
          text: `${occ.file || occ.module}:${range} (${occ.symbol || "unit"})`,
        }));
      });
      sel.value = String(selectedIdx);
    };
    populateSelect(selA, idxA);
    populateSelect(selB, idxB);

    const renderSide = (occ, linkElId, preElId) => {
      const linkEl = document.getElementById(linkElId);
      const preEl = document.getElementById(preElId);
      if (linkEl) {
        clear(linkEl);
        const startLine = Number(occ.start_line || 0);
        const endLine = Number(occ.end_line || startLine);
        const label = `${occ.file || occ.module}:${startLine}-${endLine}`;
        linkEl.appendChild(renderErrorLocationLink(occ.file || "", startLine, label, repoRoot, modByPath));
      }
      if (preEl) {
        preEl.textContent = occ.snippet !== undefined && occ.snippet !== null ? String(occ.snippet) : "";
      }
    };

    renderSide(occs[idxA], "dup-link-left", "dup-code-left");
    renderSide(occs[idxB], "dup-link-right", "dup-code-right");
    card.hidden = false;
  }

  function renderDuplicationPane() {
    const commit = getActiveCommit();
    const bannerEl = document.getElementById("duplication-caveat-banner");
    const threshEl = document.getElementById("duplication-thresholds-info");
    const pillsEl = document.getElementById("duplication-summary-pills");
    const exclEl = document.getElementById("duplication-excluded-summary");
    const tbody = document.getElementById("duplication-groups-tbody");
    if (!tbody) return;

    const info = collectDuplicationMapSummary(commit);
    if (bannerEl) {
      bannerEl.textContent = info.caveats.join(" ");
    }
    if (threshEl) {
      threshEl.textContent = `Rules v${info.rulesVersion} · min_lines=${info.thresholds.min_lines} · min_ast_nodes=${info.thresholds.min_ast_nodes} · approx_similarity_threshold=${info.thresholds.approx_similarity_threshold}`;
    }
    if (pillsEl) {
      clear(pillsEl);
      pillsEl.appendChild(el("span", { className: "pill pill-blue", text: `Groups: ${info.summary.total_groups}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-slate", text: `exact: ${info.summary.exact_groups}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-slate", text: `renamed_identifiers: ${info.summary.renamed_groups}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-slate", text: `structural_approx: ${info.summary.approx_groups}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-teal", text: `Occurrences: ${info.summary.total_occurrences}` }));
      pillsEl.appendChild(el("span", { className: "pill pill-slate", text: `Analyzed: ${info.summary.analyzed_modules} · Unsupported: ${info.summary.unsupported_language_modules}` }));
    }

    const kindFilter = state.duplicationKindFilter || "all";
    const hideGenerated = Boolean(state.duplicationHideGenerated);
    const hideTest = Boolean(state.duplicationHideTest);
    const hideAdapter = Boolean(state.duplicationHideAdapter);

    let excludedCount = 0;
    const filtered = info.groups.filter((g) => {
      if (!g || typeof g !== "object") return false;
      if (kindFilter !== "all" && g.clone_kind !== kindFilter) return false;
      const tags = Array.isArray(g.exclusion_tags) ? g.exclusion_tags : [];
      if (
        (hideGenerated && tags.includes("generated"))
        || (hideTest && tags.includes("test"))
        || (hideAdapter && tags.includes("adapter"))
      ) {
        excludedCount += 1;
        return false;
      }
      return true;
    });

    if (exclEl) {
      exclEl.textContent = `Excluded: ${excludedCount}`;
    }

    clear(tbody);
    if (!filtered.length) {
      tbody.appendChild(el("tr", {}, el("td", {
        colSpan: 7,
        className: "empty-copy",
        text: info.available ? "No clone groups match the current filters." : "Duplication map unavailable for this snapshot.",
      })));
      renderDuplicationCompareViewer(null, commit, getRepoRootPath());
      return;
    }

    for (const g of filtered) {
      const occs = Array.isArray(g.occurrences) ? g.occurrences : [];
      const ctxs = Array.isArray(g.contexts) ? g.contexts : [];
      const tags = Array.isArray(g.exclusion_tags) ? g.exclusion_tags : [];
      const simPct = `${Math.round(Number(g.similarity || 0) * 100)}%`;

      const tr = el("tr", {
        className: g.group_id === state.duplicationSelectedGroupId ? "is-selected" : "",
        style: "cursor: pointer;",
        onClick: () => {
          state.duplicationSelectedGroupId = String(g.group_id || "");
          state.duplicationOccIdxA = 0;
          state.duplicationOccIdxB = occs.length > 1 ? 1 : 0;
          renderDuplicationPane();
        },
      },
        el("td", { className: "mono", text: String(g.group_id || "") }),
        el("td", {}, el("span", { className: "duplication-kind-badge", text: String(g.clone_kind || "") })),
        el("td", { className: "mono", text: simPct }),
        el("td", { className: "mono", text: `${Number(g.line_count || 0)}L / ${Number(g.ast_node_count || 0)} nodes` }),
        el("td", { className: "mono", text: String(occs.length) }),
        el("td", { className: "mono", text: ctxs.join(", ") || "—" }),
        el("td", {}, el("div", { className: "pill-list" }, tags.length ? tags.map((t) => el("span", { className: "duplication-tag-badge", text: String(t) })) : [el("span", { className: "events-caveat-note", text: "none" })]))
      );
      tbody.appendChild(tr);
    }

    const activeGroup = filtered.find((g) => g.group_id === state.duplicationSelectedGroupId) || null;
    renderDuplicationCompareViewer(activeGroup, commit, getRepoRootPath());
  }

  function renderDeliveryPane() {
    const commit = getActiveCommit();
    const info = collectDeliveryMapSummary(commit);
    const repoRoot = getRepoRootPath();
    const modByPath = new Map(((commit && commit.modules) || []).map((m) => [m.repo_path || m.path || "", m]));

    const bannerEl = document.getElementById("delivery-caveat-banner");
    if (bannerEl) {
      bannerEl.textContent = info.caveat;
    }

    const pillsEl = document.getElementById("delivery-summary-pills");
    if (pillsEl) {
      clear(pillsEl);
      const s = info.summary;
      const items = [
        [`Workflows: ${s.workflow_count}`, "pill-blue"],
        [`Jobs: ${s.job_count}`, "pill-slate"],
        [`Steps: ${s.step_count}`, "pill-slate"],
        [`Commands: ${s.command_count}`, "pill-slate"],
        [`Artifacts: ${s.artifact_count}`, "pill-teal"],
        [`Manifest Targets: ${s.manifest_target_count}`, "pill-slate"],
        [`CI Secret Refs: ${s.secret_ref_count}`, "pill-amber"],
      ];
      for (const [text, cls] of items) {
        pillsEl.appendChild(el("span", { className: `pill ${cls}`, text }));
      }
    }

    const execBody = document.getElementById("delivery-execution-body");
    if (execBody) {
      clear(execBody);
      const ex = info.executionResults;
      if (!ex.available) {
        execBody.appendChild(el("span", { className: "pill pill-slate", text: "Execution results unavailable" }));
        execBody.appendChild(el("span", { text: ex.reason }));
      } else {
        execBody.appendChild(el("div", { className: "runtime-provenance-grid" },
          el("span", { text: `Source: ${ex.source || "unknown"}` }),
          el("span", { className: "mono", text: `Commit: ${ex.commit_sha || "undeclared"}` }),
          el("span", { text: `Collected: ${ex.collected_at || "unknown"}` }),
          el("span", { text: `Runs: ${ex.runs.length}` })
        ));
        if (ex.runs.length) {
          const ul = el("ul", { className: "insp-list" });
          for (const run of ex.runs) {
            const label = typeof run === "object" && run !== null
              ? `${run.name || run.workflow || "run"} · ${run.status || run.conclusion || "recorded"}`
              : String(run);
            ul.appendChild(el("li", { text: label }));
          }
          execBody.appendChild(ul);
        }
      }
    }

    const wfEl = document.getElementById("delivery-workflows-container");
    if (wfEl) {
      clear(wfEl);
      if (!info.workflows.length) {
        wfEl.appendChild(el("div", {
          className: "empty-copy",
          text: info.available ? "No CI workflows detected in this snapshot." : "Delivery map unavailable for this snapshot.",
        }));
      } else {
        for (const wf of info.workflows) {
          const triggers = Array.isArray(wf.triggers) && wf.triggers.length ? wf.triggers.join(", ") : "undeclared";
          const card = el("div", { className: "delivery-workflow-card" },
            el("div", { className: "delivery-workflow-header" },
              el("span", { text: `${wf.name || wf.file || "workflow"}` }),
              el("span", { className: "pill pill-slate mono", text: `${wf.file || ""} · triggers: ${triggers}` })
            )
          );
          for (const job of (Array.isArray(wf.jobs) ? wf.jobs : [])) {
            const needs = Array.isArray(job.needs) ? job.needs.filter(Boolean) : [];
            const jobMeta = [
              job.runs_on ? `runs-on: ${job.runs_on}` : "",
              job.environment ? `env: ${job.environment}` : "",
            ].filter(Boolean).join(" · ");
            const rightChildren = [];
            if (needs.length) {
              rightChildren.push(el("span", {
                className: "delivery-needs-badge",
                text: `${job.job_id} needs: ${needs.join(", ")}`,
              }));
            }
            if (job.file) {
              rightChildren.push(renderErrorLocationLink(job.file, Number(job.line || 0), `${job.file}:${job.line || 1}`, repoRoot, modByPath));
            }
            card.appendChild(el("div", { className: "delivery-job-row" },
              el("span", { text: `${job.job_id || "job"}${jobMeta ? ` (${jobMeta})` : ""}` }),
              el("span", { className: "pill-list" }, rightChildren)
            ));
          }
          wfEl.appendChild(card);
        }
      }
    }

    const stagesEl = document.getElementById("delivery-stages-container");
    if (stagesEl) {
      clear(stagesEl);
      const stageMap = new Map();
      for (const st of info.stages) {
        if (!st || !st.stage) continue;
        stageMap.set(String(st.stage), Array.isArray(st.steps) ? st.steps : []);
      }
      for (const stageName of info.stageOrder) {
        const steps = stageMap.get(stageName) || [];
        const card = el("div", { className: "delivery-stage-card" },
          el("div", { className: "delivery-stage-header" },
            el("span", { text: stageName }),
            el("span", { className: "pill pill-slate", text: `${steps.length} step${steps.length === 1 ? "" : "s"}` })
          )
        );
        if (!steps.length) {
          card.appendChild(el("div", { className: "events-caveat-note", text: "No steps classified in this stage." }));
        } else {
          for (const step of steps) {
            const detailChildren = [
              el("span", { text: `${step.workflow || ""}/${step.job_id || ""} · ${step.name || "step"}` }),
            ];
            if (step.command) {
              detailChildren.push(el("code", { className: "delivery-step-cmd", text: String(step.command) }));
            } else if (step.uses) {
              detailChildren.push(el("code", { className: "delivery-step-cmd", text: `uses: ${step.uses}` }));
            }
            const locNode = step.file
              ? renderErrorLocationLink(step.file, Number(step.line || 0), `${step.file}:${step.line || 1}`, repoRoot, modByPath)
              : el("span", { className: "events-caveat-note", text: "unknown location" });
            card.appendChild(el("div", { className: "delivery-step-item" },
              el("div", { className: "pill-list" }, detailChildren),
              locNode
            ));
          }
        }
        stagesEl.appendChild(card);
      }
    }

    const artBody = document.getElementById("delivery-artifacts-tbody");
    if (artBody) {
      clear(artBody);
      if (!info.artifacts.length) {
        artBody.appendChild(el("tr", {}, el("td", { colSpan: 4, className: "empty-cell", text: "No declared artifacts found." })));
      } else {
        for (const a of info.artifacts) {
          artBody.appendChild(el("tr", {},
            el("td", { className: "mono", text: String(a.name || "") }),
            el("td", { className: "mono", text: String(a.path || "") }),
            el("td", { text: `${a.producer_workflow || ""} / ${a.producer_job || ""} / ${a.producer_step || ""}` }),
            el("td", {}, a.file ? renderErrorLocationLink(a.file, Number(a.line || 0), `${a.file}:${a.line || 1}`, repoRoot, modByPath) : el("span", { text: "" }))
          ));
        }
      }
    }

    const targetsBody = document.getElementById("delivery-targets-tbody");
    if (targetsBody) {
      clear(targetsBody);
      if (!info.manifestTargets.length) {
        targetsBody.appendChild(el("tr", {}, el("td", { colSpan: 5, className: "empty-cell", text: "No manifest or Makefile targets found." })));
      } else {
        for (const t of info.manifestTargets) {
          targetsBody.appendChild(el("tr", {},
            el("td", { className: "mono", text: String(t.source || "") }),
            el("td", { text: String(t.kind || "") }),
            el("td", { className: "mono", text: String(t.name || "") }),
            el("td", { className: "mono", text: String(t.value || "") }),
            el("td", {}, t.file ? renderErrorLocationLink(t.file, Number(t.line || 0), `${t.file}:${t.line || 1}`, repoRoot, modByPath) : el("span", { text: "" }))
          ));
        }
      }
    }

    const secretsBody = document.getElementById("delivery-secrets-tbody");
    if (secretsBody) {
      clear(secretsBody);
      if (!info.ciSecretRefs.length) {
        secretsBody.appendChild(el("tr", {}, el("td", { colSpan: 5, className: "empty-cell", text: "No CI secret references detected." })));
      } else {
        for (const sec of info.ciSecretRefs) {
          secretsBody.appendChild(el("tr", {},
            el("td", { className: "mono", text: String(sec.secret_name || "") }),
            el("td", { text: String(sec.workflow || "") }),
            el("td", { text: String(sec.job_id || "") }),
            el("td", { text: String(sec.step || "") }),
            el("td", {}, sec.file ? renderErrorLocationLink(sec.file, Number(sec.line || 0), `${sec.file}:${sec.line || 1}`, repoRoot, modByPath) : el("span", { text: "" }))
          ));
        }
      }
    }
  }

  function renderRuntimePane() {
    const commit = getActiveCommit();
    const overlay = getActiveRuntimeOverlay(commit);

    const bannerEl = document.getElementById("runtime-caveat-banner");
    if (bannerEl) {
      bannerEl.textContent = DEFAULT_RUNTIME_CAVEAT;
    }

    const clearBtn = document.getElementById("btn-clear-runtime-artifact");
    if (clearBtn) clearBtn.disabled = !state.uploadedRuntimeArtifact;

    const statusEl = document.getElementById("runtime-upload-status");
    if (statusEl) {
      statusEl.classList.toggle("is-error", Boolean(state.runtimeUploadError));
      if (state.runtimeUploadError) {
        statusEl.textContent = state.runtimeUploadError;
      } else if (state.uploadedRuntimeArtifact) {
        statusEl.textContent = "Local runtime artifact loaded (client-side only, zero upload).";
      } else if (overlay.available) {
        statusEl.textContent = "Using embedded snapshot runtime overlay.";
      } else {
        statusEl.textContent = "No local artifact loaded.";
      }
    }

    const provBody = document.getElementById("runtime-provenance-body");
    if (provBody) {
      clear(provBody);
      if (!overlay.available || !overlay.provenance) {
        provBody.appendChild(el("div", { className: "pill-list" },
          el("span", { className: "runtime-match-badge runtime-match-none", text: "commit_match: none" }),
          el("span", { text: overlay.reason })
        ));
      } else {
        const prov = overlay.provenance;
        const matchCls = overlay.commit_match === "exact"
          ? "runtime-match-exact"
          : (overlay.commit_match === "mismatch" ? "runtime-match-mismatch" : "runtime-match-undeclared");
        provBody.appendChild(el("div", { className: "runtime-provenance-grid" },
          el("span", { text: `Source: ${prov.source || "unknown"}` }),
          el("span", { className: "mono", text: `Commit SHA: ${prov.commit_sha || "undeclared"}` }),
          el("span", { text: `Collected At: ${prov.collected_at || "undeclared"}` }),
          el("span", { className: "mono", text: `Command/Env: ${prov.command_or_env || "undeclared"}` }),
          el("span", { className: `runtime-match-badge ${matchCls}`, text: `commit_match: ${overlay.commit_match}` })
        ));
      }
    }

    const pillsEl = document.getElementById("runtime-summary-pills");
    if (pillsEl) {
      clear(pillsEl);
      const s = overlay.summary;
      const items = [
        [`Static Edges: ${s.static_edge_count}`, "pill-slate"],
        [`static_and_observed: ${s.static_and_observed_count}`, "pill-green"],
        [`static_only_unobserved: ${s.static_only_unobserved_count}`, "pill-slate"],
        [`observed_only_unmatched: ${s.observed_only_count}`, "pill-amber"],
        [`Observed Modules: ${s.observed_module_count}`, "pill-blue"],
      ];
      for (const [text, cls] of items) {
        pillsEl.appendChild(el("span", { className: `pill ${cls}`, text }));
      }
    }

    const statusFilter = state.runtimeStatusFilter || "all";
    const q = String(state.runtimeSearchQuery || "").trim().toLowerCase();
    const statusBadgeClass = (st) => (
      st === "static_and_observed"
        ? "runtime-status-observed"
        : (st === "observed_only_unmatched" ? "runtime-status-unmatched" : "runtime-status-unobserved")
    );

    const edgesBody = document.getElementById("runtime-edges-tbody");
    if (edgesBody) {
      clear(edgesBody);
      const filteredEdges = overlay.edges.filter((e) => {
        if (!e) return false;
        if (statusFilter !== "all" && e.status !== statusFilter) return false;
        if (q) {
          const hay = `${e.source || ""} ${e.target || ""} ${e.kind || ""} ${e.status || ""}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
      if (!filteredEdges.length) {
        edgesBody.appendChild(el("tr", {}, el("td", {
          colSpan: 5,
          className: "empty-cell",
          text: overlay.available ? "No reconciled edges match the current filters." : "Load a runtime artifact (.json) to reconcile module edges.",
        })));
      } else {
        for (const e of filteredEdges) {
          edgesBody.appendChild(el("tr", {},
            el("td", { className: "mono", text: String(e.source || "") }),
            el("td", { className: "mono", text: String(e.target || "") }),
            el("td", { text: String(e.kind || "") }),
            el("td", {}, el("span", { className: `runtime-status-badge ${statusBadgeClass(e.status)}`, text: String(e.status || "") })),
            el("td", { text: String(Number(e.observed_count || 0)) })
          ));
        }
      }
    }

    const modsBody = document.getElementById("runtime-modules-tbody");
    if (modsBody) {
      clear(modsBody);
      const filteredMods = overlay.modules.filter((m) => {
        if (!m) return false;
        if (statusFilter !== "all" && m.status !== statusFilter) return false;
        if (q) {
          const hay = `${m.module || ""} ${m.status || ""}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
      if (!filteredMods.length) {
        modsBody.appendChild(el("tr", {}, el("td", {
          colSpan: 3,
          className: "empty-cell",
          text: overlay.available ? "No modules match the current filters." : "Load a runtime artifact (.json) to reconcile modules.",
        })));
      } else {
        for (const m of filteredMods) {
          modsBody.appendChild(el("tr", {},
            el("td", { className: "mono", text: String(m.module || "") }),
            el("td", {}, el("span", { className: `runtime-status-badge ${statusBadgeClass(m.status)}`, text: String(m.status || "") })),
            el("td", { text: String(Number(m.observed_count || 0)) })
          ));
        }
      }
    }
  }

  function setInvestigateMode(mode) {
    const valid = ["query", "compare", "paths", "simulate", "notebook", "effects", "config", "surface", "deps", "persistence", "events", "errors", "concurrency", "ownership", "duplication", "delivery", "runtime"];
    const next = valid.includes(mode) ? mode : "query";
    state.investigateMode = next;
    document.querySelectorAll(".inv-mode-btn").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(btn.dataset.mode === next));
    });
    for (const id of valid) {
      const pane = document.getElementById(`inv-pane-${id}`);
      if (pane) pane.hidden = id !== next;
    }
    if (state.activeTab === "panel-investigate") {
      if (next === "query") renderQueryPane();
      else if (next === "compare") renderComparePane();
      else if (next === "paths") renderPathsPane();
      else if (next === "simulate") renderSimulatePane();
      else if (next === "notebook") renderNotebookPane();
      else if (next === "effects") renderEffectsPane();
      else if (next === "config") renderConfigPane();
      else if (next === "surface") renderSurfacePane();
      else if (next === "deps") renderDepsPane();
      else if (next === "persistence") renderPersistencePane();
      else if (next === "events") renderEventsPane();
      else if (next === "errors") renderErrorsPane();
      else if (next === "concurrency") renderConcurrencyPane();
      else if (next === "ownership") renderOwnershipPane();
      else if (next === "duplication") renderDuplicationPane();
      else if (next === "delivery") renderDeliveryPane();
      else if (next === "runtime") renderRuntimePane();
    }
  }

  function syncInspectorCompareButton() {
    const btn = document.getElementById("btn-inspector-compare");
    if (!btn) return;
    btn.hidden = !state.selected;
  }

  function renderSavedQueriesSelect() {
    const sel = document.getElementById("saved-queries-select");
    if (!sel) return;
    const prev = sel.value;
    clear(sel);
    sel.appendChild(el("option", { value: "", text: "Saved queries..." }));
    for (const q of loadSavedQueries()) {
      sel.appendChild(el("option", { value: q.name, text: q.name }));
    }
    if (prev && Array.from(sel.options).some((o) => o.value === prev)) {
      sel.value = prev;
    }
  }

  function renderQueryClauses() {
    const listEl = document.getElementById("query-clauses-list");
    if (!listEl) return;
    clear(listEl);
    const clauses = state.querySpec.clauses || [];
    clauses.forEach((cl, idx) => {
      const notChk = el("input", {
        type: "checkbox",
        checked: Boolean(cl.negate),
        "aria-label": `Negate condition ${idx + 1}`,
        onChange: (e) => {
          cl.negate = Boolean(e.target.checked);
        },
      });
      const fieldSel = el("select", {
        className: "select-input",
        "aria-label": `Field for condition ${idx + 1}`,
        onChange: (e) => {
          cl.field = e.target.value;
        },
      }, QUERY_FIELDS.map((f) => el("option", { value: f, text: f, selected: f === cl.field })));
      const opSel = el("select", {
        className: "select-input",
        "aria-label": `Operator for condition ${idx + 1}`,
        onChange: (e) => {
          cl.op = e.target.value;
          valInput.hidden = cl.op === "is_present" || cl.op === "is_absent";
        },
      }, QUERY_OPS.map((op) => el("option", { value: op, text: op, selected: op === cl.op })));
      const valInput = el("input", {
        type: "text",
        className: "text-input query-clause-value",
        value: cl.value || "",
        placeholder: "value",
        "aria-label": `Value for condition ${idx + 1}`,
        hidden: cl.op === "is_present" || cl.op === "is_absent",
        onInput: (e) => {
          cl.value = e.target.value;
        },
      });
      const rmBtn = el("button", {
        type: "button",
        className: "btn btn-sm btn-icon",
        text: "×",
        "aria-label": `Remove condition ${idx + 1}`,
        onClick: () => {
          state.querySpec.clauses.splice(idx, 1);
          renderQueryClauses();
          runAndRenderQuery();
        },
      });
      listEl.appendChild(el("div", { className: "query-clause-row" },
        el("label", { className: "query-clause-not" }, notChk, el("span", { text: "NOT" })),
        fieldSel,
        opSel,
        valInput,
        rmBtn
      ));
    });
  }

  function sortQueryRows(rows, col, dir) {
    const factor = dir === "desc" ? -1 : 1;
    return rows.slice().sort((a, b) => {
      const av = a[col];
      const bv = b[col];
      const aNull = av === null || av === undefined || av === "";
      const bNull = bv === null || bv === undefined || bv === "";
      if (aNull && bNull) return 0;
      if (aNull) return 1;
      if (bNull) return -1;
      if (typeof av === "number" && typeof bv === "number") return (av - bv) * factor;
      return String(av).localeCompare(String(bv)) * factor;
    });
  }

  function syncQueryTableSelection() {
    const tbody = document.getElementById("query-results-tbody");
    if (!tbody) return;
    const selId = state.selected ? state.selected.id : "";
    tbody.querySelectorAll("tr[data-entity-id]").forEach((tr) => {
      tr.classList.toggle("is-selected", Boolean(selId && tr.dataset.entityId === selId));
    });
  }

  function runAndRenderQuery() {
    const commit = getActiveCommit();
    const result = evaluateDeterministicQuery(commit, state.querySpec);
    state.queryLastResult = result;

    const warnEl = document.getElementById("query-warnings");
    if (warnEl) {
      clear(warnEl);
      if (result.missingFields.length > 0) {
        warnEl.hidden = false;
        warnEl.appendChild(el("strong", { text: "Missing / unavailable fields: " }));
        warnEl.appendChild(document.createTextNode(
          result.missingFields.map((m) => `${m.field} (${m.reason})`).join(" · ")
        ));
      } else {
        warnEl.hidden = true;
      }
    }

    const sumEl = document.getElementById("query-summary");
    if (sumEl) {
      sumEl.textContent = `Matched ${result.matchedCount} of ${result.totalEvaluated} ${state.querySpec.entityKind}(s) · Conditions: ${result.conditionsText}`;
    }

    const thead = document.getElementById("query-results-thead");
    const tbody = document.getElementById("query-results-tbody");
    if (!thead || !tbody) return;
    clear(thead);
    clear(tbody);

    const cols = [
      { key: "name", label: "Name" },
      { key: "context", label: "Context" },
      { key: "layer", label: "Layer" },
      { key: "loc", label: "LOC" },
      { key: "complexity_max", label: "Max CC" },
      { key: "churn", label: "Churn" },
      { key: "dependents_count", label: "Fan-In" },
      { key: "dependencies_count", label: "Fan-Out" },
      { key: "quality_state", label: "Quality" },
    ];
    thead.appendChild(el("tr", {},
      ...cols.map((c) => el("th", { scope: "col" },
        el("button", {
          type: "button",
          className: "query-sort-btn",
          text: `${c.label}${state.querySortCol === c.key ? (state.querySortDir === "asc" ? " ↑" : " ↓") : ""}`,
          onClick: () => {
            if (state.querySortCol === c.key) {
              state.querySortDir = state.querySortDir === "asc" ? "desc" : "asc";
            } else {
              state.querySortCol = c.key;
              state.querySortDir = "asc";
            }
            runAndRenderQuery();
          },
        })
      )),
      el("th", { scope: "col", text: "Actions" })
    ));

    const sorted = sortQueryRows(result.rows, state.querySortCol, state.querySortDir);
    const selId = state.selected ? state.selected.id : "";
    for (const row of sorted) {
      const tr = el("tr", {
        "data-entity-id": row.id,
        className: selId && row.id === selId ? "is-selected" : "",
        onClick: () => {
          if (row._entity) selectEntity(row._entity);
        },
      },
      el("td", { className: "mono", text: String(row.name || row.id) }),
      el("td", { text: row.context || "—" }),
      el("td", { text: row.layer || "—" }),
      el("td", { text: row.loc !== null && row.loc !== undefined ? String(row.loc) : "—" }),
      el("td", { text: row.complexity_max !== null && row.complexity_max !== undefined ? String(row.complexity_max) : "—" }),
      el("td", { text: row.churn !== null && row.churn !== undefined ? String(row.churn) : "—" }),
      el("td", { text: String(row.dependents_count) }),
      el("td", { text: String(row.dependencies_count) }),
      el("td", { text: row.quality_state || "—" }),
      el("td", {},
        el("button", {
          type: "button",
          className: "btn btn-sm",
          text: "View in Blueprint",
          onClick: (e) => {
            e.stopPropagation();
            if (row._entity) {
              openEntityInBlueprint(row._entity);
            }
          },
        })
      ));
      tbody.appendChild(tr);
    }
  }

  function renderQueryPane() {
    const kindSel = document.getElementById("query-entity-kind");
    const combSel = document.getElementById("query-combinator");
    if (kindSel) kindSel.value = state.querySpec.entityKind;
    if (combSel) combSel.value = state.querySpec.combinator;
    renderSavedQueriesSelect();
    renderQueryClauses();
    runAndRenderQuery();
  }

  function collectComparableEntities(commit) {
    const list = [];
    if (!commit) return list;
    for (const c of commit.contexts || []) {
      list.push({ kind: "context", id: c.id, label: `[context] ${c.name || c.id}`, name: c.name || c.id, context: c.id, data: c });
    }
    for (const m of commit.modules || []) {
      list.push({ kind: "module", id: m.id, label: `[module] ${m.module_name || m.id}`, name: m.short_name || m.module_name || m.id, module: m.id, context: m.context, data: m });
      for (const cls of m.classes || []) {
        list.push({ kind: "class", id: cls.id, label: `[class] ${cls.qualified_name || cls.name || cls.id}`, name: cls.name || cls.id, module: m.id, context: m.context, data: cls });
      }
      for (const fn of m.functions || []) {
        list.push({ kind: "function", id: fn.id, label: `[function] ${fn.qualified_name || fn.name || fn.id}`, name: fn.name || fn.id, module: m.id, context: m.context, data: fn });
      }
    }
    return list;
  }

  function openEntityInBlueprint(entity) {
    if (!entity) return;
    const zMap = { context: 0, module: 1, class: 2, function: 3, method: 3 };
    state.zoomLevel = zMap[entity.kind] !== undefined ? zMap[entity.kind] : 1;
    state.scope = {
      context: entity.kind === "context" ? entity.id : (entity.context || null),
      module: entity.kind === "module" ? entity.id : (entity.module || null),
      cls: entity.kind === "class" ? entity.name : null,
    };
    const graphTab = document.getElementById("tab-graph");
    if (graphTab) activateTab(graphTab);
    selectEntity(entity, { activateBlast: true });
  }

  function renderCompareSideActions(container, entity, sideLabel) {
    if (!container) return;
    clear(container);
    container.appendChild(el("strong", { text: `${sideLabel}: ` }));
    if (!entity) {
      container.appendChild(el("span", { text: "None selected" }));
      return;
    }
    container.appendChild(el("span", { className: "mono", text: entity.name || entity.id }));
    container.appendChild(el("button", {
      type: "button",
      className: "btn btn-sm",
      text: "Blueprint",
      onClick: () => openEntityInBlueprint(entity),
    }));
    container.appendChild(el("button", {
      type: "button",
      className: "btn btn-sm",
      text: "Inspector",
      onClick: () => selectEntity(entity),
    }));
    const commit = getActiveCommit();
    const modObj = entity.kind === "module"
      ? entity.data
      : (commit && (commit.modules || []).find((m) => m.id === entity.module));
    if (modObj && modObj.repo_path) {
      container.appendChild(el("button", {
        type: "button",
        className: "btn btn-sm",
        text: "Open Source",
        onClick: () => {
          selectEntity(entity);
          const inspBody = document.getElementById("inspector-body");
          if (inspBody) {
            const existing = inspBody.querySelector(".source-preview-section");
            if (existing && typeof existing.scrollIntoView === "function") {
              existing.scrollIntoView({ behavior: "smooth" });
            }
          }
        },
      }));
    }
  }

  function renderComparePane() {
    const commit = getActiveCommit();
    const entities = collectComparableEntities(commit);
    const selA = document.getElementById("compare-select-a");
    const selB = document.getElementById("compare-select-b");
    if (!selA || !selB) return;

    const populate = (sel, selectedId) => {
      clear(sel);
      sel.appendChild(el("option", { value: "", text: "Select entity..." }));
      for (const e of entities) {
        sel.appendChild(el("option", { value: e.id, text: e.label, selected: e.id === selectedId }));
      }
    };

    if (!state.compareEntityAId && entities.length >= 1) state.compareEntityAId = entities[0].id;
    if (!state.compareEntityBId && entities.length >= 2) state.compareEntityBId = entities[1].id;

    populate(selA, state.compareEntityAId);
    populate(selB, state.compareEntityBId);

    const entityA = entities.find((e) => e.id === state.compareEntityAId) || null;
    const entityB = entities.find((e) => e.id === state.compareEntityBId) || null;
    const model = buildEntityComparisonModel(entityA, entityB, commit, commit);

    const thA = document.getElementById("compare-th-a");
    const thB = document.getElementById("compare-th-b");
    if (thA) thA.textContent = entityA ? `${entityA.name} (${entityA.kind})` : "Entity A";
    if (thB) thB.textContent = entityB ? `${entityB.name} (${entityB.kind})` : "Entity B";

    const crossNotice = document.getElementById("compare-cross-kind-notice");
    if (crossNotice) {
      if (model.isCrossKind) {
        crossNotice.hidden = false;
        crossNotice.textContent = `Cross-kind comparison (${model.kindA} vs ${model.kindB}): incomparable rows are marked N/A.`;
      } else {
        crossNotice.hidden = true;
        crossNotice.textContent = "";
      }
    }

    renderCompareSideActions(document.getElementById("compare-side-a-actions"), entityA, "Side A");
    renderCompareSideActions(document.getElementById("compare-side-b-actions"), entityB, "Side B");

    const tbody = document.getElementById("compare-tbody");
    if (!tbody) return;
    clear(tbody);
    for (const row of model.rows) {
      const fmtVal = (val, absent, applicable) => {
        if (!applicable) return "N/A";
        if (absent) return String(val);
        if (row.unit && typeof val === "number") return `${val} ${row.unit}`;
        return String(val);
      };
      const clsA = !row.applicable ? "compare-na-cell" : (row.absentA ? "compare-absent-cell" : "");
      const clsB = !row.applicable ? "compare-na-cell" : (row.absentB ? "compare-absent-cell" : "");
      tbody.appendChild(el("tr", {},
        el("th", { scope: "row", text: row.metric }),
        el("td", { className: clsA, text: fmtVal(row.valA, row.absentA, row.applicable) }),
        el("td", { className: clsB, text: fmtVal(row.valB, row.absentB, row.applicable) }),
        el("td", { className: "compare-delta-cell", text: row.deltaText })
      ));
    }
  }

  function renderInvestigateWorkbench() {
    setInvestigateMode(state.investigateMode || "query");
  }

  function initInvestigateWorkbench() {
    document.querySelectorAll(".inv-mode-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        setInvestigateMode(btn.dataset.mode || "query");
      });
    });

    const kindSel = document.getElementById("query-entity-kind");
    if (kindSel) {
      kindSel.addEventListener("change", () => {
        state.querySpec.entityKind = kindSel.value || "module";
        runAndRenderQuery();
      });
    }
    const combSel = document.getElementById("query-combinator");
    if (combSel) {
      combSel.addEventListener("change", () => {
        state.querySpec.combinator = combSel.value === "OR" ? "OR" : "AND";
        runAndRenderQuery();
      });
    }
    const addClauseBtn = document.getElementById("btn-add-query-clause");
    if (addClauseBtn) {
      addClauseBtn.addEventListener("click", () => {
        state.querySpec.clauses.push({ field: "loc", op: ">=", value: "50", negate: false });
        renderQueryClauses();
      });
    }
    const runBtn = document.getElementById("btn-run-query");
    if (runBtn) {
      runBtn.addEventListener("click", () => runAndRenderQuery());
    }
    const saveBtn = document.getElementById("btn-save-query");
    if (saveBtn) {
      saveBtn.addEventListener("click", () => {
        const name = window.prompt("Name this query:");
        if (!name || !name.trim()) return;
        const cleanName = name.trim();
        const existing = loadSavedQueries().filter((q) => q.name !== cleanName);
        existing.push({ name: cleanName, spec: JSON.parse(JSON.stringify(state.querySpec)) });
        saveSavedQueries(existing);
        renderSavedQueriesSelect();
        const savedSel = document.getElementById("saved-queries-select");
        if (savedSel) savedSel.value = cleanName;
      });
    }
    const savedSel = document.getElementById("saved-queries-select");
    if (savedSel) {
      savedSel.addEventListener("change", () => {
        const picked = loadSavedQueries().find((q) => q.name === savedSel.value);
        if (!picked) return;
        state.querySpec = JSON.parse(JSON.stringify(picked.spec));
        renderQueryPane();
      });
    }
    const delSavedBtn = document.getElementById("btn-delete-saved-query");
    if (delSavedBtn) {
      delSavedBtn.addEventListener("click", () => {
        if (!savedSel || !savedSel.value) return;
        saveSavedQueries(loadSavedQueries().filter((q) => q.name !== savedSel.value));
        renderSavedQueriesSelect();
      });
    }
    const exportCsvBtn = document.getElementById("btn-export-query-csv");
    if (exportCsvBtn) {
      exportCsvBtn.addEventListener("click", () => {
        const result = state.queryLastResult || evaluateDeterministicQuery(getActiveCommit(), state.querySpec);
        const csv = buildQueryCsv(result, getActiveExportMeta());
        downloadBlob(new Blob([csv], { type: "text/csv;charset=utf-8" }), "atl-query-results.csv");
      });
    }

    const cmpA = document.getElementById("compare-select-a");
    if (cmpA) {
      cmpA.addEventListener("change", () => {
        state.compareEntityAId = cmpA.value;
        renderComparePane();
      });
    }
    const cmpB = document.getElementById("compare-select-b");
    if (cmpB) {
      cmpB.addEventListener("change", () => {
        state.compareEntityBId = cmpB.value;
        renderComparePane();
      });
    }
    const swapBtn = document.getElementById("btn-compare-swap");
    if (swapBtn) {
      swapBtn.addEventListener("click", () => {
        const prevA = state.compareEntityAId;
        state.compareEntityAId = state.compareEntityBId;
        state.compareEntityBId = prevA;
        renderComparePane();
      });
    }
    const exportMdBtn = document.getElementById("btn-export-compare-md");
    if (exportMdBtn) {
      exportMdBtn.addEventListener("click", () => {
        const commit = getActiveCommit();
        const entities = collectComparableEntities(commit);
        const model = buildEntityComparisonModel(
          entities.find((e) => e.id === state.compareEntityAId) || null,
          entities.find((e) => e.id === state.compareEntityBId) || null,
          commit,
          commit
        );
        const md = buildComparisonMarkdown(model, getActiveExportMeta());
        downloadBlob(new Blob([md], { type: "text/markdown;charset=utf-8" }), "atl-entity-comparison.md");
      });
    }
    const exportJsonBtn = document.getElementById("btn-export-compare-json");
    if (exportJsonBtn) {
      exportJsonBtn.addEventListener("click", () => {
        const commit = getActiveCommit();
        const entities = collectComparableEntities(commit);
        const model = buildEntityComparisonModel(
          entities.find((e) => e.id === state.compareEntityAId) || null,
          entities.find((e) => e.id === state.compareEntityBId) || null,
          commit,
          commit
        );
        const jsonText = buildComparisonJson(model, getActiveExportMeta());
        downloadBlob(new Blob([jsonText], { type: "application/json;charset=utf-8" }), "atl-entity-comparison.json");
      });
    }

    const inspCompareBtn = document.getElementById("btn-inspector-compare");
    if (inspCompareBtn) {
      inspCompareBtn.addEventListener("click", () => {
        if (!state.selected) return;
        const id = state.selected.id;
        if (!state.compareEntityAId || state.compareEntityAId === id) {
          state.compareEntityAId = id;
        } else {
          state.compareEntityBId = id;
        }
        state.investigateMode = "compare";
        const invTab = document.getElementById("tab-investigate");
        if (invTab) activateTab(invTab);
      });
    }

    initWave20bWorkbench();
  }

  // ── Wave 20b: Path Finder (A6), Cut Simulation (A7), Investigation Notebook (N13) ──

  /**
   * Compute deterministic shortest (BFS) or bounded all-simple (DFS) paths.
   *
   * Pure and side-effect free so it executes identically in browser and Node tests.
   */
  function findDeterministicPaths(commit, options) {
    const opts = options && typeof options === "object" ? options : {};
    const scope = opts.scope === "modules" || opts.scope === "calls" ? opts.scope : "contexts";
    const mode = opts.mode === "all_simple" ? "all_simple" : "shortest";
    const direction = opts.direction === "reverse" ? "reverse" : "forward";
    const sourceId = String(opts.sourceId || "").trim();
    const targetId = String(opts.targetId || "").trim();
    const rawMaxPaths = Number(opts.maxPaths);
    const rawMaxDepth = Number(opts.maxDepth);
    const maxPaths = Number.isFinite(rawMaxPaths) ? Math.max(1, Math.min(100, Math.trunc(rawMaxPaths))) : 10;
    const maxDepth = Number.isFinite(rawMaxDepth) ? Math.max(1, Math.min(20, Math.trunc(rawMaxDepth))) : 8;
    const params = { sourceId, targetId, scope, mode, direction, maxPaths, maxDepth };

    if (!sourceId || !targetId) {
      return {
        found: false,
        paths: [],
        params,
        truncated: false,
        emptyReason: `Select both source and target nodes for scope "${scope}" (direction: ${direction}, maxDepth: ${maxDepth}).`,
      };
    }

    const edgesObj = (commit && commit.edges) || {};
    const rawEdges = scope === "contexts"
      ? (edgesObj.context_deps || [])
      : (scope === "modules" ? (edgesObj.module_deps || []) : (edgesObj.calls || []));

    // Build sorted directed adjacency list preserving concrete import evidence per edge.
    const adj = new Map();
    const ensureAdj = (id) => {
      if (!adj.has(id)) adj.set(id, []);
      return adj.get(id);
    };
    for (const edge of rawEdges) {
      if (!edge || !edge.source || !edge.target) continue;
      const src = String(edge.source);
      const tgt = String(edge.target);
      const from = direction === "reverse" ? tgt : src;
      const to = direction === "reverse" ? src : tgt;
      const evs = Array.isArray(edge.evidences) ? edge.evidences.slice() : [];
      ensureAdj(from).push({
        next: to,
        hop: {
          source: src,
          target: tgt,
          weight: Number(edge.weight || evs.length || 1),
          evidences: evs,
          isCycle: Boolean(edge.is_cycle || edge.isCycle),
          ruleState: String(edge.rule_state || edge.ruleState || ""),
        },
      });
    }
    for (const list of adj.values()) {
      list.sort((a, b) => a.next.localeCompare(b.next));
    }

    const paths = [];
    let truncated = false;

    if (sourceId === targetId) {
      paths.push({ nodes: [sourceId], hops: [] });
    } else if (mode === "shortest") {
      // Breadth-first search guarantees minimum hop count within maxDepth.
      const queue = [{ node: sourceId, nodes: [sourceId], hops: [] }];
      const visited = new Set([sourceId]);
      while (queue.length > 0) {
        const cur = queue.shift();
        if (cur.hops.length >= maxDepth) continue;
        const neighbors = adj.get(cur.node) || [];
        for (const item of neighbors) {
          if (item.next === targetId) {
            paths.push({
              nodes: cur.nodes.concat([targetId]),
              hops: cur.hops.concat([item.hop]),
            });
            queue.length = 0;
            break;
          }
          if (!visited.has(item.next)) {
            visited.add(item.next);
            queue.push({
              node: item.next,
              nodes: cur.nodes.concat([item.next]),
              hops: cur.hops.concat([item.hop]),
            });
          }
        }
      }
    } else {
      // Bounded depth-first search avoids cycles and caps output at maxPaths.
      const onPath = new Set([sourceId]);
      const dfs = (node, nodes, hops) => {
        if (paths.length >= maxPaths) {
          truncated = true;
          return;
        }
        if (hops.length >= maxDepth) return;
        const neighbors = adj.get(node) || [];
        for (const item of neighbors) {
          if (paths.length >= maxPaths) {
            truncated = true;
            return;
          }
          if (item.next === targetId) {
            paths.push({
              nodes: nodes.concat([targetId]),
              hops: hops.concat([item.hop]),
            });
            continue;
          }
          if (onPath.has(item.next)) continue;
          onPath.add(item.next);
          dfs(item.next, nodes.concat([item.next]), hops.concat([item.hop]));
          onPath.delete(item.next);
        }
      };
      dfs(sourceId, [sourceId], []);
    }

    const found = paths.length > 0;
    const emptyReason = found
      ? ""
      : `No path found from "${sourceId}" to "${targetId}" in scope "${scope}" (direction: ${direction}, maxDepth: ${maxDepth}).`;

    return { found, paths, params, truncated, emptyReason };
  }

  /**
   * Detect strongly connected component cycles using iterative/recursive Tarjan SCC.
   */
  function detectJsCycles(edgePairs) {
    const adj = new Map();
    const nodes = new Set();
    for (const pair of Array.isArray(edgePairs) ? edgePairs : []) {
      if (!Array.isArray(pair) || pair.length < 2) continue;
      const u = String(pair[0]);
      const v = String(pair[1]);
      nodes.add(u);
      nodes.add(v);
      if (!adj.has(u)) adj.set(u, []);
      adj.get(u).push(v);
    }
    const sortedNodes = Array.from(nodes).sort();
    for (const list of adj.values()) list.sort();

    let nextIndex = 0;
    const indexMap = new Map();
    const lowMap = new Map();
    const onStack = new Set();
    const stack = [];
    const cycles = [];

    const strongConnect = (v) => {
      indexMap.set(v, nextIndex);
      lowMap.set(v, nextIndex);
      nextIndex += 1;
      stack.push(v);
      onStack.add(v);

      const neighbors = adj.get(v) || [];
      for (const w of neighbors) {
        if (!indexMap.has(w)) {
          strongConnect(w);
          lowMap.set(v, Math.min(lowMap.get(v), lowMap.get(w)));
        } else if (onStack.has(w)) {
          lowMap.set(v, Math.min(lowMap.get(v), indexMap.get(w)));
        }
      }

      if (lowMap.get(v) === indexMap.get(v)) {
        const scc = [];
        let w = "";
        do {
          w = stack.pop();
          onStack.delete(w);
          scc.push(w);
        } while (w !== v);
        if (scc.length > 1) {
          scc.sort();
          cycles.push(scc);
        } else if (scc.length === 1 && (adj.get(v) || []).includes(v)) {
          cycles.push(scc);
        }
      }
    };

    for (const n of sortedNodes) {
      if (!indexMap.has(n)) strongConnect(n);
    }
    cycles.sort((a, b) => a.join("->").localeCompare(b.join("->")));
    return cycles;
  }

  /**
   * Simulate remove_node, cut_edge, or replace_edge purely in memory without mutating commit.
   */
  function simulateStructuralCut(commit, simSpec) {
    const disclaimer = "Structural impact calculated strictly over collected static relations. Does not prove runtime correctness.";
    const spec = simSpec && typeof simSpec === "object" ? simSpec : {};
    const scope = spec.scope === "modules" ? "modules" : "contexts";
    const op = String(spec.op || "remove_node");
    const edgesObj = (commit && commit.edges) || {};
    const rawEdges = scope === "contexts"
      ? (edgesObj.context_deps || [])
      : (edgesObj.module_deps || []);
    const nodeRecords = scope === "contexts"
      ? ((commit && commit.contexts) || [])
      : ((commit && commit.modules) || []);

    const beforePairs = rawEdges
      .filter((e) => e && e.source && e.target)
      .map((e) => [String(e.source), String(e.target)]);

    const allNodes = new Set();
    for (const rec of nodeRecords) {
      if (rec && rec.id) allNodes.add(String(rec.id));
    }
    for (const [s, t] of beforePairs) {
      allNodes.add(s);
      allNodes.add(t);
    }

    // Clone edge list and apply hypothetical operation without touching input commit.
    let afterPairs = beforePairs.map(([s, t]) => [s, t]);
    let error = null;
    let pivotNode = "";
    const removedNodeIds = new Set();

    if (op === "remove_node") {
      const nodeId = String(spec.nodeId || "").trim();
      if (!nodeId || !allNodes.has(nodeId)) {
        error = `Node "${nodeId || "(empty)"}" does not exist in scope "${scope}".`;
      } else {
        pivotNode = nodeId;
        removedNodeIds.add(nodeId);
        afterPairs = afterPairs.filter(([s, t]) => s !== nodeId && t !== nodeId);
      }
    } else if (op === "cut_edge") {
      const src = String(spec.edgeSource || "").trim();
      const tgt = String(spec.edgeTarget || "").trim();
      const exists = beforePairs.some(([s, t]) => s === src && t === tgt);
      if (!exists) {
        error = `Edge "${src} -> ${tgt}" does not exist in scope "${scope}".`;
      } else {
        pivotNode = src;
        afterPairs = afterPairs.filter(([s, t]) => !(s === src && t === tgt));
      }
    } else if (op === "replace_edge") {
      const src = String(spec.edgeSource || "").trim();
      const tgt = String(spec.edgeTarget || "").trim();
      const rep = String(spec.replacementTarget || "").trim();
      const exists = beforePairs.some(([s, t]) => s === src && t === tgt);
      if (!exists || !rep) {
        error = `Cannot replace edge "${src} -> ${tgt}" with target "${rep || "(empty)"}".`;
      } else {
        pivotNode = src;
        afterPairs = afterPairs.filter(([s, t]) => !(s === src && t === tgt));
        if (!afterPairs.some(([s, t]) => s === src && t === rep)) {
          afterPairs.push([src, rep]);
        }
      }
    } else {
      error = `Unknown simulation operation "${op}".`;
    }

    // Build reverse adjacency over baseline graph for direct & transitive dependent impact.
    const revAdj = new Map();
    const fanInBefore = new Map();
    const fanInAfter = new Map();
    for (const [s, t] of beforePairs) {
      if (!revAdj.has(t)) revAdj.set(t, new Set());
      revAdj.get(t).add(s);
      fanInBefore.set(t, (fanInBefore.get(t) || 0) + 1);
    }
    for (const [, t] of afterPairs) {
      fanInAfter.set(t, (fanInAfter.get(t) || 0) + 1);
    }

    const affectedDirectDependents = pivotNode && revAdj.has(pivotNode)
      ? Array.from(revAdj.get(pivotNode)).filter((id) => !removedNodeIds.has(id)).sort()
      : [];

    const transSet = new Set();
    if (pivotNode) {
      const stack = affectedDirectDependents.slice();
      for (const d of stack) transSet.add(d);
      while (stack.length > 0) {
        const cur = stack.pop();
        const ups = revAdj.get(cur);
        if (!ups) continue;
        for (const u of ups) {
          if (u === pivotNode || removedNodeIds.has(u) || transSet.has(u)) continue;
          transSet.add(u);
          stack.push(u);
        }
      }
    }
    const affectedTransitiveDependents = Array.from(transSet).sort();

    // Identify nodes that previously had incoming dependencies and now have zero fan-in.
    const newOrphans = [];
    for (const [nodeId, beforeCount] of fanInBefore.entries()) {
      if (removedNodeIds.has(nodeId)) continue;
      if (beforeCount > 0 && (fanInAfter.get(nodeId) || 0) === 0) {
        newOrphans.push(nodeId);
      }
    }
    newOrphans.sort();

    const cyclesBefore = detectJsCycles(beforePairs);
    const cyclesAfter = detectJsCycles(afterPairs);
    const cycBeforeKeys = new Set(cyclesBefore.map((c) => c.join("->")));
    const cycAfterKeys = new Set(cyclesAfter.map((c) => c.join("->")));
    const cyclesResolved = cyclesBefore.filter((c) => !cycAfterKeys.has(c.join("->")));
    const cyclesCreated = cyclesAfter.filter((c) => !cycBeforeKeys.has(c.join("->")));

    // Compare declared architecture rule violations when present on commit.
    const rawRules = (commit && (commit.architecture_rules || commit.rule_evaluation)) || {};
    const rawViolations = Array.isArray(rawRules.violations) ? rawRules.violations : [];
    const beforeEdgeKeys = new Set(beforePairs.map(([s, t]) => `${s}->${t}`));
    const afterEdgeKeys = new Set(afterPairs.map(([s, t]) => `${s}->${t}`));
    const violationsBefore = rawViolations
      .filter((v) => v && v.source && v.target && beforeEdgeKeys.has(`${v.source}->${v.target}`))
      .map((v) => `${v.source}->${v.target}`);
    const violationsAfter = rawViolations
      .filter((v) => v && v.source && v.target && afterEdgeKeys.has(`${v.source}->${v.target}`))
      .map((v) => `${v.source}->${v.target}`);
    const violBeforeSet = new Set(violationsBefore);
    const violAfterSet = new Set(violationsAfter);
    const violationsResolved = violationsBefore.filter((k) => !violAfterSet.has(k));
    const violationsCreated = violationsAfter.filter((k) => !violBeforeSet.has(k));

    return {
      scope,
      op,
      error,
      affectedDirectDependents,
      affectedTransitiveDependents,
      newOrphans,
      cyclesBefore,
      cyclesAfter,
      cyclesResolved,
      cyclesCreated,
      violationsBefore,
      violationsAfter,
      violationsResolved,
      violationsCreated,
      edgesBeforeCount: beforePairs.length,
      edgesAfterCount: afterPairs.length,
      disclaimer,
    };
  }

  /**
   * Build structured Investigation Evidence Pack keeping author notes separate from facts.
   */
  function buildInvestigationPack(args) {
    const a = args && typeof args === "object" ? args : {};
    const commit = a.commit || {};
    const payloadObj = a.payloadObj || {};
    const stateObj = a.stateObj || {};
    const pins = Array.isArray(a.pins) ? a.pins.map((p) => JSON.parse(JSON.stringify(p))) : [];
    const sha = String(commit.short_sha || (commit.sha ? String(commit.sha).slice(0, 7) : ""));
    const date = String(commit.timestamp || commit.date || "");
    const viewHash = a.viewHash
      ? String(a.viewHash)
      : `#v=1&tab=${encodeURIComponent(String(stateObj.activeTab || "panel-investigate"))}&z=${Number(stateObj.zoomLevel || 0)}&lens=${encodeURIComponent(String(stateObj.lens || "architecture"))}`;

    return {
      schema_version: 1,
      id: String(a.id || `inv-${Date.now()}`),
      saved_at: String(a.savedAt || new Date().toISOString()),
      author_declared: {
        title: String(a.title || "Untitled Investigation"),
        question: String(a.question || ""),
        user_notes: String(a.userNotes || ""),
      },
      collected_facts: {
        repo_name: String(payloadObj.repo_name || ""),
        branch: String(stateObj.activeBranch || ""),
        commit_sha: sha,
        commit_date: date,
        view_hash: viewHash,
        pinned_evidences: pins,
        active_query_summary: String(a.activeQuerySummary || ""),
        active_comparison_summary: String(a.activeComparisonSummary || ""),
      },
    };
  }

  /**
   * Render Investigation Evidence Pack as Markdown with separate author and facts headings.
   */
  function formatInvestigationMarkdown(pack) {
    const p = pack && typeof pack === "object" ? pack : {};
    const author = p.author_declared || {};
    const facts = p.collected_facts || {};
    const pins = Array.isArray(facts.pinned_evidences) ? facts.pinned_evidences : [];
    const lines = [
      `# ${author.title || "Untitled Investigation"}`,
      "",
      `- **Repository**: ${facts.repo_name || "unknown"}`,
      `- **Branch**: ${facts.branch || "unknown"}`,
      `- **Commit SHA**: ${facts.commit_sha || "unknown"}`,
      `- **Commit Date**: ${facts.commit_date || "unknown"}`,
      `- **View Hash**: ${facts.view_hash || ""}`,
      `- **Saved At**: ${p.saved_at || ""}`,
      "",
      "## Author-Declared Notes",
      "",
      `- **Research Question**: ${author.question || "(none)"}`,
      "",
      author.user_notes ? String(author.user_notes) : "(no author notes recorded)",
      "",
      "## Collected Facts & Pinned Evidences",
      "",
    ];
    if (facts.active_query_summary) lines.push(`- **Active Query**: ${facts.active_query_summary}`);
    if (facts.active_comparison_summary) lines.push(`- **Active Comparison**: ${facts.active_comparison_summary}`);
    if (!pins.length) {
      lines.push("- (no pinned evidences)");
    } else {
      for (const pin of pins) {
        if (pin.kind === "edge") {
          lines.push(`- **[edge]** ${pin.label || `${pin.source} -> ${pin.target}`} (scope: ${pin.scope || "modules"})`);
        } else if (pin.kind === "ref") {
          lines.push(`- **[ref]** ${pin.label || pin.id}`);
        } else {
          const metricsText = pin.metrics && Object.keys(pin.metrics).length
            ? ` · ${Object.entries(pin.metrics).map(([k, v]) => `${k}=${v}`).join(", ")}`
            : "";
          lines.push(`- **[entity]** ${pin.label || pin.id}${metricsText}`);
        }
      }
    }
    return lines.join("\n") + "\n";
  }

  /**
   * Compare a saved Investigation Pack against the active commit snapshot to detect drift.
   */
  function checkInvestigationDrift(pack, currentCommit) {
    const facts = (pack && pack.collected_facts) || {};
    const savedSha = String(facts.commit_sha || "");
    const curSha = currentCommit
      ? String(currentCommit.short_sha || (currentCommit.sha ? String(currentCommit.sha).slice(0, 7) : ""))
      : "";
    const commitChanged = Boolean(savedSha && curSha && savedSha !== curSha);

    const entityMap = new Map();
    if (currentCommit) {
      for (const c of currentCommit.contexts || []) {
        if (c && c.id) entityMap.set(String(c.id), c);
      }
      for (const m of currentCommit.modules || []) {
        if (m && m.id) entityMap.set(String(m.id), m);
        for (const cls of (m && m.classes) || []) {
          if (cls && cls.id) entityMap.set(String(cls.id), cls);
        }
        for (const fn of (m && m.functions) || []) {
          if (fn && fn.id) entityMap.set(String(fn.id), fn);
        }
      }
    }

    const edgeSets = {
      contexts: new Set(((currentCommit && currentCommit.edges && currentCommit.edges.context_deps) || []).map((e) => `${e.source}->${e.target}`)),
      modules: new Set(((currentCommit && currentCommit.edges && currentCommit.edges.module_deps) || []).map((e) => `${e.source}->${e.target}`)),
      calls: new Set(((currentCommit && currentCommit.edges && currentCommit.edges.calls) || []).map((e) => `${e.source}->${e.target}`)),
    };

    const missingEntities = [];
    const removedEdges = [];
    const changedMetrics = [];
    const unavailableFields = [];

    for (const pin of Array.isArray(facts.pinned_evidences) ? facts.pinned_evidences : []) {
      if (pin.kind === "edge") {
        const key = `${pin.source}->${pin.target}`;
        const scopeSet = edgeSets[pin.scope] || edgeSets.modules;
        if (!scopeSet.has(key)) removedEdges.push(key);
      } else if (pin.kind === "entity" && pin.id) {
        const cur = entityMap.get(String(pin.id));
        if (!cur) {
          missingEntities.push(String(pin.id));
        } else if (pin.metrics && typeof pin.metrics === "object") {
          for (const [mKey, beforeVal] of Object.entries(pin.metrics)) {
            const afterVal = cur[mKey];
            if (afterVal === undefined || afterVal === null) {
              unavailableFields.push({ id: String(pin.id), metric: mKey });
            } else if (afterVal !== beforeVal) {
              changedMetrics.push({ id: String(pin.id), metric: mKey, before: beforeVal, after: afterVal });
            }
          }
        }
      }
    }

    const hasDrift = commitChanged || missingEntities.length > 0 || removedEdges.length > 0 || changedMetrics.length > 0 || unavailableFields.length > 0;
    const parts = [];
    if (commitChanged) parts.push(`commit ${savedSha} → ${curSha}`);
    if (missingEntities.length) parts.push(`${missingEntities.length} missing entit${missingEntities.length === 1 ? "y" : "ies"}`);
    if (removedEdges.length) parts.push(`${removedEdges.length} removed edge${removedEdges.length === 1 ? "" : "s"}`);
    if (changedMetrics.length) parts.push(`${changedMetrics.length} changed metric${changedMetrics.length === 1 ? "" : "s"}`);
    if (unavailableFields.length) parts.push(`${unavailableFields.length} unavailable field${unavailableFields.length === 1 ? "" : "s"}`);
    const summary = hasDrift ? `Drift detected: ${parts.join(" · ")}` : "No drift detected against current snapshot.";

    return {
      hasDrift,
      commitChanged,
      missingEntities,
      removedEdges,
      changedMetrics,
      unavailableFields,
      summary,
    };
  }

  const INVEST_STORAGE_KEY = "atl_investigations_v1";

  function loadSavedInvestigations() {
    try {
      const raw = window.localStorage.getItem(INVEST_STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed.filter((item) => item && typeof item === "object" && item.author_declared && item.collected_facts) : [];
    } catch (_err) {
      return [];
    }
  }

  function saveSavedInvestigations(list) {
    try {
      window.localStorage.setItem(INVEST_STORAGE_KEY, JSON.stringify(list));
    } catch (_err) {
      // Ignore quota or unavailable localStorage errors gracefully.
    }
  }

  function collectScopeNodeOptions(commit, scope) {
    if (!commit) return [];
    if (scope === "contexts") {
      return (commit.contexts || []).map((c) => ({ id: String(c.id), label: String(c.name || c.id) }));
    }
    if (scope === "modules") {
      return (commit.modules || []).map((m) => ({ id: String(m.id), label: String(m.module_name || m.short_name || m.id) }));
    }
    const callIds = new Set();
    for (const e of (commit.edges && commit.edges.calls) || []) {
      if (e && e.source) callIds.add(String(e.source));
      if (e && e.target) callIds.add(String(e.target));
    }
    return Array.from(callIds).sort().map((id) => ({ id, label: id }));
  }

  function populateSelectOptions(sel, items, selectedVal, placeholder) {
    if (!sel) return;
    clear(sel);
    if (placeholder) sel.appendChild(el("option", { value: "", text: placeholder }));
    for (const item of items) {
      sel.appendChild(el("option", { value: item.id, text: item.label, selected: item.id === selectedVal }));
    }
  }

  function openEdgeInspectorFromHop(hop, scope) {
    const commit = getActiveCommit();
    if (!commit || !hop) return;
    const edgeKind = scope === "contexts" ? "context" : (scope === "calls" ? "call" : "module");
    state.selectedEdge = {
      source: hop.source,
      target: hop.target,
      edgeKind,
      weight: hop.weight,
      evidences: hop.evidences || [],
      isCycle: Boolean(hop.isCycle),
    };
    state.showRulesInInspector = false;
    state.showCyclesInInspector = false;
    state.activeDocId = null;
    const insp = document.getElementById("inspector");
    if (insp) insp.classList.remove("is-collapsed");
    renderInspector();
  }

  function highlightPathOnBlueprint(pathObj, scope) {
    if (!pathObj || !Array.isArray(pathObj.nodes) || !pathObj.nodes.length) return;
    state.zoomLevel = scope === "contexts" ? 0 : (scope === "calls" ? 3 : 1);
    const graphTab = document.getElementById("tab-graph");
    if (graphTab) activateTab(graphTab);
    window.setTimeout(() => {
      if (!cyInstance || cyInstance.destroyed()) return;
      const nodeSet = new Set(pathObj.nodes);
      const edgeSet = new Set((pathObj.hops || []).map((h) => `${h.source}->${h.target}`));
      cyInstance.batch(() => {
        cyInstance.elements().removeClass("is-selected blast-edge-down dimmed").addClass("dimmed");
        cyInstance.nodes().forEach((n) => {
          if (nodeSet.has(n.id())) {
            n.removeClass("dimmed").addClass("is-selected");
          }
        });
        cyInstance.edges().forEach((e) => {
          if (edgeSet.has(`${e.data("source")}->${e.data("target")}`)) {
            e.removeClass("dimmed").addClass("blast-edge-down");
          }
        });
      });
    }, 60);
  }

  function renderPathResults() {
    const listEl = document.getElementById("path-results-list");
    if (!listEl) return;
    clear(listEl);
    const res = state.pathResult;
    if (!res) {
      listEl.appendChild(el("div", { className: "path-empty-reason", text: "Choose source and target nodes, then click Find Paths." }));
      return;
    }
    if (!res.found) {
      listEl.appendChild(el("div", { className: "path-empty-reason", text: res.emptyReason }));
      return;
    }
    if (res.truncated) {
      listEl.appendChild(el("div", { className: "query-warnings", text: `Search truncated at maxPaths=${res.params.maxPaths} (maxDepth=${res.params.maxDepth}).` }));
    }
    res.paths.forEach((p, idx) => {
      const card = el("div", {
        className: `path-result-card${idx === state.pathSelectedIdx ? " is-selected" : ""}`,
        onClick: () => {
          state.pathSelectedIdx = idx;
          renderPathResults();
        },
      });
      card.appendChild(el("div", { className: "path-result-header" },
        el("strong", { text: `Path ${idx + 1} (${p.hops.length} hop${p.hops.length === 1 ? "" : "s"})` }),
        el("span", { className: "mono", text: p.nodes.join(" → ") })
      ));
      const hopsRow = el("div", { className: "path-hops-row" });
      for (const hop of p.hops) {
        const evCount = Array.isArray(hop.evidences) ? hop.evidences.length : 0;
        hopsRow.appendChild(el("button", {
          type: "button",
          className: `path-hop-btn${hop.isCycle ? " is-cycle" : ""}`,
          text: `${hop.source} → ${hop.target}${evCount ? ` (${evCount} ev)` : ""}`,
          title: "Open Edge Inspector with file:line evidences",
          onClick: (e) => {
            e.stopPropagation();
            openEdgeInspectorFromHop(hop, res.params.scope);
          },
        }));
      }
      card.appendChild(hopsRow);
      listEl.appendChild(card);
    });
  }

  function renderPathsPane() {
    const commit = getActiveCommit();
    const scopeSel = document.getElementById("path-scope-select");
    const modeSel = document.getElementById("path-mode-select");
    const dirSel = document.getElementById("path-direction-select");
    const depthInput = document.getElementById("path-max-depth");
    if (scopeSel) scopeSel.value = state.pathScope;
    if (modeSel) modeSel.value = state.pathMode;
    if (dirSel) dirSel.value = state.pathDirection;
    if (depthInput) depthInput.value = String(state.pathMaxDepth);

    const nodes = collectScopeNodeOptions(commit, state.pathScope);
    if (!state.pathSourceId && nodes.length >= 1) state.pathSourceId = nodes[0].id;
    if (!state.pathTargetId && nodes.length >= 2) state.pathTargetId = nodes[1].id;
    populateSelectOptions(document.getElementById("path-source-select"), nodes, state.pathSourceId, "Select source...");
    populateSelectOptions(document.getElementById("path-target-select"), nodes, state.pathTargetId, "Select target...");
    renderPathResults();
  }

  function syncSimArgVisibility() {
    const nodeGrp = document.getElementById("sim-node-group");
    const edgeGrp = document.getElementById("sim-edge-group");
    const repGrp = document.getElementById("sim-replace-group");
    if (nodeGrp) nodeGrp.hidden = state.simOp !== "remove_node";
    if (edgeGrp) edgeGrp.hidden = state.simOp === "remove_node";
    if (repGrp) repGrp.hidden = state.simOp !== "replace_edge";
  }

  function renderSimResults() {
    const grid = document.getElementById("sim-results-grid");
    if (!grid) return;
    clear(grid);
    const res = state.simLastResult;
    if (!res) return;
    if (res.error) {
      grid.appendChild(el("div", { className: "query-warnings", text: res.error }));
      return;
    }

    const makeListChips = (ids) => {
      const wrap = el("div", { className: "sim-affected-list" });
      if (!ids.length) {
        wrap.appendChild(el("span", { className: "subbar-note", text: "None" }));
        return wrap;
      }
      const commit = getActiveCommit();
      for (const id of ids) {
        wrap.appendChild(el("button", {
          type: "button",
          className: "btn btn-sm",
          text: id,
          onClick: () => {
            const list = res.scope === "contexts" ? (commit && commit.contexts) || [] : (commit && commit.modules) || [];
            const rec = list.find((item) => item && item.id === id);
            if (rec) {
              selectEntity({
                kind: res.scope === "contexts" ? "context" : "module",
                id: rec.id,
                name: rec.name || rec.short_name || rec.module_name || rec.id,
                context: res.scope === "contexts" ? rec.id : rec.context,
                module: res.scope === "contexts" ? null : rec.id,
                data: rec,
              });
            }
          },
        }));
      }
      return wrap;
    };

    const beforeCard = el("div", { className: "sim-summary-card" },
      el("h3", { className: "card-title", text: "Before (Baseline)" }),
      el("div", { text: `Edges: ${res.edgesBeforeCount}` }),
      el("div", { text: `Tarjan SCC Cycles: ${res.cyclesBefore.length}` }),
      el("div", { text: `Rule Violations: ${res.violationsBefore.length}` })
    );
    const afterCard = el("div", { className: "sim-summary-card" },
      el("h3", { className: "card-title", text: "After (Simulated)" }),
      el("div", { text: `Edges: ${res.edgesAfterCount}` }),
      el("div", { text: `Tarjan SCC Cycles: ${res.cyclesAfter.length} (resolved: ${res.cyclesResolved.length}, created: ${res.cyclesCreated.length})` }),
      el("div", { text: `Rule Violations: ${res.violationsAfter.length} (resolved: ${res.violationsResolved.length}, created: ${res.violationsCreated.length})` })
    );
    const depCard = el("div", { className: "sim-summary-card" },
      el("h3", { className: "card-title", text: `Affected Dependents (Direct: ${res.affectedDirectDependents.length} · Transitive: ${res.affectedTransitiveDependents.length})` }),
      makeListChips(res.affectedTransitiveDependents)
    );
    const orphanCard = el("div", { className: "sim-summary-card" },
      el("h3", { className: "card-title", text: `Newly Orphaned Nodes (${res.newOrphans.length})` }),
      makeListChips(res.newOrphans)
    );
    grid.appendChild(beforeCard);
    grid.appendChild(afterCard);
    grid.appendChild(depCard);
    grid.appendChild(orphanCard);
  }

  function renderSimulatePane() {
    const commit = getActiveCommit();
    const scopeSel = document.getElementById("sim-scope-select");
    const opSel = document.getElementById("sim-op-select");
    if (scopeSel) scopeSel.value = state.simScope;
    if (opSel) opSel.value = state.simOp;
    const nodes = collectScopeNodeOptions(commit, state.simScope);
    if (!state.simNodeId && nodes.length >= 1) state.simNodeId = nodes[0].id;
    if (!state.simEdgeSource && nodes.length >= 1) state.simEdgeSource = nodes[0].id;
    if (!state.simEdgeTarget && nodes.length >= 2) state.simEdgeTarget = nodes[1].id;
    if (!state.simReplacementTarget && nodes.length >= 3) state.simReplacementTarget = nodes[2].id;
    populateSelectOptions(document.getElementById("sim-node-select"), nodes, state.simNodeId, "Select node...");
    populateSelectOptions(document.getElementById("sim-edge-source-select"), nodes, state.simEdgeSource, "Select source...");
    populateSelectOptions(document.getElementById("sim-edge-target-select"), nodes, state.simEdgeTarget, "Select target...");
    populateSelectOptions(document.getElementById("sim-replace-target-select"), nodes, state.simReplacementTarget, "Select target...");
    syncSimArgVisibility();
    renderSimResults();
  }

  function pinToInvestigationNotebook(pinObj) {
    if (!pinObj) return;
    const key = pinObj.kind === "edge"
      ? `edge:${pinObj.scope || "modules"}:${pinObj.source}->${pinObj.target}`
      : `${pinObj.kind}:${pinObj.id}`;
    if (!state.notebookPins.some((p) => (p.kind === "edge" ? `edge:${p.scope || "modules"}:${p.source}->${p.target}` : `${p.kind}:${p.id}`) === key)) {
      state.notebookPins.push(pinObj);
    }
    state.investigateMode = "notebook";
    const invTab = document.getElementById("tab-investigate");
    if (invTab) activateTab(invTab);
  }

  function getCurrentNotebookPackFromUI() {
    const titleEl = document.getElementById("nb-title");
    const qEl = document.getElementById("nb-question");
    const nEl = document.getElementById("nb-notes");
    return buildInvestigationPack({
      title: titleEl ? titleEl.value.trim() : "Untitled Investigation",
      question: qEl ? qEl.value.trim() : "",
      userNotes: nEl ? nEl.value : "",
      pins: state.notebookPins,
      stateObj: state,
      commit: getActiveCommit(),
      payloadObj: payload,
      viewHash: serializeAtlasHashState(state, getActiveCommit()),
      activeQuerySummary: state.queryLastResult ? `${state.queryLastResult.matchedCount}/${state.queryLastResult.totalEvaluated} (${state.queryLastResult.conditionsText})` : "",
    });
  }

  function renderNotebookPane() {
    const pinsCount = document.getElementById("nb-pins-count");
    if (pinsCount) pinsCount.textContent = `${state.notebookPins.length} pin${state.notebookPins.length === 1 ? "" : "s"}`;

    const driftEl = document.getElementById("nb-drift-banner");
    if (driftEl) {
      if (state.notebookDrift && state.notebookDrift.hasDrift) {
        driftEl.hidden = false;
        driftEl.textContent = state.notebookDrift.summary;
      } else {
        driftEl.hidden = true;
        driftEl.textContent = "";
      }
    }

    const pinsList = document.getElementById("nb-pins-list");
    if (pinsList) {
      clear(pinsList);
      if (!state.notebookPins.length) {
        pinsList.appendChild(el("div", { className: "subbar-note", text: "Use \"Pin to Notebook\" inside any Node, Edge, or ADR Inspector to collect facts here." }));
      } else {
        state.notebookPins.forEach((pin, idx) => {
          pinsList.appendChild(el("div", { className: "nb-pin-row" },
            el("span", { className: "mono", text: `[${pin.kind}] ${pin.label || pin.id || `${pin.source} -> ${pin.target}`}` }),
            el("button", {
              type: "button",
              className: "btn btn-sm",
              text: "Remove",
              onClick: () => {
                state.notebookPins.splice(idx, 1);
                renderNotebookPane();
              },
            })
          ));
        });
      }
    }

    const savedList = document.getElementById("nb-saved-list");
    if (savedList) {
      clear(savedList);
      const saved = loadSavedInvestigations();
      if (!saved.length) {
        savedList.appendChild(el("div", { className: "subbar-note", text: "No saved investigations yet." }));
      } else {
        for (const pack of saved) {
          const author = pack.author_declared || {};
          const facts = pack.collected_facts || {};
          savedList.appendChild(el("div", { className: "nb-saved-card" },
            el("div", { className: "nb-saved-meta" },
              el("strong", { text: author.title || "Untitled Investigation" }),
              el("span", { className: "subbar-note mono", text: `${facts.repo_name || ""} · ${facts.commit_sha || ""} · ${(facts.pinned_evidences || []).length} pin(s)` })
            ),
            el("div", { className: "nb-saved-actions" },
              el("button", {
                type: "button",
                className: "btn btn-sm",
                text: "Reopen",
                onClick: () => {
                  const titleEl = document.getElementById("nb-title");
                  const qEl = document.getElementById("nb-question");
                  const nEl = document.getElementById("nb-notes");
                  if (titleEl) titleEl.value = author.title || "";
                  if (qEl) qEl.value = author.question || "";
                  if (nEl) nEl.value = author.user_notes || "";
                  state.notebookPins = Array.isArray(facts.pinned_evidences) ? JSON.parse(JSON.stringify(facts.pinned_evidences)) : [];
                  state.notebookDrift = checkInvestigationDrift(pack, getActiveCommit());
                  if (facts.view_hash && facts.view_hash.startsWith("#v=1")) {
                    restoreAtlasHashState(facts.view_hash);
                  }
                  renderNotebookPane();
                },
              }),
              el("button", {
                type: "button",
                className: "btn btn-sm",
                text: "Delete",
                onClick: () => {
                  saveSavedInvestigations(loadSavedInvestigations().filter((item) => item.id !== pack.id));
                  renderNotebookPane();
                },
              })
            )
          ));
        }
      }
    }
  }

  function initWave20bWorkbench() {
    const pathScopeSel = document.getElementById("path-scope-select");
    if (pathScopeSel) {
      pathScopeSel.addEventListener("change", () => {
        state.pathScope = pathScopeSel.value || "contexts";
        state.pathSourceId = "";
        state.pathTargetId = "";
        state.pathResult = null;
        renderPathsPane();
      });
    }
    const pathSrc = document.getElementById("path-source-select");
    if (pathSrc) pathSrc.addEventListener("change", () => { state.pathSourceId = pathSrc.value; });
    const pathTgt = document.getElementById("path-target-select");
    if (pathTgt) pathTgt.addEventListener("change", () => { state.pathTargetId = pathTgt.value; });
    const pathMode = document.getElementById("path-mode-select");
    if (pathMode) pathMode.addEventListener("change", () => { state.pathMode = pathMode.value || "shortest"; });
    const pathDir = document.getElementById("path-direction-select");
    if (pathDir) pathDir.addEventListener("change", () => { state.pathDirection = pathDir.value || "forward"; });
    const pathDepth = document.getElementById("path-max-depth");
    if (pathDepth) pathDepth.addEventListener("change", () => { state.pathMaxDepth = Number(pathDepth.value || 8); });
    const pathSwap = document.getElementById("btn-path-swap");
    if (pathSwap) {
      pathSwap.addEventListener("click", () => {
        const tmp = state.pathSourceId;
        state.pathSourceId = state.pathTargetId;
        state.pathTargetId = tmp;
        renderPathsPane();
      });
    }
    const findPathsBtn = document.getElementById("btn-find-paths");
    if (findPathsBtn) {
      findPathsBtn.addEventListener("click", () => {
        state.pathResult = findDeterministicPaths(getActiveCommit(), {
          sourceId: state.pathSourceId,
          targetId: state.pathTargetId,
          scope: state.pathScope,
          mode: state.pathMode,
          direction: state.pathDirection,
          maxPaths: 10,
          maxDepth: state.pathMaxDepth,
        });
        state.pathSelectedIdx = 0;
        renderPathResults();
      });
    }
    const highlightPathBtn = document.getElementById("btn-highlight-path");
    if (highlightPathBtn) {
      highlightPathBtn.addEventListener("click", () => {
        if (!state.pathResult || !state.pathResult.found) return;
        const pathObj = state.pathResult.paths[state.pathSelectedIdx] || state.pathResult.paths[0];
        highlightPathOnBlueprint(pathObj, state.pathResult.params.scope);
      });
    }

    const simScope = document.getElementById("sim-scope-select");
    if (simScope) {
      simScope.addEventListener("change", () => {
        state.simScope = simScope.value || "contexts";
        state.simNodeId = "";
        state.simEdgeSource = "";
        state.simEdgeTarget = "";
        state.simReplacementTarget = "";
        state.simLastResult = null;
        renderSimulatePane();
      });
    }
    const simOp = document.getElementById("sim-op-select");
    if (simOp) {
      simOp.addEventListener("change", () => {
        state.simOp = simOp.value || "remove_node";
        syncSimArgVisibility();
      });
    }
    const simNode = document.getElementById("sim-node-select");
    if (simNode) simNode.addEventListener("change", () => { state.simNodeId = simNode.value; });
    const simSrc = document.getElementById("sim-edge-source-select");
    if (simSrc) simSrc.addEventListener("change", () => { state.simEdgeSource = simSrc.value; });
    const simTgt = document.getElementById("sim-edge-target-select");
    if (simTgt) simTgt.addEventListener("change", () => { state.simEdgeTarget = simTgt.value; });
    const simRep = document.getElementById("sim-replace-target-select");
    if (simRep) simRep.addEventListener("change", () => { state.simReplacementTarget = simRep.value; });
    const runSimBtn = document.getElementById("btn-run-sim");
    if (runSimBtn) {
      runSimBtn.addEventListener("click", () => {
        state.simLastResult = simulateStructuralCut(getActiveCommit(), {
          scope: state.simScope,
          op: state.simOp,
          nodeId: state.simNodeId,
          edgeSource: state.simEdgeSource,
          edgeTarget: state.simEdgeTarget,
          replacementTarget: state.simReplacementTarget,
        });
        renderSimResults();
      });
    }
    const discardSimBtn = document.getElementById("btn-discard-sim");
    if (discardSimBtn) {
      discardSimBtn.addEventListener("click", () => {
        state.simLastResult = null;
        renderSimResults();
      });
    }

    const saveNbBtn = document.getElementById("btn-save-investigation");
    if (saveNbBtn) {
      saveNbBtn.addEventListener("click", () => {
        const pack = getCurrentNotebookPackFromUI();
        const existing = loadSavedInvestigations();
        existing.unshift(pack);
        saveSavedInvestigations(existing);
        state.notebookDrift = null;
        renderNotebookPane();
      });
    }
    const exportNbMd = document.getElementById("btn-export-nb-md");
    if (exportNbMd) {
      exportNbMd.addEventListener("click", () => {
        const md = formatInvestigationMarkdown(getCurrentNotebookPackFromUI());
        downloadBlob(new Blob([md], { type: "text/markdown;charset=utf-8" }), "atl-investigation-pack.md");
      });
    }
    const exportNbJson = document.getElementById("btn-export-nb-json");
    if (exportNbJson) {
      exportNbJson.addEventListener("click", () => {
        const jsonText = JSON.stringify(getCurrentNotebookPackFromUI(), null, 2);
        downloadBlob(new Blob([jsonText], { type: "application/json;charset=utf-8" }), "atl-investigation-pack.json");
      });
    }

    const effKindSel = document.getElementById("effects-kind-filter");
    if (effKindSel) {
      effKindSel.addEventListener("change", () => {
        state.effectsKindFilter = effKindSel.value || "all";
        renderEffectsPane();
      });
    }
    const effCatSel = document.getElementById("effects-category-filter");
    if (effCatSel) {
      effCatSel.addEventListener("change", () => {
        state.effectsCategoryFilter = effCatSel.value || "all";
        renderEffectsPane();
      });
    }
    const effPurSel = document.getElementById("effects-purity-filter");
    if (effPurSel) {
      effPurSel.addEventListener("change", () => {
        state.effectsPurityFilter = effPurSel.value || "all";
        renderEffectsPane();
      });
    }
    const effSearch = document.getElementById("effects-search-input");
    if (effSearch) {
      effSearch.addEventListener("input", () => {
        state.effectsSearchQuery = effSearch.value || "";
        renderEffectsPane();
      });
    }
    document.querySelectorAll(".effects-sort-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextKey = btn.dataset.sort || "purity";
        if (state.effectsSortKey === nextKey) {
          state.effectsSortDir = state.effectsSortDir === "asc" ? "desc" : "asc";
        } else {
          state.effectsSortKey = nextKey;
          state.effectsSortDir = nextKey === "name" || nextKey === "kind" || nextKey === "context" ? "asc" : "desc";
        }
        renderEffectsPane();
      });
    });

    const cfgFilterSel = document.getElementById("config-filter-select");
    if (cfgFilterSel) {
      cfgFilterSel.addEventListener("change", () => {
        state.configFilter = cfgFilterSel.value || "all";
        renderConfigPane();
      });
    }
    const cfgSearch = document.getElementById("config-search-input");
    if (cfgSearch) {
      cfgSearch.addEventListener("input", () => {
        state.configSearchQuery = cfgSearch.value || "";
        renderConfigPane();
      });
    }
    document.querySelectorAll(".config-sort-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextKey = btn.dataset.sort || "name";
        if (state.configSortKey === nextKey) {
          state.configSortDir = state.configSortDir === "asc" ? "desc" : "asc";
        } else {
          state.configSortKey = nextKey;
          state.configSortDir = nextKey === "required" || nextKey === "doc" || nextKey === "secret" || nextKey === "consumers" ? "desc" : "asc";
        }
        renderConfigPane();
      });
    });

    const surfBaseSel = document.getElementById("surface-base-select");
    if (surfBaseSel) {
      surfBaseSel.addEventListener("change", () => {
        state.surfaceBaseIndex = Number(surfBaseSel.value);
        renderSurfacePane();
      });
    }
    const surfTargetSel = document.getElementById("surface-target-select");
    if (surfTargetSel) {
      surfTargetSel.addEventListener("change", () => {
        state.surfaceTargetIndex = Number(surfTargetSel.value);
        renderSurfacePane();
      });
    }
    const surfFilterSel = document.getElementById("surface-filter-select");
    if (surfFilterSel) {
      surfFilterSel.addEventListener("change", () => {
        state.surfaceFilter = surfFilterSel.value || "all";
        renderSurfacePane();
      });
    }
    const surfSearch = document.getElementById("surface-search-input");
    if (surfSearch) {
      surfSearch.addEventListener("input", () => {
        state.surfaceSearchQuery = surfSearch.value || "";
        renderSurfacePane();
      });
    }
    document.querySelectorAll(".surface-sort-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextKey = btn.dataset.sort || "symbol";
        if (state.surfaceSortKey === nextKey) {
          state.surfaceSortDir = state.surfaceSortDir === "asc" ? "desc" : "asc";
        } else {
          state.surfaceSortKey = nextKey;
          state.surfaceSortDir = "asc";
        }
        renderSurfacePane();
      });
    });

    const depsBaseSel = document.getElementById("deps-base-select");
    if (depsBaseSel) {
      depsBaseSel.addEventListener("change", () => {
        state.depsBaseIndex = Number(depsBaseSel.value);
        renderDepsPane();
      });
    }
    const depsFilterSel = document.getElementById("deps-filter-select");
    if (depsFilterSel) {
      depsFilterSel.addEventListener("change", () => {
        state.depsFilter = depsFilterSel.value || "all";
        renderDepsPane();
      });
    }
    const depsSearch = document.getElementById("deps-search-input");
    if (depsSearch) {
      depsSearch.addEventListener("input", () => {
        state.depsSearchQuery = depsSearch.value || "";
        renderDepsPane();
      });
    }
    document.querySelectorAll(".deps-sort-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextKey = btn.dataset.sort || "name";
        if (state.depsSortKey === nextKey) {
          state.depsSortDir = state.depsSortDir === "asc" ? "desc" : "asc";
        } else {
          state.depsSortKey = nextKey;
          state.depsSortDir = nextKey === "consumers" ? "desc" : "asc";
        }
        renderDepsPane();
      });
    });

    const persFilterSel = document.getElementById("persistence-filter-select");
    if (persFilterSel) {
      persFilterSel.addEventListener("change", () => {
        state.persistenceFilter = persFilterSel.value || "all";
        renderPersistencePane();
      });
    }
    const persSearch = document.getElementById("persistence-search-input");
    if (persSearch) {
      persSearch.addEventListener("input", () => {
        state.persistenceSearchQuery = persSearch.value || "";
        renderPersistencePane();
      });
    }

    const evFilterSel = document.getElementById("events-filter-select");
    if (evFilterSel) {
      evFilterSel.addEventListener("change", () => {
        state.eventsFilter = evFilterSel.value || "all";
        renderEventsPane();
      });
    }
    const evSearch = document.getElementById("events-search-input");
    if (evSearch) {
      evSearch.addEventListener("input", () => {
        state.eventsSearchQuery = evSearch.value || "";
        renderEventsPane();
      });
    }

    const errFilterSel = document.getElementById("errors-filter-select");
    if (errFilterSel) {
      errFilterSel.addEventListener("change", () => {
        state.errorsFilter = errFilterSel.value || "all";
        renderErrorsPane();
      });
    }
    const errSearch = document.getElementById("errors-search-input");
    if (errSearch) {
      errSearch.addEventListener("input", () => {
        state.errorsSearchQuery = errSearch.value || "";
        renderErrorsPane();
      });
    }

    const concMap = [
      ["chk-conc-async", "async"],
      ["chk-conc-threads", "thread"],
      ["chk-conc-processes", "process"],
      ["chk-conc-locks", "lock"],
      ["chk-conc-shared", "shared"],
    ];
    for (const [elId, key] of concMap) {
      const chk = document.getElementById(elId);
      if (chk) {
        chk.addEventListener("change", () => {
          state.concurrencyKinds[key] = Boolean(chk.checked);
          renderConcurrencyPane();
        });
      }
    }
    const concSearch = document.getElementById("concurrency-search-input");
    if (concSearch) {
      concSearch.addEventListener("input", () => {
        state.concurrencySearchQuery = concSearch.value || "";
        renderConcurrencyPane();
      });
    }

    const ownPeriodSel = document.getElementById("ownership-period-select");
    if (ownPeriodSel) {
      ownPeriodSel.addEventListener("change", () => {
        state.ownershipPeriod = ownPeriodSel.value || "all";
        renderOwnershipPane();
        renderInspector();
      });
    }
    const ownFilterSel = document.getElementById("ownership-filter-select");
    if (ownFilterSel) {
      ownFilterSel.addEventListener("change", () => {
        state.ownershipFilter = ownFilterSel.value || "all";
        renderOwnershipPane();
      });
    }
    const ownSearch = document.getElementById("ownership-search-input");
    if (ownSearch) {
      ownSearch.addEventListener("input", () => {
        state.ownershipSearchQuery = ownSearch.value || "";
        renderOwnershipPane();
      });
    }

    const dupKindSel = document.getElementById("duplication-kind-select");
    if (dupKindSel) {
      dupKindSel.addEventListener("change", () => {
        state.duplicationKindFilter = dupKindSel.value || "all";
        renderDuplicationPane();
      });
    }
    const dupExclMap = [
      ["chk-dup-hide-generated", "duplicationHideGenerated"],
      ["chk-dup-hide-test", "duplicationHideTest"],
      ["chk-dup-hide-adapter", "duplicationHideAdapter"],
    ];
    for (const [elId, stateKey] of dupExclMap) {
      const chk = document.getElementById(elId);
      if (chk) {
        chk.addEventListener("change", () => {
          state[stateKey] = Boolean(chk.checked);
          renderDuplicationPane();
        });
      }
    }
    const dupSelA = document.getElementById("dup-occ-select-a");
    if (dupSelA) {
      dupSelA.addEventListener("change", () => {
        state.duplicationOccIdxA = Number(dupSelA.value || 0);
        renderDuplicationPane();
      });
    }
    const dupSelB = document.getElementById("dup-occ-select-b");
    if (dupSelB) {
      dupSelB.addEventListener("change", () => {
        state.duplicationOccIdxB = Number(dupSelB.value || 0);
        renderDuplicationPane();
      });
    }
    const dupCloseBtn = document.getElementById("btn-dup-close-compare");
    if (dupCloseBtn) {
      dupCloseBtn.addEventListener("click", () => {
        state.duplicationSelectedGroupId = "";
        const card = document.getElementById("duplication-compare-card");
        if (card) card.hidden = true;
        renderDuplicationPane();
      });
    }

    const runtimeFileInput = document.getElementById("runtime-artifact-file-input");
    if (runtimeFileInput) {
      runtimeFileInput.addEventListener("change", () => {
        const file = runtimeFileInput.files && runtimeFileInput.files[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = () => {
          try {
            const parsed = JSON.parse(String(reader.result || ""));
            reconcileRuntimeArtifactJs(parsed, getActiveCommit());
            state.uploadedRuntimeArtifact = parsed;
            state.runtimeUploadError = "";
            renderRuntimePane();
            if (state.lens === "runtime") renderAll();
          } catch (err) {
            state.runtimeUploadError = `Invalid runtime artifact JSON: ${err && err.message ? err.message : String(err)}`;
            renderRuntimePane();
          }
        };
        reader.onerror = () => {
          state.runtimeUploadError = "Failed to read selected runtime artifact file.";
          renderRuntimePane();
        };
        reader.readAsText(file);
      });
    }

    const runtimeClearBtn = document.getElementById("btn-clear-runtime-artifact");
    if (runtimeClearBtn) {
      runtimeClearBtn.addEventListener("click", () => {
        state.uploadedRuntimeArtifact = null;
        state.runtimeUploadError = "";
        const inp = document.getElementById("runtime-artifact-file-input");
        if (inp) inp.value = "";
        renderRuntimePane();
        if (state.lens === "runtime") renderAll();
      });
    }

    const runtimeStatusSel = document.getElementById("runtime-status-filter");
    if (runtimeStatusSel) {
      runtimeStatusSel.addEventListener("change", () => {
        state.runtimeStatusFilter = runtimeStatusSel.value || "all";
        renderRuntimePane();
      });
    }

    const runtimeSearch = document.getElementById("runtime-search-input");
    if (runtimeSearch) {
      runtimeSearch.addEventListener("input", () => {
        state.runtimeSearchQuery = runtimeSearch.value || "";
        renderRuntimePane();
      });
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initUI);
  else initUI();
})();
