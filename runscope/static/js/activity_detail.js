import {
  paceFromMps,
  makeLineChart,
  makeElevationHrChart,
  makeCumulativeGainChart,
} from "./charts.js";

function fmtDist(m) {
  const mi = m / 1609.344;
  return `${mi.toFixed(2)} mi`;
}

function fmtTime(sec) {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function splitLabel(s) {
  if (s.split_unit === "segment") return "Full run";
  if (s.split_unit === "km") return `Km ${s.split_number}`;
  return `Mi ${s.split_number}`;
}

export async function renderActivityDetail(root, id) {
  const a = await fetch(`/api/activities/${id}`).then((r) => {
    if (!r.ok) throw new Error("Activity not found");
    return r.json();
  });
  const streams = await fetch(`/api/activities/${id}/streams`).then((r) => r.json());

  const splitRows = a.splits
    .map(
      (s) => `
    <tr>
      <td>${escapeHtml(splitLabel(s))}</td>
      <td>${fmtTime(s.moving_time_sec)}</td>
      <td>${s.avg_heartrate != null ? s.avg_heartrate.toFixed(0) : "—"}</td>
      <td>${s.avg_cadence != null ? s.avg_cadence.toFixed(0) : "—"}</td>
      <td>${s.elevation_gain_m != null ? s.elevation_gain_m.toFixed(0) : "—"}</td>
    </tr>`
    )
    .join("");

  const zoneRows = a.zones
    .map(
      (z) => `
    <tr>
      <td>Z${z.zone_number} ${escapeHtml(z.zone_name)}</td>
      <td>${z.zone_min_bpm}–${z.zone_max_bpm}</td>
      <td>${z.time_in_zone_sec}s</td>
      <td>${(z.pct_of_total * 100).toFixed(1)}%</td>
    </tr>`
    )
    .join("");

  const elevGain =
    a.total_elevation_m != null && a.total_elevation_m > 0
      ? `${a.total_elevation_m.toFixed(0)} m`
      : "—";

  const dqClass =
    a.data_quality === "limited" ? "limited" : a.data_quality === "minimal" ? "minimal" : "";
  const importHint = a.import_source
    ? `<p class="muted small">Source: <code>${escapeHtml(a.import_source)}</code>${a.device_source ? ` · device: ${escapeHtml(a.device_source)}` : ""}</p>`
    : "";

  root.innerHTML = `
    <p><a href="#/dashboard">← Back</a></p>
    <section class="card">
      <h2 style="margin-top:0">${escapeHtml(a.name)}</h2>
      <p class="muted">${a.start_date_local?.replace("T", " ").slice(0, 16) || ""} · ${escapeHtml(a.activity_type)}
        <span class="badge ${dqClass}">${a.data_quality}</span>
      </p>
      ${importHint}
      <div class="metrics">
        <div class="metric"><div class="label">Distance</div><div class="value">${fmtDist(a.distance_m)}</div></div>
        <div class="metric"><div class="label">Moving</div><div class="value">${fmtTime(a.moving_time_sec)}</div></div>
        <div class="metric"><div class="label">Elapsed</div><div class="value">${fmtTime(a.elapsed_time_sec)}</div></div>
        <div class="metric"><div class="label">Elev gain (Strava)</div><div class="value">${elevGain}</div></div>
        <div class="metric"><div class="label">Avg HR</div><div class="value">${a.avg_heartrate != null ? a.avg_heartrate.toFixed(0) : "—"}</div></div>
        <div class="metric"><div class="label">TSS</div><div class="value">${a.tss != null ? a.tss.toFixed(0) : "—"}</div></div>
      </div>
    </section>
    ${a.has_streams ? `<section class="card"><h3 style="margin-top:0">Route</h3><div id="map"></div></section>` : ""}
    ${a.has_streams ? `<section class="card"><h3 style="margin-top:0">Pace</h3><div class="chart-wrap"><canvas id="paceChart"></canvas></div></section>` : ""}
    ${a.has_streams ? `<section class="card"><h3 style="margin-top:0">Cadence</h3>
      <p class="muted small">Steps per minute (when present in streams).</p>
      <div class="chart-wrap"><canvas id="cadenceChart"></canvas></div>
    </section>` : ""}
    ${a.has_streams ? `<section class="card"><h3 style="margin-top:0">Elevation & heart rate</h3>
      <p class="muted small" id="hrNoteEl"></p>
      <div class="chart-wrap tall"><canvas id="elevHrChart"></canvas></div>
    </section>` : ""}
    ${a.has_streams ? `<section class="card"><h3 style="margin-top:0">Cumulative climb (from GPS)</h3>
      <div class="chart-wrap"><canvas id="cumGainChart"></canvas></div>
    </section>` : ""}
    <section class="card">
      <h3 style="margin-top:0">Splits</h3>
      <table>
        <thead><tr><th>Split</th><th>Time</th><th>Avg HR</th><th>Cadence</th><th>Elev +</th></tr></thead>
        <tbody>${splitRows || `<tr><td colspan="5" class="muted">No splits</td></tr>`}</tbody>
      </table>
    </section>
    <section class="card">
      <h3 style="margin-top:0">HR zones</h3>
      <table>
        <thead><tr><th>Zone</th><th>Range</th><th>Time</th><th>%</th></tr></thead>
        <tbody>${zoneRows || `<tr><td colspan="4" class="muted">No per-second HR in GPX — zones need a watch/FIT or API sync.</td></tr>`}</tbody>
      </table>
    </section>
  `;

  if (!a.has_streams || !streams.points?.length) return;

  const noteEl = document.getElementById("hrNoteEl");
  if (noteEl && streams.hr_note) {
    noteEl.textContent = streams.hr_note;
  }

  const pts = streams.points.filter((p) => p.lat != null && p.lon != null);
  if (pts.length && window.L) {
    const map = L.map("map");
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap",
    }).addTo(map);
    const latlngs = pts.map((p) => [p.lat, p.lon]);
    const poly = L.polyline(latlngs, { color: "#3d9cf5", weight: 4, opacity: 0.9 }).addTo(map);
    map.fitBounds(poly.getBounds(), { padding: [24, 24] });
  }

  const labels = streams.points.map((p) => p.t);
  const paceMinMi = streams.points.map((p) => paceFromMps(p.spd));
  makeLineChart(document.getElementById("paceChart"), labels, paceMinMi, "Pace (min/mi)", "#3d9cf5", true);

  const cadSpm = streams.points.map((p) => (p.cad != null && p.cad > 0 ? p.cad : null));
  const cadCanvas = document.getElementById("cadenceChart");
  if (cadCanvas && cadSpm.some((x) => x != null)) {
    makeLineChart(cadCanvas, labels, cadSpm, "Cadence (spm)", "#3ecf8e", false);
  } else if (cadCanvas?.parentElement) {
    cadCanvas.parentElement.innerHTML =
      '<p class="muted small">No cadence samples in this stream (common for phone-only GPX).</p>';
  }

  const elevs = streams.points.map((p) => p.alt);
  const hrs = streams.points.map((p) => p.hr);
  makeElevationHrChart(
    document.getElementById("elevHrChart"),
    labels,
    elevs,
    hrs,
    streams.avg_hr_summary,
    streams.has_stream_hr
  );

  const cum = streams.points.map((p) => p.cum_gain_m ?? null);
  makeCumulativeGainChart(document.getElementById("cumGainChart"), labels, cum);
}

function escapeHtml(s) {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
}
