import {
  makeRollingMileageHistogram,
  makeZoneDistributionChart,
  makeTrainingLoadChart,
} from "./charts.js";

const DEFAULT_CHART_RANGE = "ytd";

function dashboardChartUrls(chartRange) {
  const r = encodeURIComponent(chartRange || DEFAULT_CHART_RANGE);
  return [
    `/api/dashboard/rolling-mileage-buckets?range=${r}`,
    `/api/dashboard/zone-totals?range=${r}`,
    `/api/dashboard/training-load-curve?range=${r}`,
  ];
}

let chartRefs = { roll: null, tl: null, zone: null };

function destroyDashboardCharts() {
  chartRefs.roll?.destroy();
  chartRefs.tl?.destroy();
  chartRefs.zone?.destroy();
  chartRefs = { roll: null, tl: null, zone: null };
}

function fmtDist(m) {
  if (!m && m !== 0) return "—";
  const mi = m / 1609.344;
  return `${mi.toFixed(2)} mi`;
}

function fmtTime(sec) {
  if (!sec && sec !== 0) return "—";
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function qualityClass(q) {
  if (q === "limited") return "limited";
  if (q === "minimal") return "minimal";
  return "";
}

function activitiesQuery(opts) {
  const limit = opts.activitiesOnly ? 100 : 25;
  const sort = opts.sort || "date_desc";
  const q = new URLSearchParams({ limit: String(limit), sort });
  if (opts.quality) q.set("quality", opts.quality);
  return `/api/activities?${q}`;
}

async function fetchJsonOk(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  return r.json();
}

export async function renderDashboard(root, opts) {
  destroyDashboardCharts();

  const chartRange = opts.chartRange || DEFAULT_CHART_RANGE;
  const actUrl = activitiesQuery(opts);
  const [sumRes, actRes] = await Promise.all([
    fetch("/api/dashboard/summary"),
    fetch(actUrl),
  ]);
  const sum = await sumRes.json();
  const activities = await actRes.json();

  let rolling = { bars: [], window_stats: null };
  let zones = { zones: [] };
  let tl = { points: [] };
  let predictions = {
    predictions: [],
    reference: null,
    note: "",
    matched_efforts: [],
  };

  if (!opts.activitiesOnly) {
    const [rollUrl, zoneUrl, tlUrl] = dashboardChartUrls(chartRange);
    const settled = await Promise.allSettled([
      fetchJsonOk(rollUrl),
      fetchJsonOk(zoneUrl),
      fetchJsonOk(tlUrl),
      fetchJsonOk("/api/predictions/race-times"),
    ]);
    if (settled[0].status === "fulfilled") rolling = settled[0].value;
    if (settled[1].status === "fulfilled") zones = settled[1].value;
    if (settled[2].status === "fulfilled") tl = settled[2].value;
    if (settled[3].status === "fulfilled") predictions = settled[3].value;
  }

  const tableRows = activities
    .map(
      (a) => `
    <tr data-id="${a.id}" style="cursor:pointer">
      <td>${a.start_date_local?.replace("T", " ").slice(0, 16) || "—"}</td>
      <td>${escapeHtml(a.name)}</td>
      <td>${fmtDist(a.distance_m)}</td>
      <td>${fmtTime(a.moving_time_sec)}</td>
      <td>${a.avg_heartrate != null ? Math.round(a.avg_heartrate) : "—"}</td>
      <td>${a.tss != null ? a.tss.toFixed(0) : "—"}</td>
      <td><span class="badge ${qualityClass(a.data_quality)}">${a.data_quality}</span></td>
    </tr>`
    )
    .join("");

  const dModel = sum.latest_ctl_date || "—";

  const rangeSelectOptions = [
    ["7d", "Last 7 days"],
    ["4w", "Last 4 weeks"],
    ["30d", "Last 30 days"],
    ["this_month", "This month (UTC)"],
    ["last_month", "Last month (UTC)"],
    ["ytd", "Year to date (UTC)"],
    ["all", "All time"],
  ]
    .map(
      ([val, lab]) =>
        `<option value="${val}" ${chartRange === val ? "selected" : ""}>${lab}</option>`
    )
    .join("");

  let chartsBlock = "";
  if (!opts.activitiesOnly) {
    const winLabel = rolling.range_label ? escapeHtml(rolling.range_label) : "";
    const wst = rolling.window_stats || {};
    const wstMi =
      wst.distance_miles != null && !Number.isNaN(Number(wst.distance_miles))
        ? Number(wst.distance_miles).toFixed(2)
        : "0.00";
    const windowStatsBlock = `<div class="chart-window-stats-wrap">
      <p class="muted small" style="margin:0 0 0.5rem">Run totals for <strong>${winLabel || "this range"}</strong> (UTC).</p>
      <div class="metrics chart-window-stats">
        <div class="metric"><div class="label">Moving time</div><div class="value">${fmtTime(wst.moving_time_sec)}</div></div>
        <div class="metric"><div class="label">Activities</div><div class="value">${wst.activity_count ?? 0}</div></div>
        <div class="metric"><div class="label">Mileage</div><div class="value">${wstMi} mi</div></div>
      </div>
    </div>`;

    const rollLabel = winLabel;
    const roll = rolling.bars?.length
      ? `<div class="chart-block">
        <h3 style="margin:0 0 0.35rem">Mileage by bucket</h3>
        <p class="muted small"><strong>${rollLabel}</strong> — UTC day boundaries; rolling presets are right-aligned (newest on the right).</p>
        <div class="chart-wrap" style="height:260px"><canvas id="rollingMileageChart"></canvas></div>
      </div>`
      : "";

    const tlLabel = tl.range_label ? escapeHtml(tl.range_label) : "";
    const tlBlock = tl.points?.length
      ? `<div class="chart-block">
        <h3 style="margin:0 0 0.35rem">CTL / ATL / TSB</h3>
        <p class="muted small"><strong>${tlLabel}</strong> — wheel or pinch to zoom on the X axis; drag to pan.</p>
        <div class="chart-wrap tall"><canvas id="trainingLoadChart"></canvas></div>
        <button type="button" class="btn btn-secondary" id="btn-reset-tl-zoom">Reset zoom</button>
      </div>`
      : `<div class="chart-block"><p class="muted small">No training-load curve for this range.</p></div>`;

    const zWin =
      zones.window_start_utc && zones.window_end_utc
        ? `${escapeHtml(zones.window_start_utc)} → ${escapeHtml(zones.window_end_utc)} UTC`
        : "";
    const zRange = zones.range_label ? escapeHtml(zones.range_label) : "";
    const zSub =
      zones.zones?.length > 0
        ? `<strong>${zRange}</strong> — time in HR zones (${zWin}). ${zones.activities_with_zones ?? 0} of ${zones.activities_in_window ?? 0} runs in window have zone data.`
        : "";

    const doughnut =
      zones.zones?.length > 0
        ? `<section class="card">
        <h2 style="margin-top:0">HR zones</h2>
        <p class="muted small">${zSub}</p>
        <div class="chart-wrap doughnut-wrap"><canvas id="zoneDistChart"></canvas></div>
      </section>`
        : "";

    const predRows = (predictions.predictions || [])
      .map((p) => {
        const actual = p.actual_best_time_display
          ? escapeHtml(p.actual_best_time_display)
          : "—";
        return `
      <tr>
        <td>${escapeHtml(p.event)}</td>
        <td><strong>${escapeHtml(p.time_display)}</strong></td>
        <td>${actual}</td>
      </tr>`;
      })
      .join("");

    const ref = predictions.reference;
    const refRecent =
      ref && ref.distance_m > 0 && predictions.reference_from_recent_window === false
        ? `<p class="muted small" style="margin:0 0 0.5rem">Reference is from outside the recent window (no qualifying run in the last ${predictions.recent_fitness_days ?? "—"} days).</p>`
        : "";
    const refLine =
      ref && ref.distance_m > 0
        ? `${refRecent}<p class="muted small" style="margin:0 0 0.75rem">Reference run (current-fitness anchor): <strong>${escapeHtml(ref.name || "Run")}</strong> — ${fmtDist(ref.distance_m)}, ${fmtTime(ref.moving_time_sec)} moving.</p>`
        : `<p class="muted small" style="margin:0 0 0.75rem">Add runs with distance and moving time to see estimates.</p>`;

    const predSection =
      predictions.predictions?.length > 0
        ? `<section class="card">
        <h2 style="margin-top:0">Race time estimates (current fitness)</h2>
        <p class="muted small" style="margin:0 0 0.5rem">${escapeHtml(predictions.note || "")}</p>
        ${refLine}
        <table class="predictions-table">
          <thead><tr><th>Event</th><th>Estimate (Riegel)</th><th>Actual best</th></tr></thead>
          <tbody>${predRows}</tbody>
        </table>
      </section>`
        : "";

    if (roll || tlBlock) {
      chartsBlock = `<section class="card chart-stack-card">
      <div class="chart-stack-head">
        <h2 style="margin:0">Training volume &amp; fitness model</h2>
        <div class="chart-stack-toolbar">
          <span class="muted small chart-stack-asof">As of ${escapeHtml(dModel)}</span>
          <label class="muted small" style="display:flex;align-items:center;gap:0.35rem;margin:0">
            <span>Range</span>
            <select id="chart-range-preset" class="filter-select chart-range-select">${rangeSelectOptions}</select>
          </label>
        </div>
      </div>
      ${windowStatsBlock}
      ${roll}
      ${tlBlock}
    </section>${doughnut}${predSection}`;
    } else if (doughnut) {
      chartsBlock = `${doughnut}${predSection}`;
    } else if (predSection) {
      chartsBlock = predSection;
    }
  }

  const filterBar = opts.activitiesOnly
    ? `<div class="filter-bar card">
        <label class="muted">Sort</label>
        <select id="act-sort" class="filter-select">
          <option value="date_desc" ${opts.sort === "date_desc" ? "selected" : ""}>Newest first</option>
          <option value="date_asc" ${opts.sort === "date_asc" ? "selected" : ""}>Oldest first</option>
          <option value="distance_desc" ${opts.sort === "distance_desc" ? "selected" : ""}>Distance ↓</option>
          <option value="distance_asc" ${opts.sort === "distance_asc" ? "selected" : ""}>Distance ↑</option>
          <option value="tss_desc" ${opts.sort === "tss_desc" ? "selected" : ""}>TSS ↓</option>
          <option value="tss_asc" ${opts.sort === "tss_asc" ? "selected" : ""}>TSS ↑</option>
        </select>
        <label class="muted">Quality</label>
        <select id="act-quality" class="filter-select">
          <option value="" ${!opts.quality ? "selected" : ""}>All</option>
          <option value="full" ${opts.quality === "full" ? "selected" : ""}>full</option>
          <option value="limited" ${opts.quality === "limited" ? "selected" : ""}>limited</option>
          <option value="minimal" ${opts.quality === "minimal" ? "selected" : ""}>minimal</option>
        </select>
      </div>`
    : "";

  const dataNote = opts.activitiesOnly
    ? ""
    : `<p class="muted small data-note">
        <strong>Data sources:</strong> Strava bulk export (CSV + GPX) for history;
        <strong>strava_api</strong> sync/backfill for per-second streams (HR, cadence, GPS);
        optional Garmin <code>.fit</code> from export for device-native detail.
      </p>`;

  root.innerHTML = `
    ${opts.activitiesOnly ? "" : `
    <section class="card metrics">
      <div class="metric"><div class="label">Activities (all time)</div><div class="value">${sum.activity_count}</div></div>
      <div class="metric"><div class="label">CTL</div><div class="value">${sum.latest_ctl != null ? sum.latest_ctl.toFixed(1) : "—"}</div></div>
      <div class="metric"><div class="label">ATL</div><div class="value">${sum.latest_atl != null ? sum.latest_atl.toFixed(1) : "—"}</div></div>
      <div class="metric"><div class="label">TSB</div><div class="value">${sum.latest_tsb != null ? sum.latest_tsb.toFixed(1) : "—"}</div></div>
    </section>`}
    ${dataNote}
    ${chartsBlock}
    ${filterBar}
    <section class="card">
      <div class="card-head">
        <h2 style="margin:0">${opts.activitiesOnly ? "All activities" : "Recent activities"}</h2>
        ${
          opts.activitiesOnly
            ? ""
            : '<div class="sync-bar"><button type="button" class="btn" id="btn-sync-strava">Sync from Strava</button><span id="sync-strava-status" class="muted"></span></div>'
        }
      </div>
      <table>
        <thead><tr><th>Date</th><th>Name</th><th>Distance</th><th>Moving</th><th>Avg HR</th><th>TSS</th><th>Quality</th></tr></thead>
        <tbody>${tableRows || `<tr><td colspan="7" class="muted">No activities yet. Import a Strava export or use Sync from Strava.</td></tr>`}</tbody>
      </table>
    </section>
  `;

  if (!opts.activitiesOnly) {
    const rCanvas = document.getElementById("rollingMileageChart");
    if (rCanvas && rolling.bars?.length) {
      chartRefs.roll = makeRollingMileageHistogram(rCanvas, rolling.bars);
    }
    const tCanvas = document.getElementById("trainingLoadChart");
    if (tCanvas && tl.points?.length) {
      chartRefs.tl = makeTrainingLoadChart(tCanvas, tl.points);
    }
    const zCanvas = document.getElementById("zoneDistChart");
    if (zCanvas && zones.zones?.length) {
      chartRefs.zone = makeZoneDistributionChart(zCanvas, zones.zones);
    }
    document.getElementById("btn-reset-tl-zoom")?.addEventListener("click", () => {
      chartRefs.tl?.resetZoom?.();
    });
    const rangeEl = root.querySelector("#chart-range-preset");
    rangeEl?.addEventListener("change", () => {
      renderDashboard(root, { ...opts, chartRange: rangeEl.value || DEFAULT_CHART_RANGE });
    });
  }

  root.querySelectorAll("tbody tr[data-id]").forEach((row) => {
    row.addEventListener("click", () => {
      const id = row.getAttribute("data-id");
      window.location.hash = `#/activity/${id}`;
    });
  });

  if (opts.activitiesOnly) {
    const sortEl = root.querySelector("#act-sort");
    const qualEl = root.querySelector("#act-quality");
    const onFilter = () => {
      renderDashboard(root, {
        ...opts,
        sort: sortEl?.value || "date_desc",
        quality: qualEl?.value || "",
      });
    };
    sortEl?.addEventListener("change", onFilter);
    qualEl?.addEventListener("change", onFilter);
  }

  const syncBtn = root.querySelector("#btn-sync-strava");
  const syncStatus = root.querySelector("#sync-strava-status");
  if (syncBtn && syncStatus && !opts.activitiesOnly) {
    syncBtn.addEventListener("click", async () => {
      syncBtn.disabled = true;
      syncStatus.textContent = "Syncing…";
      try {
        const r = await fetch("/api/sync/strava", { method: "POST" });
        const body = await r.json().catch(() => ({}));
        if (!r.ok) {
          const msg = typeof body.detail === "string" ? body.detail : r.statusText;
          throw new Error(msg || "Sync failed");
        }
        const parts = [
          `Imported ${body.imported}`,
          `already had ${body.skipped_existing}`,
          `failed ${body.failed}`,
        ];
        syncStatus.textContent = parts.join(" · ");
        await renderDashboard(root, { ...opts, chartRange: opts.chartRange || DEFAULT_CHART_RANGE });
      } catch (e) {
        syncStatus.textContent = e instanceof Error ? e.message : String(e);
      } finally {
        syncBtn.disabled = false;
      }
    });
  }
}

function escapeHtml(s) {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
}
