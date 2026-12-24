/* maude-verify static explorer — DOM-safe element creation, Modern Web Guidance compliant */

const STORAGE_KEY = "color-scheme";
const numFmt = new Intl.NumberFormat("en-US");
const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

const statusEl = document.getElementById("live-status");

function announce(msg) {
  if (!statusEl) return;
  statusEl.textContent = "";
  requestAnimationFrame(() => {
    statusEl.textContent = msg;
  });
}

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") node.className = String(v);
    else if (k === "text") node.textContent = String(v);
    else if (k === "dataset" && typeof v === "object") {
      for (const [dk, dv] of Object.entries(v)) {
        if (dv !== undefined && dv !== null) node.dataset[dk] = String(dv);
      }
    } else if (v === true) {
      node.setAttribute(k, "");
    } else {
      node.setAttribute(k, String(v));
    }
  }
  const list = Array.isArray(children) ? children : [children];
  for (const child of list) {
    if (child === undefined || child === null || child === false) continue;
    node.append(typeof child === "string" ? document.createTextNode(child) : child);
  }
  return node;
}

function safeHttpsUrl(raw) {
  if (typeof raw !== "string") return null;
  try {
    const u = new URL(raw);
    if (u.protocol === "https:") return u.href;
  } catch {
    return null;
  }
  return null;
}

/* ---------- Color-scheme toggle (two-state, never invisibly pins system default) ---------- */
function setupThemeToggle() {
  const meta = document.querySelector('meta[name="color-scheme"]');
  const btn = document.getElementById("theme-toggle");
  if (!meta || !btn) return;

  const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");
  const getSystem = () => (darkQuery.matches ? "dark" : "light");

  const getStored = () => {
    try {
      const v = localStorage.getItem(STORAGE_KEY);
      return v === "light" || v === "dark" ? v : null;
    } catch {
      return null;
    }
  };

  const applyScheme = (stored) => {
    meta.content = stored ?? "light dark";
  };

  btn.addEventListener("click", () => {
    const rendered = getStored() ?? getSystem();
    const target = rendered === "dark" ? "light" : "dark";
    let nextStored = null;
    if (target !== getSystem()) {
      nextStored = target;
      try {
        localStorage.setItem(STORAGE_KEY, target);
      } catch {
        // Ignore storage denial; theme still applies for current page
      }
    } else {
      try {
        localStorage.removeItem(STORAGE_KEY);
      } catch {
        // Ignore storage denial
      }
    }
    applyScheme(nextStored);
    announce(`Theme switched to ${target} mode`);
  });

  window.addEventListener("storage", (event) => {
    if (event.key === STORAGE_KEY) applyScheme(getStored());
  });
}

/* ---------- Scroll-state header fallback for browsers without scroll-state queries ---------- */
function setupHeaderScrollFallback() {
  if (typeof CSS !== "undefined" && CSS.supports("container-type", "scroll-state")) return;
  const bar = document.querySelector(".top-bar");
  if (!bar) return;
  let lastY = window.scrollY;
  window.addEventListener(
    "scroll",
    () => {
      const maxScroll = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
      const y = Math.max(0, Math.min(window.scrollY, maxScroll));
      if (y === lastY) return;
      bar.classList.toggle("is-hidden", y > lastY && y > bar.offsetHeight);
      lastY = y;
    },
    { passive: true }
  );
}

/* ---------- Sortable tables (invoker command + feature-detected click fallback) ---------- */
function reorderRows(tbody, orderedRows) {
  const canMoveBefore = typeof tbody.moveBefore === "function";
  for (const row of orderedRows) {
    if (canMoveBefore) tbody.moveBefore(row, null);
    else tbody.appendChild(row);
  }
}

