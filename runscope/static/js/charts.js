/** Chart.js helpers — Section 8.2 */

const MILE_M = 1609.344;

export function paceFromMps(spd) {
  if (spd == null || spd <= 0.2) return null;
  const secPerMi = MILE_M / spd;
  return secPerMi / 60;
}

export function makeLineChart(canvas, labels, data, label, color, invertY) {
  if (!canvas || typeof Chart === "undefined") return null;
  return new Chart(canvas, {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label,
          data,
          borderColor: color,
          backgroundColor: `${color}33`,
          borderWidth: 1.5,
          pointRadius: 0,
          tension: 0.2,
          spanGaps: true,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { display: true, ticks: { maxTicksLimit: 8 } },
        y: {
          reverse: invertY,
          ticks: { maxTicksLimit: 6 },
        },
      },
      plugins: { legend: { display: false } },
    },
  });
}

/**
 * Elevation (left) + heart rate (right). Phone GPX often lacks per-point HR;
 * then we draw a dashed line at Strava summary average when provided.
 */
export function makeElevationHrChart(canvas, labels, elevs, hrs, avgHrSummary, hasStreamHr) {
  if (!canvas || typeof Chart === "undefined") return null;
  const showHrAxis = hasStreamHr || (avgHrSummary != null && !Number.isNaN(avgHrSummary));
  const datasets = [
    {
      label: "Elevation (m)",
      data: elevs,
      borderColor: "#a67c52",
      backgroundColor: "rgba(166,124,82,0.15)",
      fill: true,
      borderWidth: 1.5,
      pointRadius: 0,
      tension: 0.25,
      spanGaps: true,
      yAxisID: "y",
    },
  ];
  if (hasStreamHr) {
    datasets.push({
      label: "Heart rate (bpm)",
      data: hrs,
      borderColor: "#e74c3c",
      borderWidth: 1.5,
      pointRadius: 0,
      tension: 0.2,
      spanGaps: true,
      yAxisID: "y1",
    });
  } else if (avgHrSummary != null) {
    datasets.push({
      label: `Avg HR (activity summary)`,
      data: labels.map(() => avgHrSummary),
      borderColor: "rgba(231,76,60,0.45)",
      borderDash: [5, 5],
      borderWidth: 2,
      pointRadius: 0,
      yAxisID: "y1",
    });
  }

  return new Chart(canvas, {
    type: "line",
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { display: true, ticks: { maxTicksLimit: 10 } },
        y: {
          position: "left",
          title: { display: true, text: "Elevation (m)" },
          ticks: { maxTicksLimit: 6 },
        },
        y1: {
          display: showHrAxis,
          position: "right",
          grid: { drawOnChartArea: false },
          title: { display: true, text: "Heart rate (bpm)" },
          ticks: { maxTicksLimit: 6 },
        },
      },
      plugins: {
        legend: { display: true, position: "bottom", labels: { boxWidth: 12, font: { size: 11 } } },
      },
    },
  });
}

/** Cumulative elevation gain along the run (from stream). */
export function makeCumulativeGainChart(canvas, labels, cumGains) {
  if (!canvas || typeof Chart === "undefined") return null;
  return new Chart(canvas, {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "Cumulative climb (m)",
          data: cumGains,
          borderColor: "#6b9e78",
          backgroundColor: "rgba(107,158,120,0.12)",
          fill: true,
          borderWidth: 1.5,
          pointRadius: 0,
          tension: 0.2,
          spanGaps: true,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { display: true, ticks: { maxTicksLimit: 8 } },
        y: { title: { display: true, text: "m climbed" }, ticks: { maxTicksLimit: 6 } },
      },
      plugins: { legend: { display: false } },
    },
  });
}

const ZONE_COLORS = ["#5dade2", "#2ecc71", "#f4d03f", "#e67e22", "#e74c3c"];

/** Rolling N-day buckets (right = most recent); `bars[].label` may use \\n for two lines. */
export function makeRollingMileageHistogram(canvas, bars) {
  if (!canvas || typeof Chart === "undefined" || !bars?.length) return null;
  const labels = bars.map((b) => {
    const lines = String(b.label || "")
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);
    return lines.length <= 1 ? (lines[0] || "") : lines;
  });
  return new Chart(canvas, {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Miles",
          data: bars.map((b) => b.total_miles),
          backgroundColor: "rgba(61, 156, 245, 0.55)",
          borderColor: "#3d9cf5",
          borderWidth: 1,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: {
          ticks: {
            maxRotation: 45,
            minRotation: 0,
            autoSkip: false,
            font: { size: 10 },
          },
        },
        y: { beginAtZero: true, title: { display: true, text: "Miles" } },
      },
      plugins: { legend: { display: false } },
    },
  });
}

