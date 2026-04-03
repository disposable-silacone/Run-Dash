const MILE_M = 1609.344;

export async function renderGear(root) {
  const res = await fetch("/api/gear");
  if (!res.ok) {
    root.innerHTML = `<p class="muted">Could not load gear.</p>`;
    return;
  }
  const items = await res.json();

  const rows = items
    .map((g) => {
      const retireMi = g.retirement_distance_m / MILE_M;
      const pct = g.toward_retirement_pct;
      const barClass = pct >= 100 ? "gear-bar warn" : pct >= 80 ? "gear-bar caution" : "gear-bar";
      const retired = g.retired ? " (retired)" : "";
      return `<tr>
        <td>${escapeHtml(g.name)}${retired}</td>
        <td>${escapeHtml([g.brand, g.model].filter(Boolean).join(" ") || "—")}</td>
        <td>${g.distance_miles.toFixed(1)} mi</td>
        <td>${retireMi.toFixed(0)} mi</td>
        <td style="min-width:140px">
          <div class="${barClass}" style="--pct:${Math.min(100, pct)}%"><span>${pct}%</span></div>
        </td>
      </tr>`;
    })
    .join("");

  root.innerHTML = `
    <p><a href="#/dashboard">← Dashboard</a></p>
    <section class="card">
      <div class="card-head">
        <h2 style="margin:0">Shoes & gear</h2>
        <div class="sync-bar">
          <button type="button" class="btn" id="btn-sync-shoes">Sync from Strava</button>
          <span id="sync-shoes-status" class="muted"></span>
        </div>
      </div>
      <p class="muted small">Mileage from Strava shoe records. Use <strong>Sync from Strava</strong> to refresh; import from a Strava export also fills this table.</p>
      <table>
        <thead><tr><th>Name</th><th>Brand / model</th><th>Recorded mi</th><th>Retire at</th><th>Of limit</th></tr></thead>
        <tbody>${rows || `<tr><td colspan="5" class="muted">No gear yet — sync or import <code>gear.csv</code> from your export.</td></tr>`}</tbody>
      </table>
    </section>
  `;

  const btn = root.querySelector("#btn-sync-shoes");
  const st = root.querySelector("#sync-shoes-status");
  btn?.addEventListener("click", async () => {
    btn.disabled = true;
    st.textContent = "Syncing…";
    try {
      const r = await fetch("/api/gear/sync-strava", { method: "POST" });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) {
        const msg = typeof body.detail === "string" ? body.detail : r.statusText;
        throw new Error(msg || "Sync failed");
      }
      st.textContent = `Updated ${body.updated} shoe(s).`;
      await renderGear(root);
    } catch (e) {
      st.textContent = e instanceof Error ? e.message : String(e);
    } finally {
      btn.disabled = false;
    }
  });
}

function escapeHtml(s) {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
}