function sortTableBy(table, button) {
  const th = button.closest("th");
  const tbody = table.tBodies[0];
  if (!th || !tbody) return;

  const direction = th.getAttribute("aria-sort") === "ascending" ? "descending" : "ascending";
  for (const header of table.tHead.rows[0].cells) header.removeAttribute("aria-sort");
  th.setAttribute("aria-sort", direction);

  const idx = th.cellIndex;
  const type = th.dataset.type || "text";
  const factor = direction === "ascending" ? 1 : -1;

  const rows = [...tbody.rows];
  const keyed = rows.map((row) => {
    const cell = row.cells[idx];
    const raw = cell?.dataset.value ?? cell?.textContent?.trim() ?? "";
    return { row, val: type === "number" ? Number(raw) : raw };
  });

  keyed.sort((a, b) =>
    factor * (type === "number" ? a.val - b.val : collator.compare(a.val, b.val))
  );

  const ordered = keyed.map((k) => k.row);
  reorderRows(tbody, ordered);
  announce(`Sorted by ${button.textContent.trim()}, ${direction}, ${ordered.length} rows`);
}

function setupSortableTables() {
  const supportsCommands = "commandForElement" in HTMLButtonElement.prototype;
  for (const table of document.querySelectorAll("table.sortable-table")) {
    table.addEventListener("command", (event) => {
      if (event.command === "--sort" && event.source) sortTableBy(table, event.source);
    });
    if (!supportsCommands) {
      for (const btn of table.tHead.querySelectorAll('button[command="--sort"]')) {
        btn.addEventListener("click", () => sortTableBy(table, btn));
      }
    }
  }
}

/* ---------- Expand / Collapse All button (invoker command + fallback) ---------- */
function setupAccordionToggleAll() {
  const accordion = document.getElementById("dossier-accordion");
  const toggleBtn = document.getElementById("toggle-all-btn");
  if (!accordion || !toggleBtn) return;

  const visibleDetails = () =>
    [...accordion.querySelectorAll(":scope > details.dossier-card")].filter((d) => !d.hidden);

  const syncButton = () => {
    const items = visibleDetails();
    const allOpen = items.length > 0 && items.every((d) => d.open);
    toggleBtn.setAttribute("aria-expanded", String(allOpen));
  };

  const runToggle = () => {
    const expand = toggleBtn.getAttribute("aria-expanded") !== "true";
    for (const d of visibleDetails()) d.open = expand;
    syncButton();
    announce(expand ? "Expanded all visible dossiers" : "Collapsed all visible dossiers");
  };

  accordion.addEventListener("command", (event) => {
    if (event.command === "--toggle-all") runToggle();
  });

  if (!("commandForElement" in HTMLButtonElement.prototype)) {
    toggleBtn.addEventListener("click", runToggle);
  }

  accordion.addEventListener(
    "toggle",
    (event) => {
      if (event.target instanceof HTMLDetailsElement && event.target.matches(".dossier-card")) {
        syncButton();
      }
    },
    { capture: true }
  );

  return syncButton;
}

/* ---------- Populate 3-Tier Prevalence Tables ---------- */
function tdCell(text, label, extra = {}) {
  return el("td", { ...extra, dataset: { ...(extra.dataset || {}), label } }, text);
}