/** Weekly running volume (miles per ISO week). */
export function makeWeeklyMileageChart(canvas, bars) {
  if (!canvas || typeof Chart === "undefined" || !bars?.length) return null;
  return new Chart(canvas, {
    type: "bar",
    data: {
      labels: bars.map((b) => b.label),
      datasets: [
        {
          label: "Miles",
          data: bars.map((b) => b.distance_miles),
          backgroundColor: "rgba(61, 156, 245, 0.55)",
          borderColor: "#3d9cf5",
          borderWidth: 1,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { ticks: { maxRotation: 45, minRotation: 0, autoSkip: true, maxTicksLimit: 14 } },
        y: { beginAtZero: true, title: { display: true, text: "Miles" } },
      },
      plugins: { legend: { display: false } },
    },
  });
}

/**
 * Stacked miles by HR zone per rolling bucket (right = most recent).
 * Zone miles = activity distance × (time in zone / sum zone times).
 */
export function makeRollingZoneStackChart(canvas, bars) {
  if (!canvas || typeof Chart === "undefined" || !bars?.length) return null;
  const zoneNums = new Set();
  bars.forEach((b) => b.zones?.forEach((z) => zoneNums.add(z.zone_number)));
  const sorted = [...zoneNums].sort((a, b) => a - b);
  const labels = bars.map((b) => b.label);

  function zoneName(zn) {
    for (const b of bars) {
      const z = b.zones?.find((x) => x.zone_number === zn);
      if (z?.zone_name) return `Z${zn} ${z.zone_name}`;
    }
    return `Z${zn}`;
  }

  const datasets = sorted.map((zn) => {
    const color = ZONE_COLORS[(zn - 1) % ZONE_COLORS.length];
    return {
      label: zoneName(zn),
      data: bars.map((b) => {
        const z = b.zones?.find((x) => x.zone_number === zn);
        return z ? z.miles : 0;
      }),
      stack: "vol",
      backgroundColor: color,
      borderColor: color,
      borderWidth: 1,
    };
  });

  if (bars.some((b) => (b.unknown_miles || 0) > 0.02)) {
    datasets.push({
      label: "No HR zones",
      data: bars.map((b) => b.unknown_miles || 0),
      stack: "vol",
      backgroundColor: "rgba(139, 155, 180, 0.55)",
      borderColor: "#6b7689",
      borderWidth: 1,
    });
  }

  return new Chart(canvas, {
    type: "bar",
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: { stacked: true, ticks: { maxRotation: 45, minRotation: 0 } },
        y: {
          stacked: true,
          beginAtZero: true,
          title: { display: true, text: "Miles (by HR time share)" },
        },
      },
      plugins: {
        legend: { position: "bottom", labels: { boxWidth: 10, font: { size: 10 } } },
        tooltip: {
          callbacks: {
            footer(items) {
              const i = items[0]?.dataIndex;
              if (i == null) return "";
              const t = bars[i]?.total_miles;
              return t != null ? `Total: ${Number(t).toFixed(2)} mi` : "";
            },
          },
        },
      },
    },
  });
}

/** Aggregated time-in-zone (e.g. last 12 weeks). */
export function makeZoneDistributionChart(canvas, zones) {
  if (!canvas || typeof Chart === "undefined" || !zones?.length) return null;
  const data = zones.map((z) => Math.round(z.time_in_zone_sec / 60));
  return new Chart(canvas, {
    type: "doughnut",
    data: {
      labels: zones.map((z) => `Z${z.zone_number} ${z.zone_name}`),
      datasets: [
        {
          data,
          backgroundColor: zones.map((_, i) => ZONE_COLORS[i % ZONE_COLORS.length]),
          borderWidth: 0,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: "right", labels: { boxWidth: 10, font: { size: 11 } } },
        tooltip: {
          callbacks: {
            label(ctx) {
              const m = ctx.raw ?? 0;
              return ` ${m} min in zone`;
            },
          },
        },
      },
    },
  });
}

/** CTL / ATL / TSB from daily_training_load. Wheel / pinch zoom on X when chartjs-plugin-zoom is registered. */
export function makeTrainingLoadChart(canvas, points) {
  if (!canvas || typeof Chart === "undefined" || !points?.length) return null;
  const labels = points.map((p) => p.date);
  const hasZoom = typeof Chart !== "undefined" && Chart.registry.getPlugin("zoom");

  const plugins = {
    legend: { position: "bottom", labels: { boxWidth: 10, font: { size: 11 } } },
  };
  if (hasZoom) {
    plugins.zoom = {
      pan: { enabled: true, mode: "x" },
      zoom: {
        wheel: { enabled: true },
        pinch: { enabled: true },
        mode: "x",
      },
      limits: {
        x: { minRange: 5 },
      },
    };
  }

  return new Chart(canvas, {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "CTL (fitness)",
          data: points.map((p) => p.ctl),
          borderColor: "#3d9cf5",
          backgroundColor: "transparent",
          borderWidth: 2,
          pointRadius: 0,
          tension: 0.2,
          spanGaps: true,
        },
        {
          label: "ATL (fatigue)",
          data: points.map((p) => p.atl),
          borderColor: "#f5a623",
          backgroundColor: "transparent",
          borderWidth: 1.5,
          pointRadius: 0,
          tension: 0.2,
          spanGaps: true,
        },
        {
          label: "TSB (form)",
          data: points.map((p) => p.tsb),
          borderColor: "#3ecf8e",
          backgroundColor: "transparent",
          borderWidth: 1.5,
          pointRadius: 0,
          tension: 0.2,
          spanGaps: true,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        x: { ticks: { maxTicksLimit: 12 } },
        y: { ticks: { maxTicksLimit: 6 } },
      },
      plugins,
    },
  });
}
