/**
 * Main controller for the Shpres Dashboard (all 7 sections live).
 * All data comes directly from the Flask API via api.js — never hardcoded fallbacks.
 */
import { api } from "./api.js";
import { initSnow } from "./snow.js";
import { renderAnalytics } from "./views/analytics.js";
import { renderDispatch } from "./views/dispatch.js";
import { renderInsights } from "./views/insights.js";
import { renderMap } from "./views/map.js";
import { renderOverview } from "./views/overview.js";
import { renderPriority } from "./views/priority.js";
import { renderShelters } from "./views/shelters.js";

initSnow();

const VIEW_META = {
  overview: {
    title: "Overview",
    subtitle: "Cold-weather severity, demand estimates, and hotspot readiness",
  },
  map: {
    title: "Live operations map",
    subtitle: "Projected Delhi hotspots and shelters (no external map tiles)",
  },
  insights: {
    title: "Report intake",
    subtitle: "Volunteer free-text report parsing (rule-based; not AI-generated)",
  },
  priority: {
    title: "Priority queue",
    subtitle: "Explainable C × P × V / (1 + T) hotspot ranking",
  },
  dispatch: {
    title: "Team dispatch",
    subtitle: "Capacity-constrained heuristic plans requiring human approval",
  },
  shelters: {
    title: "Shelters",
    subtitle: "Bed availability and atomic capacity-checked updates",
  },
  analytics: {
    title: "Forecast & analytics",
    subtitle: "Per-zone 80% intervals, learning loop, and synthetic backtest metrics",
  },
};

const state = {
  view: "overview",
  simulate: false,
  simTemp: 3,
  loading: false,
  error: null,
  weather: null,
  hotspots: null,
  priority: null,
  forecast: null,
  shelters: null,
  teams: null,
  analytics: null,
  plan: null,
  dispatchBusy: false,
  dispatchError: null,
  dispatchNotice: null,
  shelterMessages: {},
  insightsDraft: "",
  insightsSynthetic: true,
  insightsBusy: false,
  insightsResult: null,
  obsBusy: false,
  obsError: null,
  obsResult: null,
};

const viewContainer = document.getElementById("view-container");
const viewTitle = document.getElementById("view-title");
const viewSubtitle = document.getElementById("view-subtitle");
const statusBadges = document.getElementById("status-badges");
const simControl = document.getElementById("sim-control");
const simToggle = document.getElementById("sim-toggle");
const simSliderWrap = document.getElementById("sim-slider-wrap");
const simSlider = document.getElementById("sim-temp-slider");
const simReadout = document.getElementById("sim-temp-readout");
const refreshBtn = document.getElementById("refresh-btn");
const sidebar = document.getElementById("sidebar");
const sidebarBackdrop = document.getElementById("sidebar-backdrop");
const mobileMenuBtn = document.getElementById("mobile-menu-btn");

function updateBadges() {
  const badges = [];
  const isSynthetic = Boolean(
    state.hotspots?.is_synthetic ||
      state.priority?.is_synthetic ||
      state.forecast?.is_synthetic ||
      state.shelters?.is_synthetic ||
      state.analytics?.analytics?.is_synthetic
  );
  if (isSynthetic) {
    badges.push('<span class="badge badge-synthetic">SYNTHETIC DATA</span>');
  }
  if (
    state.simulate ||
    state.priority?.simulated_scenario ||
    state.forecast?.simulated_scenario ||
    state.plan?.simulated_scenario
  ) {
    badges.push('<span class="badge badge-simulated">SIMULATED SCENARIO</span>');
  }
  statusBadges.innerHTML = badges.join("");
}

const hooks = {
  rerender: () => renderActiveView(),
  refreshTeamsAndShelters: async () => {
    const [shelters, teams] = await Promise.all([api.getShelters(), api.getTeams()]);
    state.shelters = shelters;
    state.teams = teams;
    renderActiveView();
  },
  refreshForecastAndAnalytics: async () => {
    const simParams = state.simulate ? { simulate_temp_c: state.simTemp } : null;
    const [forecast, analytics] = await Promise.all([
      api.getForecast(simParams),
      api.getAnalytics(),
    ]);
    state.forecast = forecast;
    state.analytics = analytics;
    renderActiveView();
  },
};