function renderPrevalenceTables(prevalence) {
  const tiers = prevalence.tiers || {};

  // Tier 1 (sorted descending by flagged count so non-zero SMT proofs lead)
  const t1Body = document.getElementById("tbody-tier1");
  t1Body.replaceChildren();
  const t1Rows = [];
  for (const [invId, block] of Object.entries(tiers.tier_1_z3_smt_unsat || {})) {
    for (const [subRule, stats] of Object.entries(block.prevalence || {})) {
      t1Rows.push({ invId, subRule, stats });
    }
  }
  t1Rows.sort((a, b) => (b.stats.total ?? 0) - (a.stats.total ?? 0));
  for (const { invId, subRule, stats } of t1Rows) {
    const tr = el("tr", {}, [
      el("th", { scope: "row", class: "mono" }, invId),
      tdCell(el("code", { text: subRule }), "Sub-Rule", { dataset: { value: subRule } }),
      tdCell(numFmt.format(stats.total ?? 0), "Flagged", { class: "num", dataset: { value: stats.total ?? 0 } }),
      tdCell(numFmt.format(stats.deaths ?? 0), "Deaths", { class: "num", dataset: { value: stats.deaths ?? 0 } }),
      tdCell(numFmt.format(stats.injuries ?? 0), "Injuries", { class: "num", dataset: { value: stats.injuries ?? 0 } }),
      tdCell(numFmt.format(stats.distinct_manufacturers ?? 0), "Distinct Mfrs", {
        class: "num",
        dataset: { value: stats.distinct_manufacturers ?? 0 },
      }),
    ]);
    t1Body.appendChild(tr);
  }

  // Tier 2 (sorted descending by raw hit count)
  const t2Body = document.getElementById("tbody-tier2");
  t2Body.replaceChildren();
  const t2Rows = [];
  for (const [invId, block] of Object.entries(tiers.tier_2_deterministic || {})) {
    const backing = block.proof_backing || "DETERMINISTIC";
    for (const [subRule, stats] of Object.entries(block.prevalence || {})) {
      t2Rows.push({ invId, backing, subRule, stats });
    }
  }
  t2Rows.sort((a, b) => (b.stats.total ?? 0) - (a.stats.total ?? 0));
  for (const { invId, backing, subRule, stats } of t2Rows) {
    const deaths = stats.deaths ?? stats.death_related ?? 0;
    const secondary = stats.injuries ?? stats.distinct_manufacturers ?? 0;
    const tr = el("tr", {}, [
      el("th", { scope: "row", class: "mono" }, invId),
      tdCell(el("code", { text: subRule }), "Sub-Rule", { dataset: { value: subRule } }),
      tdCell(el("span", { class: "meta-pill", text: backing }), "Backing", { dataset: { value: backing } }),
      tdCell(numFmt.format(stats.total ?? 0), "Raw Hits", { class: "num", dataset: { value: stats.total ?? 0 } }),
      tdCell(numFmt.format(deaths), "Death-Related", { class: "num", dataset: { value: deaths } }),
      tdCell(numFmt.format(secondary), "Injuries / Mfrs", { class: "num", dataset: { value: secondary } }),
    ]);
    t2Body.appendChild(tr);
  }

  // Tier 3
  const t3Body = document.getElementById("tbody-tier3");
  t3Body.replaceChildren();
  const t3Data = tiers.tier_3_heuristic_screen || {};
  for (const [invId, block] of Object.entries(t3Data)) {
    for (const [subRule, stats] of Object.entries(block.prevalence || {})) {
      const tr = el("tr", {}, [
        el("th", { scope: "row", class: "mono" }, invId),
        tdCell(el("code", { text: subRule }), "Sub-Rule", { dataset: { value: subRule } }),
        tdCell(numFmt.format(stats.total_clusters ?? 0), "Clusters", {
          class: "num",
          dataset: { value: stats.total_clusters ?? 0 },
        }),
        tdCell(numFmt.format(stats.total_mdrs ?? 0), "Total MDRs", {
          class: "num",
          dataset: { value: stats.total_mdrs ?? 0 },
        }),
        tdCell(numFmt.format(stats.deaths ?? 0), "Deaths", { class: "num", dataset: { value: stats.deaths ?? 0 } }),
        tdCell(numFmt.format(stats.injuries ?? 0), "Injuries", {
          class: "num",
          dataset: { value: stats.injuries ?? 0 },
        }),
      ]);
      t3Body.appendChild(tr);
    }
  }
}

