/**
 * Overview screen renderer wired to /api/weather, /api/hotspots,
 * /api/priority, and /api/forecast.
 */

function severityColor(alertLevel) {
  switch (alertLevel) {
    case "severe":
      return "linear-gradient(90deg, #ff7a7a, #ff5454)";
    case "high":
      return "linear-gradient(90deg, #ffae6d, #ff8157)";
    case "moderate":
      return "linear-gradient(90deg, #f5cf78, #f2a950)";
    default:
      return "linear-gradient(90deg, #7fe0b6, #56c2d6)";
  }
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function renderOverview(container, state) {
  const { weather, hotspots, priority, forecast, simulate, simTemp } = state;

  const hotspotList = hotspots?.hotspots || [];
  const rankedList = priority?.ranked_hotspots || [];
  const forecastList = forecast?.forecasts || [];
  const weatherDays = weather?.forecast || [];

  const totalExpectedHotspotPeople = hotspotList.reduce(
    (sum, h) => sum + Number(h.expected_people || 0),
    0
  );
  const totalForecastEstimate = forecastList.reduce(
    (sum, f) => sum + Number(f.expected_people || 0),
    0
  );
  const topHotspot = rankedList[0] || null;

  const simBanner = simulate
    ? `
      <div class="sim-banner">
        <div>
          <span class="badge badge-simulated">SIMULATED SCENARIO</span>
          &nbsp;Showing what-if cold severity at <strong>${escapeHtml(simTemp)}°C</strong>
          (internal severity: <strong>${escapeHtml(priority?.cold_severity)}</strong>,
          alert: <strong>${escapeHtml(forecast?.alert_level || "n/a")}</strong>).
        </div>
        <span>Live Open-Meteo 3-day cards below remain actual forecast data.</span>
      </div>
    `
    : "";

  const weatherCardsHtml = weatherDays
    .map((day, idx) => {
      const pct = Math.max(0, Math.min(100, Number(day.cold_severity || 0) * 100));
      const alertClass = `chip-${escapeHtml(day.alert_level || "none")}`;
      const label = idx === 0 ? "Tonight / Day 1" : `Day ${idx + 1}`;
      return `
        <article class="glass-panel glass-refract weather-card">
          <div class="weather-head">
            <div>
              <div class="weather-date">${escapeHtml(day.date)}</div>
              <div class="weather-meta">${label}</div>
            </div>
            <span class="chip ${alertClass}">${escapeHtml(day.alert_level)}</span>
          </div>
          <div class="weather-temp">${escapeHtml(day.min_temp_c)}°C</div>
          <div class="weather-meta">Min temp &middot; Max wind ${escapeHtml(day.max_wind_kmh)} km/h</div>
          <div class="severity-bar-wrap">
            <div class="severity-bar-label">
              <span>Cold severity (internal)</span>
              <strong>${Number(day.cold_severity || 0).toFixed(2)} / 1.00</strong>
            </div>
            <div class="severity-track">
              <div
                class="severity-fill"
                style="width: ${pct.toFixed(1)}%; background: ${severityColor(day.alert_level)};"
              ></div>
            </div>
          </div>
        </article>
      `;
    })
    .join("");

  container.innerHTML = `
    ${simBanner}

    <section class="kpi-grid" aria-label="Key nightly metrics">
      <article class="glass-panel kpi-card">
        <div class="kpi-label">
          <span>Hotspots tonight</span>
          ${hotspots?.is_synthetic ? '<span class="badge badge-synthetic">SYNTHETIC</span>' : ""}
        </div>
        <div class="kpi-value">${hotspotList.length}</div>
        <div class="kpi-sub">Clustered from ${escapeHtml(hotspots?.night || "latest night")} reports</div>
      </article>

      <article class="glass-panel kpi-card">
        <div class="kpi-label">
          <span>Expected people</span>
          <span class="badge badge-estimate">estimate</span>
        </div>
        <div class="kpi-value">${totalExpectedHotspotPeople.toFixed(1)}</div>
        <div class="kpi-sub">Sum of hotspot medians (not raw report sums)</div>
      </article>

      <article class="glass-panel kpi-card">
        <div class="kpi-label">
          <span>Forecast total</span>
          <span class="badge badge-estimate">estimate</span>
        </div>
        <div class="kpi-value">${totalForecastEstimate.toFixed(1)}</div>
        <div class="kpi-sub">${forecastList.length} zones &middot; Poisson-Gamma estimate</div>
      </article>

      <article class="glass-panel kpi-card">
        <div class="kpi-label">
          <span>Top-ranked location</span>
          ${simulate ? '<span class="badge badge-simulated">SIM</span>' : ""}
        </div>
        <div class="kpi-value kpi-location">${escapeHtml(topHotspot ? topHotspot.location : "None")}</div>
        <div class="kpi-sub">
          ${topHotspot ? `Rank #1 &middot; Score ${Number(topHotspot.priority_score).toFixed(2)}` : "No hotspots ranked"}
        </div>
      </article>
    </section>

    <div class="section-heading">
      <h2>3-Day Weather Forecast (${escapeHtml(weather?.source || "Open-Meteo")})</h2>
      <span>Timezone: ${escapeHtml(weather?.timezone || "Asia/Kolkata")}</span>
    </div>

    <section class="weather-grid" aria-label="Weather forecast">
      ${weatherCardsHtml || '<div class="glass-panel state-card"><p>No weather forecast entries returned.</p></div>'}
    </section>

    <div class="glass-panel note-banner">
      <strong>Severity note:</strong> ${escapeHtml(weather?.note || "cold_severity and alert_level are internal Shpres heuristic scores, not an official IMD classification.")}
    </div>

    <div class="glass-panel note-banner">
      <strong>Forecast &amp; data note:</strong> ${escapeHtml(forecast?.note || "Forecasts are probabilistic estimates, not guaranteed counts.")}
      ${hotspots?.aggregation_note ? `<br/>${escapeHtml(hotspots.aggregation_note)}` : ""}
    </div>
  `;
}
