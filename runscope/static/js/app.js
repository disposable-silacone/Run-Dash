import { renderDashboard } from "./dashboard.js";
import { renderActivityDetail } from "./activity_detail.js";
import { renderGear } from "./gear.js";

const app = document.getElementById("app");

function parseHash() {
  const h = (window.location.hash || "#/dashboard").replace(/^#/, "");
  const parts = h.split("/").filter(Boolean);
  return { view: parts[0] || "dashboard", id: parts[1] ? parseInt(parts[1], 10) : null };
}

async function route() {
  const { view, id } = parseHash();
  app.innerHTML = `<p class="muted">Loading…</p>`;
  try {
    if (view === "activity" && id) {
      await renderActivityDetail(app, id);
    } else if (view === "gear") {
      await renderGear(app);
    } else if (view === "activities") {
      await renderDashboard(app, {
        activitiesOnly: true,
        sort: "date_desc",
        quality: "",
      });
    } else {
      await renderDashboard(app, { activitiesOnly: false, chartRange: "ytd" });
    }
  } catch (e) {
    app.innerHTML = `<p class="muted">Error: ${e.message}</p>`;
    console.error(e);
  }
}

window.addEventListener("hashchange", route);
route();