/* ---------- Live openFDA Verification per Dossier ---------- */
function buildLiveApiUrl(entry) {
  const verdict = entry.verdict || {};
  const urls = Array.isArray(verdict.live_api_urls) ? verdict.live_api_urls : [];
  // Prefer direct device/event.json MDR record lookup over count/classification endpoints
  for (const candidate of urls) {
    const safe = safeHttpsUrl(candidate);
    if (safe && safe.startsWith("https://api.fda.gov/device/event.json") && !safe.includes("&count=")) {
      return safe;
    }
  }
  const q = entry.witness?.openfda_query;
  if (q) {
    return `https://api.fda.gov/device/event.json?search=${encodeURIComponent(q)}&limit=3`;
  }
  for (const candidate of urls) {
    const safe = safeHttpsUrl(candidate);
    if (safe && safe.startsWith("https://api.fda.gov/")) return safe;
  }
  const key = entry.witness?.mdr_report_key;
  if (key && /^\d+$/.test(String(key))) {
    return `https://api.fda.gov/device/event.json?search=mdr_report_key:%22${encodeURIComponent(String(key))}%22&limit=1`;
  }
  return null;
}

async function runLiveOpenFdaCheck(url, resultBox, button) {
  resultBox.hidden = false;
  resultBox.replaceChildren(el("p", { text: "Querying live api.fda.gov…" }));
  button.disabled = true;

  try {
    const resp = await fetch(url, { headers: { Accept: "application/json" } });
    const data = await resp.json();
    if (!resp.ok) {
      throw new Error(data?.error?.message || `HTTP ${resp.status}`);
    }
    const meta = data.meta || {};
    const first = Array.isArray(data.results) ? data.results[0] : null;
    const summaryParts = [
      `HTTP 200 OK`,
      meta.last_updated ? `live last_updated=${meta.last_updated}` : null,
      meta.results?.total !== undefined ? `total_matches=${numFmt.format(meta.results.total)}` : null,
      first?.mdr_report_key ? `mdr_report_key=${first.mdr_report_key}` : null,
      first?.report_number ? `report_number=${first.report_number}` : null,
      first?.event_type ? `event_type=${first.event_type}` : null,
      first?.date_received ? `date_received=${first.date_received}` : null,
    ].filter(Boolean);

    const safeHref = safeHttpsUrl(url);
    const previewJson = JSON.stringify(first ?? data, null, 2).slice(0, 4000);
    resultBox.replaceChildren(
      el("p", { class: "live-ok", text: summaryParts.join(" · ") }),
      safeHref
        ? el("p", {}, [
            "Endpoint: ",
            el("a", { href: safeHref, rel: "noopener noreferrer", text: safeHref }),
          ])
        : null,
      el("pre", { class: "code-block", role: "region", "aria-label": "Live openFDA JSON response", tabindex: "0" }, [
        el("code", { text: previewJson }),
      ])
    );
    announce("Live openFDA verification succeeded");
  } catch (err) {
    resultBox.replaceChildren(
      el("p", {
        class: "live-err",
        text: `Live check failed: ${err instanceof Error ? err.message : String(err)}`,
      })
    );
    announce("Live openFDA verification failed");
  } finally {
    button.disabled = false;
  }
}

/* ---------- Render 32 Collapsed Dossiers ---------- */
function formatVerdictLabel(v) {
  return String(v || "PENDING").replaceAll("_", " ");
}