function renderActiveView() {
  const meta = VIEW_META[state.view] || VIEW_META.overview;
  viewTitle.textContent = meta.title;
  viewSubtitle.textContent = meta.subtitle;
  updateBadges();

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === state.view);
  });

  if (state.loading) {
    viewContainer.innerHTML = `
      <div class="glass-panel state-card">
        <h2>Loading live data&hellip;</h2>
        <p>Fetching weather, hotspots, priority ranking, forecasts, shelters, teams, and analytics from the backend.</p>
      </div>
    `;
    return;
  }

  if (state.error) {
    viewContainer.innerHTML = `
      <div class="glass-panel state-card state-error">
        <h2>Backend unreachable or returned an error</h2>
        <p>${state.error}</p>
        <button type="button" class="glass-btn" id="retry-btn">Retry</button>
      </div>
    `;
    viewContainer.querySelector("#retry-btn")?.addEventListener("click", loadAllData);
    return;
  }

  switch (state.view) {
    case "overview":
      renderOverview(viewContainer, state);
      break;
    case "map":
      renderMap(viewContainer, state);
      break;
    case "insights":
      renderInsights(viewContainer, state, hooks);
      break;
    case "priority":
      renderPriority(viewContainer, state);
      break;
    case "dispatch":
      renderDispatch(viewContainer, state, hooks);
      break;
    case "shelters":
      renderShelters(viewContainer, state, hooks);
      break;
    case "analytics":
      renderAnalytics(viewContainer, state, hooks);
      break;
    default:
      renderOverview(viewContainer, state);
  }
}

async function loadAllData() {
  state.loading = true;
  state.error = null;
  renderActiveView();

  const simParams = state.simulate ? { simulate_temp_c: state.simTemp } : null;

  try {
    const [weather, hotspots, priority, forecast, shelters, teams, analytics] =
      await Promise.all([
        api.getWeather(),
        api.getHotspots(),
        api.getPriority(simParams),
        api.getForecast(simParams),
        api.getShelters(),
        api.getTeams(),
        api.getAnalytics(),
      ]);
    state.weather = weather;
    state.hotspots = hotspots;
    state.priority = priority;
    state.forecast = forecast;
    state.shelters = shelters;
    state.teams = teams;
    state.analytics = analytics;
  } catch (err) {
    state.error = err?.message || "Failed to load data from the backend API.";
  } finally {
    state.loading = false;
    renderActiveView();
  }
}

function setSidebarOpen(open) {
  sidebar.classList.toggle("open", open);
  sidebarBackdrop.classList.toggle("open", open);
}

// Navigation
document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.view = btn.dataset.view;
    window.location.hash = state.view;
    setSidebarOpen(false);
    renderActiveView();
  });
});

mobileMenuBtn.addEventListener("click", () => setSidebarOpen(true));
sidebarBackdrop.addEventListener("click", () => setSidebarOpen(false));

// Simulate cold night controls
simToggle.addEventListener("change", () => {
  state.simulate = simToggle.checked;
  if (state.simulate) {
    simSlider.value = String(state.simTemp);
    simReadout.textContent = `${state.simTemp}°C`;
  }
  simControl.classList.toggle("active", state.simulate);
  simSliderWrap.hidden = !state.simulate;
  loadAllData();
});

let sliderTimer = null;
simSlider.addEventListener("input", () => {
  state.simTemp = Number(simSlider.value);
  simReadout.textContent = `${state.simTemp}°C`;
  window.clearTimeout(sliderTimer);
  sliderTimer = window.setTimeout(() => {
    if (state.simulate) loadAllData();
  }, 180);
});

refreshBtn.addEventListener("click", loadAllData);

const initialHash = window.location.hash.replace("#", "");
if (initialHash && VIEW_META[initialHash]) {
  state.view = initialHash;
}

loadAllData();