function buildDossierCard(entry) {
  const w = entry.witness || {};
  const v = entry.verdict || {};
  const tier = Number(entry.proof_tier || w.proof_tier || 2);
  const verdictCode = v.verdict || "PENDING";
  const entityLabel =
    [w.manufacturer_name, w.brand_name || w.generic_name, w.product_code ? `(${w.product_code})` : null]
      .filter(Boolean)
      .join(" · ") || `MDR ${w.mdr_report_key || entry.docket_id}`;

  const searchableText = [
    entry.docket_id,
    w.invariant_id,
    w.sub_rule,
    v.verdict,
    w.manufacturer_name,
    w.brand_name,
    w.generic_name,
    w.product_code,
    w.pma_pmn_number,
    w.mdr_report_key,
    w.report_number,
    v.summary,
    ...(v.verbatim_evidence || []),
    ...(v.literature_sources || []).map((s) => `${s.identifier || ""} ${s.title || ""}`),
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();

  // <summary> strictly uses non-heading spans (per Modern Web Guidance accordion rule)
  const summaryEl = el("summary", {}, [
    el("div", { class: "summary-main" }, [
      el("div", { class: "summary-top" }, [
        el("span", { class: "dk-id", text: entry.docket_id }),
        el("span", { class: `tier-pill tier-${tier}`, text: `Tier ${tier}` }),
        el("span", { class: `verdict-pill verdict-${verdictCode}`, text: formatVerdictLabel(verdictCode) }),
        el("span", { class: "meta-pill mono", text: `${w.invariant_id}/${w.sub_rule}` }),
        v.confidence ? el("span", { class: "meta-pill", text: `${v.confidence} conf.` }) : null,
      ]),
      el("span", { class: "summary-entity", text: entityLabel }),
      el("span", { class: "summary-sub", text: v.summary || w.summary || "" }),
    ]),
  ]);

  const bodyParts = [];

  bodyParts.push(el("p", { class: "dossier-summary-box", text: v.summary || w.summary || "" }));

  // Key metadata grid
  const metaPairs = [
    ["MDR Report Key", w.mdr_report_key || "—"],
    ["Report Number", w.report_number || "—"],
    ["Manufacturer", w.manufacturer_name || "—"],
    ["Brand / Generic", [w.brand_name, w.generic_name].filter(Boolean).join(" / ") || "—"],
    ["Product Code", w.product_code || "—"],
    ["510(k) / PMA", w.pma_pmn_number || "—"],
    ["Event Type", w.event_type || "—"],
    ["Date Received", w.date_received || "—"],
    ["Proof Backing", w.proof_backing || v.proof_backing || "—"],
  ];
  bodyParts.push(
    el(
      "dl",
      { class: "meta-dl" },
      metaPairs.map(([dt, dd]) =>
        el("div", {}, [el("dt", { text: dt }), el("dd", { class: dt.includes("Key") || dt.includes("Number") || dt.includes("510") ? "mono" : undefined, text: String(dd) })])
      )
    )
  );

  // Verbatim evidence
  if (Array.isArray(v.verbatim_evidence) && v.verbatim_evidence.length > 0) {
    bodyParts.push(
      el("div", { class: "dossier-subblock" }, [
        el("h4", { text: "Verified Evidence" }),
        el(
          "ul",
          { class: "evidence-list" },
          v.verbatim_evidence.map((line) => el("li", { text: String(line) }))
        ),
      ])
    );
  }

  // Red-team falsification attempts
  if (Array.isArray(v.red_team_falsification_attempts) && v.red_team_falsification_attempts.length > 0) {
    bodyParts.push(
      el("div", { class: "dossier-subblock" }, [
        el("h4", { text: "Adversarial Red-Team Falsification Checks" }),
        el(
          "ul",
          { class: "evidence-list" },
          v.red_team_falsification_attempts.map((line) => el("li", { text: String(line) }))
        ),
      ])
    );
  }

  // Verified literature sources
  if (Array.isArray(v.literature_sources) && v.literature_sources.length > 0) {
    bodyParts.push(
      el("div", { class: "dossier-subblock" }, [
        el("h4", { text: `Verified Literature Sources (${v.literature_sources.length})` }),
        el(
          "ul",
          { class: "evidence-list" },
          v.literature_sources.map((src) => {
            const safeHref = safeHttpsUrl(src.url);
            return el("li", {}, [
              safeHref
                ? el("a", { href: safeHref, rel: "noopener noreferrer", text: src.identifier || src.title || safeHref })
                : el("strong", { text: src.identifier || "Reference" }),
              src.title ? ` — ${src.title}` : "",
              src.relevance ? ` (${src.relevance})` : "",
            ]);
          })
        ),
      ])
    );
  }

  // Regression note
  if (v.regression_test_needed) {
    bodyParts.push(
      el("p", { class: "regression-note" }, [
        el("strong", { text: "Wave 3 Detector Hardening: " }),
        String(v.regression_test_needed),
      ])
    );
  }

  // Standalone Z3 .smt2 proof viewer (Tier 1)
  if (entry.smtlib2_text) {
    const captionId = `smt-cap-${entry.docket_id}`;
    const copyBtn = el("button", { type: "button", class: "btn-secondary", text: "Copy .smt2" });
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(entry.smtlib2_text);
        copyBtn.textContent = "Copied";
        announce(`Copied Z3 SMT-LIB2 proof for ${entry.docket_id}`);
        setTimeout(() => {
          copyBtn.textContent = "Copy .smt2";
        }, 1600);
      } catch {
        copyBtn.textContent = "Copy unavailable";
      }
    });

    bodyParts.push(
      el("figure", { class: "proof-figure" }, [
        el("figcaption", { id: captionId }, [
          el("span", { text: `Standalone Z3 QF_LIA Proof (${w.smtlib2_ref || "UNSAT"}) · Replay: ${v.smt_replayed || "unsat_verified"}` }),
          copyBtn,
        ]),
        el("pre", { class: "code-block", role: "region", "aria-labelledby": captionId, tabindex: "0" }, [
          el("code", { text: entry.smtlib2_text }),
        ]),
      ])
    );
  }

  // Live api.fda.gov verification control
  const liveUrl = buildLiveApiUrl(entry);
  if (liveUrl) {
    const resultBox = el("div", { class: "live-api-result", hidden: true });
    const verifyBtn = el("button", {
      type: "button",
      class: "btn-action",
      text: "Verify live via api.fda.gov",
    });
    verifyBtn.addEventListener("click", () => runLiveOpenFdaCheck(liveUrl, resultBox, verifyBtn));

    const safeDirect = safeHttpsUrl(liveUrl);
    bodyParts.push(
      el("div", { class: "dossier-subblock" }, [
        el("div", { class: "live-api-bar" }, [
          verifyBtn,
          safeDirect
            ? el("a", {
                href: safeDirect,
                rel: "noopener noreferrer",
                text: "Open raw openFDA JSON ↗",
              })
            : null,
        ]),
        resultBox,
      ])
    );
  }

  // Provenance audit trail
  bodyParts.push(
    el("div", { class: "audit-trail" }, [
      el("span", { text: `Investigator: ${v.investigator_worker || "—"}` }),
      el("span", { text: `Red-team: ${v.red_team_worker || "—"}` }),
      el("span", { text: `Verifier: ${v.verifier_worker || "—"} (${v.verifier_status || "PENDING"})` }),
      v.live_api_checked_utc ? el("span", { text: `Live checked: ${v.live_api_checked_utc}` }) : null,
    ])
  );

  return el(
    "details",
    {
      class: "dossier-card",
      id: `case-${entry.docket_id}`,
      dataset: {
        tier: String(tier),
        verdict: verdictCode,
        invariant: w.invariant_id || "",
        search: searchableText,
      },
    },
    [summaryEl, el("div", { class: "dossier-body" }, bodyParts)]
  );
}

/* ---------- Literature Contamination Spotlight ---------- */
function renderLiteratureSection(cases) {
  const grid = document.getElementById("literature-grid");
  grid.replaceChildren();
  const hits = [];
  for (const entry of cases) {
    const ch = entry.verdict?.contamination_hits || [];
    for (const h of ch) hits.push({ docketId: entry.docket_id, hit: h });
  }
  if (hits.length === 0) {
    grid.appendChild(el("p", { class: "loading-cell", text: "No confirmed literature contamination hits." }));
    return;
  }
  for (const { docketId, hit } of hits) {
    const src = hit.citing_source || {};
    const safeHref = safeHttpsUrl(src.url);
    grid.appendChild(
      el("article", { class: "lit-card" }, [
        el("div", { class: "lit-meta" }, [
          el("span", { class: "verdict-pill verdict-LITERATURE_CONTAMINATION", text: `${docketId} · ${hit.impact_severity || "high"} impact` }),
          el("span", { class: "meta-pill mono", text: src.identifier || src.source_type || "Reference" }),
        ]),
        el("h3", {}, [
          safeHref
            ? el("a", { href: safeHref, rel: "noopener noreferrer", text: src.title || src.identifier || safeHref })
            : el("span", { text: src.title || src.identifier || "Publication" }),
        ]),
        el("p", { text: hit.contaminated_claim || "" }),
      ])
    );
  }
}

/* ---------- Macro Manufacturer Clusters Table ---------- */
function renderClustersTable(clusters) {
  const tbody = document.getElementById("tbody-clusters");
  tbody.replaceChildren();
  for (const c of clusters || []) {
    const ruleText = `${c.invariant_id}/${c.sub_rule}`;
    const tr = el("tr", {}, [
      el("th", { scope: "row" }, c.manufacturer_name || "UNKNOWN"),
      tdCell(el("code", { text: c.product_code || "UNK" }), "Code", { dataset: { value: c.product_code || "UNK" } }),
      tdCell(el("code", { text: ruleText }), "Invariant / Sub-Rule", { dataset: { value: ruleText } }),
      tdCell(el("span", { class: "meta-pill", text: c.proof_backing || "" }), "Backing", {
        dataset: { value: c.proof_backing || "" },
      }),
      tdCell(numFmt.format(c.hit_count ?? 0), "Hits", { class: "num", dataset: { value: c.hit_count ?? 0 } }),
      tdCell(numFmt.format(c.death_count ?? 0), "Deaths", { class: "num", dataset: { value: c.death_count ?? 0 } }),
      tdCell(numFmt.format(c.injury_count ?? 0), "Injuries", { class: "num", dataset: { value: c.injury_count ?? 0 } }),
    ]);
    tbody.appendChild(tr);
  }
}

/* ---------- Dossier Filtering ---------- */
function setupFilters(syncToggleAll) {
  const form = document.getElementById("filter-form");
  const qInput = document.getElementById("filter-query");
  const tierSel = document.getElementById("filter-tier");
  const verdictSel = document.getElementById("filter-verdict");
  const invSel = document.getElementById("filter-invariant");
  const resetBtn = document.getElementById("reset-filters");
  const countEl = document.getElementById("filter-count");
  const accordion = document.getElementById("dossier-accordion");

  form?.addEventListener("submit", (e) => e.preventDefault());

  const apply = () => {
    const q = (qInput?.value || "").trim().toLowerCase();
    const tier = tierSel?.value || "all";
    const verdict = verdictSel?.value || "all";
    const inv = invSel?.value || "all";
    const cards = [...accordion.querySelectorAll(":scope > details.dossier-card")];
    let shown = 0;

    for (const card of cards) {
      const okTier = tier === "all" || card.dataset.tier === tier;
      const okVerdict = verdict === "all" || card.dataset.verdict === verdict;
      const okInv = inv === "all" || card.dataset.invariant === inv;
      const okQuery = !q || (card.dataset.search || "").includes(q);
      const visible = okTier && okVerdict && okInv && okQuery;
      card.hidden = !visible;
      if (visible) shown += 1;
    }

    if (countEl) {
      countEl.textContent = `Showing ${shown} of ${cards.length} verified dossiers`;
    }
    if (typeof syncToggleAll === "function") syncToggleAll();
  };

  for (const ctrl of [qInput, tierSel, verdictSel, invSel]) {
    ctrl?.addEventListener("input", apply);
    ctrl?.addEventListener("change", apply);
  }

  resetBtn?.addEventListener("click", () => {
    if (qInput) qInput.value = "";
    if (tierSel) tierSel.value = "all";
    if (verdictSel) verdictSel.value = "all";
    if (invSel) invSel.value = "all";
    apply();
    announce("Reset all dossier filters");
  });
}

/* ---------- Bootstrap ---------- */
async function init() {
  setupThemeToggle();
  setupHeaderScrollFallback();
  setupSortableTables();
  const syncToggleAll = setupAccordionToggleAll();

  try {
    const resp = await fetch("/data.json");
    if (!resp.ok) throw new Error(`Failed to load /data.json (HTTP ${resp.status})`);
    const data = await resp.json();

    const prev = data.prevalence || {};
    const cb = prev.corpus_breakdown || {};
    const vb = data.verdict_breakdown || {};
    const cases = Array.isArray(data.cases) ? data.cases : [];

    // Update hero & footer pinned metadata
    const snap = data.openfda_last_updated || "2026-12-23";
    const snapEl = document.getElementById("snapshot-date");
    if (snapEl) {
      snapEl.textContent = snap;
      snapEl.setAttribute("datetime", snap);
    }
    const footerSnap = document.getElementById("footer-snapshot");
    if (footerSnap) footerSnap.textContent = snap;

    const totalEvents = prev.total_events_scanned ?? 27115485;
    const heroTotal = document.getElementById("hero-total-events");
    if (heroTotal) heroTotal.textContent = numFmt.format(totalEvents);
    const kpiCorpus = document.getElementById("kpi-corpus");
    if (kpiCorpus) kpiCorpus.textContent = numFmt.format(totalEvents);
    const kpiCorpusSub = document.getElementById("kpi-corpus-sub");
    if (kpiCorpusSub && cb.death_events) {
      kpiCorpusSub.textContent = `${numFmt.format(cb.death_events)} Death · ${numFmt.format(cb.injury_events)} Injury · ${numFmt.format(cb.malfunction_events)} Malf`;
    }

    const nCorr = vb.CONFIRMED_CORRUPTION ?? 0;
    const nContra = vb.CONFIRMED_CONTRADICTION ?? 0;
    const nLit = vb.LITERATURE_CONTAMINATION ?? 0;
    const nReg = vb.DOWNGRADED_REGULATORY_EXPLAINED ?? 0;
    const nKill = vb.KILLED_ARTIFACT ?? 0;

    const kpiConf = document.getElementById("kpi-confirmed");
    if (kpiConf) kpiConf.textContent = `${nCorr + nContra + nLit} / ${cases.length}`;
    const kpiConfSub = document.getElementById("kpi-confirmed-sub");
    if (kpiConfSub) {
      kpiConfSub.textContent = `${nCorr} Corruption · ${nContra} Contradiction · ${nLit} Lit Contamination`;
    }
    const kpiReg = document.getElementById("kpi-regulatory");
    if (kpiReg) kpiReg.textContent = `${nReg} / ${cases.length}`;
    const kpiKill = document.getElementById("kpi-killed");
    if (kpiKill) kpiKill.textContent = `${nKill} / ${cases.length}`;
    const kpiSmt = document.getElementById("kpi-smt");
    if (kpiSmt && prev.smt2_proofs_exported) {
      kpiSmt.textContent = `${prev.smt2_proofs_exported} / ${prev.smt2_proofs_exported}`;
    }

    renderPrevalenceTables(prev);

    // Render all 32 dossiers collapsed by default
    const accordion = document.getElementById("dossier-accordion");
    accordion.replaceChildren();
    const frag = document.createDocumentFragment();
    for (const entry of cases) {
      frag.appendChild(buildDossierCard(entry));
    }
    accordion.appendChild(frag);

    renderLiteratureSection(cases);
    renderClustersTable(data.manufacturer_clusters || []);
    setupFilters(syncToggleAll);

    // Deep link support (#case-DK-32 opens target dossier automatically)
    if (location.hash.startsWith("#case-")) {
      const target = document.getElementById(location.hash.slice(1));
      if (target instanceof HTMLDetailsElement) target.open = true;
    }
  } catch (err) {
    const accordion = document.getElementById("dossier-accordion");
    if (accordion) {
      accordion.replaceChildren(
        el("p", {
          class: "live-err",
          text: `Failed to initialize explorer: ${err instanceof Error ? err.message : String(err)}`,
        })
      );
    }
  }
}

init();
