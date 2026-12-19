/**
 * Forecast & Analytics screen:
 * - Hand-written SVG 80% prediction interval bars from GET /api/forecast
 * - Learning loop observation form wired to POST /api/observations
 * - Backtest metrics from GET /api/analytics (exact values, labelled SYNTHETIC)
 */
import { api } from "../api.js";

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function renderIntervalSvg(forecasts) {
  if (!forecasts.length) {
    return '<p style="color:var(--ink-muted);">No zone forecasts returned.</p>';
  }

  const rowH = 42;
  const topPad = 24;
  const bottomPad = 48;
  const leftPad = 175;
  const rightPad = 95;
  const width = 840;
  const height = topPad + forecasts.length * rowH + bottomPad;
  const plotW = width - leftPad - rightPad;

  const maxVal = Math.max(
    10,
    ...forecasts.map((f) => Number(f.upper_80 ?? f.expected_people ?? 0))
  );
  const scaleMax = Math.ceil(maxVal / 5) * 5;
  const toX = (v) => leftPad + (v / scaleMax) * plotW;

  const grid = [];
  for (let i = 0; i <= 5; i += 1) {
    const val = (scaleMax * i) / 5;
    const x = toX(val);
    grid.push(`
      <line x1="${x.toFixed(1)}" y1="${topPad - 6}" x2="${x.toFixed(1)}" y2="${height - bottomPad}"
            stroke="rgba(255,255,255,0.09)" stroke-dasharray="4 5" />
      <text x="${x.toFixed(1)}" y="${height - bottomPad + 16}" text-anchor="middle"
            fill="rgba(210,222,248,0.58)" font-size="11">${val.toFixed(0)}</text>
    `);
  }

  const rows = forecasts
    .map((f, idx) => {
      const y = topPad + idx * rowH + rowH * 0.5;
      const lo = Number(f.lower_80 ?? 0);
      const hi = Number(f.upper_80 ?? 0);
      const exp = Number(f.expected_people ?? 0);
      const xLo = toX(lo);
      const xHi = toX(hi);
      const xExp = toX(exp);
      const label = String(f.zone_id || "")
        .replace(/^zone_/, "")
        .replaceAll("_", " ")
        .replace(/\b\w/g, (c) => c.toUpperCase())
        .replace(/\bAiims\b/g, "AIIMS")
        .replace(/\bIsbt\b/g, "ISBT");
      return `
        <g>
          <title>${escapeHtml(f.zone_id)}: expected ${exp.toFixed(2)} (80% interval ${lo}–${hi})</title>
          <text x="${leftPad - 12}" y="${(y + 4).toFixed(1)}" text-anchor="end"
                fill="rgba(240,244,255,0.9)" font-size="12">
            ${escapeHtml(label)}
          </text>
          <rect x="${xLo.toFixed(1)}" y="${(y - 7).toFixed(1)}"
                width="${Math.max(4, xHi - xLo).toFixed(1)}" height="14" rx="7"
                fill="rgba(142,200,255,0.28)" stroke="rgba(142,200,255,0.68)" stroke-width="1.2" />
          <circle cx="${xExp.toFixed(1)}" cy="${y.toFixed(1)}" r="5.5"
                  fill="#ffe2a6" stroke="#020b1f" stroke-width="1.5" />
          <text x="${(xHi + 10).toFixed(1)}" y="${(y + 4).toFixed(1)}"
                fill="rgba(255,244,216,0.9)" font-size="11" font-variant-numeric="tabular-nums">
            ${exp.toFixed(1)} [${lo}–${hi}]
          </text>
        </g>
      `;
    })
    .join("");

  return `
    <svg viewBox="0 0 ${width} ${height}" style="width:100%; height:auto; display:block;"
         role="img" aria-label="Per-zone forecast estimates with 80 percent intervals">
      ${grid.join("")}
      ${rows}
      <text x="${leftPad + plotW / 2}" y="${height - 10}" text-anchor="middle"
            fill="rgba(210,222,248,0.5)" font-size="11">
        Expected people (estimate) — shaded bar = 80% interval (lower_80 to upper_80)
      </text>
    </svg>
  `;
}

export function renderAnalytics(container, state, hooks) {
  const forecast = state.forecast;
  const forecasts = forecast?.forecasts || [];
  const analyticsResp = state.analytics;
  const metrics = analyticsResp?.analytics || null;
  const obsResult = state.obsResult || null;
  const obsError = state.obsError || null;
  const obsBusy = Boolean(state.obsBusy);

  const defaultZone = forecasts[0]?.zone_id || "zone_kashmere_gate";
  const defaultCold = Number(forecast?.cold_severity ?? 0.5).toFixed(4);
  const todayIso = new Date().toISOString().slice(0, 10);

  const zoneOptions = forecasts
    .map((f) => `<option value="${escapeHtml(f.zone_id)}">${escapeHtml(f.zone_id)}</option>`)
    .join("");

  const strategies = Array.isArray(metrics?.strategies) ? metrics.strategies : null;
  const strategyHtml = strategies
    ? `
      <table class="data-table">
        <thead>
          <tr>
            <th>Strategy</th>
            <th>Reached</th>
            <th>Team-hrs</th>
            <th>Reached / hr</th>
            <th>Violations</th>
            <th>Feasibility</th>
          </tr>
        </thead>
        <tbody>
          ${strategies
            .map(
              (s) => `
            <tr>
              <td>${escapeHtml(s.strategy)}</td>
              <td>${escapeHtml(s.total_people_reached)}</td>
              <td>${escapeHtml(s.total_team_hours)}</td>
              <td>${escapeHtml(s.people_reached_per_team_hour)}</td>
              <td>${escapeHtml(s.shelter_capacity_violations)}</td>
              <td>${(Number(s.assignment_feasibility || 0) * 100).toFixed(1)}%</td>
            </tr>
          `
            )
            .join("")}
        </tbody>
      </table>
    `
    : `
      <div style="font-size:0.84rem; color:var(--ink-secondary); line-height:1.55;">
        Strategy comparison (<code>last_night_locations</code>, <code>forecast_driven</code>, <code>oracle</code>)
        is produced offline by <code>python -m backend.ml.simulation</code> and is not currently returned by
        <code>GET /api/analytics</code>. No hardcoded numbers are shown here.
      </div>
    `;

  container.innerHTML = `
    <div class="section-heading">
      <h2>Per-Zone Forecast Estimates (80% Interval)</h2>
      <span>
        <span class="badge badge-estimate">estimate</span>
        ${forecast?.simulated_scenario ? '<span class="badge badge-simulated">SIMULATED SCENARIO</span>' : ""}
        ${forecast?.is_synthetic ? '<span class="badge badge-synthetic">SYNTHETIC DATA</span>' : ""}
      </span>
    </div>

    <section class="glass-panel chart-panel">
      ${renderIntervalSvg(forecasts)}
    </section>

    <div class="section-heading">
      <h2>Learning Loop — Submit Observation</h2>
      <span class="chip chip-info">POST /api/observations</span>
    </div>

    <section class="glass-panel insights-panel">
      <div class="obs-form-grid">
        <div class="field-group">
          <label for="obs-zone">Zone</label>
          <select id="obs-zone" class="glass-select">${zoneOptions}</select>
        </div>
        <div class="field-group">
          <label for="obs-cold">Cold severity (0–1)</label>
          <input id="obs-cold" type="number" step="0.0001" min="0" max="1" class="glass-input" value="${escapeHtml(defaultCold)}" />
        </div>
        <div class="field-group">
          <label for="obs-actual">Actual people</label>
          <input id="obs-actual" type="number" step="1" min="0" class="glass-input" value="25" />
        </div>
        <div class="field-group">
          <label for="obs-date">Date</label>
          <input id="obs-date" type="date" class="glass-input" value="${todayIso}" />
        </div>
      </div>

      <div class="toolbar-group" style="justify-content: space-between;">
        <label style="display:inline-flex; align-items:center; gap:0.5rem; font-size:0.84rem; color:var(--ink-secondary); cursor:pointer;">
          <input type="checkbox" id="obs-synthetic" checked />
          Mark observation as <strong>is_synthetic: true</strong>
        </label>
        <button type="button" class="glass-btn glass-btn-sm" id="obs-submit-btn" ${obsBusy ? "disabled" : ""}>
          ${obsBusy ? "Updating…" : "Submit observation"}
        </button>
      </div>

      ${obsError ? `<div class="alert-box alert-danger">${escapeHtml(obsError)}</div>` : ""}
      ${
        obsResult
          ? `
        <div class="alert-box alert-ok">
          <strong>Posterior updated for ${escapeHtml(obsResult.zone_id)}:</strong>
          Predicted <strong>${escapeHtml(obsResult.predicted_people)}</strong> vs
          Actual <strong>${escapeHtml(obsResult.actual_people)}</strong> &middot;
          forecast_error = <strong>${escapeHtml(obsResult.forecast_error)}</strong>
          (observations: ${escapeHtml(obsResult.observation_count)}).
        </div>
      `
          : ""
      }
    </section>

    <div class="section-heading">
      <h2>Backtest Metrics</h2>
      <span class="badge badge-synthetic">${escapeHtml(metrics?.data_label || "SYNTHETIC")}</span>
    </div>

    ${
      metrics
        ? `
      <section class="kpi-grid">
        <article class="glass-panel kpi-card">
          <div class="kpi-label"><span>Poisson-Gamma MAE</span></div>
          <div class="kpi-value">${escapeHtml(metrics.model_mae)}</div>
          <div class="kpi-sub">beta mode: ${escapeHtml(metrics.beta_mode)}</div>
        </article>
        <article class="glass-panel kpi-card">
          <div class="kpi-label"><span>Naive Baseline MAE</span></div>
          <div class="kpi-value">${escapeHtml(metrics.naive_baseline_mae)}</div>
          <div class="kpi-sub">Previous night's count</div>
        </article>
        <article class="glass-panel kpi-card">
          <div class="kpi-label"><span>MAE Improvement</span></div>
          <div class="kpi-value">${escapeHtml(metrics.mae_improvement)}</div>
          <div class="kpi-sub">${escapeHtml(metrics.evaluation_count)} zone-night predictions</div>
        </article>
        <article class="glass-panel kpi-card">
          <div class="kpi-label"><span>80% Interval Coverage</span></div>
          <div class="kpi-value">${(Number(metrics.interval_coverage || 0) * 100).toFixed(1)}%</div>
          <div class="kpi-sub">${escapeHtml(metrics.zone_count)} zones evaluated</div>
        </article>
      </section>
    `
        : '<div class="glass-panel state-card"><p>Analytics metrics unavailable.</p></div>'
    }

    <section class="glass-panel table-panel" style="padding: 1.15rem 1.3rem;">
      <div class="section-heading" style="margin-bottom:0.6rem;">
        <h2>Strategy Comparison</h2>
        <span class="badge badge-synthetic">SYNTHETIC</span>
      </div>
      ${strategyHtml}
    </section>

    <div class="glass-panel note-banner">
      ${escapeHtml(analyticsResp?.note || "Backtest metrics reflect stored logs; when labelled SYNTHETIC, they are not real-world accuracy results.")}
    </div>
  `;

  const zoneSelect = container.querySelector("#obs-zone");
  if (zoneSelect && defaultZone) zoneSelect.value = defaultZone;

  container.querySelector("#obs-submit-btn")?.addEventListener("click", async () => {
    const zoneId = zoneSelect?.value;
    const cold = Number(container.querySelector("#obs-cold")?.value);
    const actual = Number(container.querySelector("#obs-actual")?.value);
    const dateVal = container.querySelector("#obs-date")?.value || undefined;
    const isSynth = Boolean(container.querySelector("#obs-synthetic")?.checked);

    state.obsBusy = true;
    state.obsError = null;
    state.obsResult = null;
    hooks.rerender();

    try {
      const resp = await api.submitObservation({
        zone_id: zoneId,
        cold_severity: cold,
        actual_people: actual,
        date: dateVal,
        is_synthetic: isSynth,
      });
      state.obsResult = resp.observation;
      await hooks.refreshForecastAndAnalytics();
    } catch (err) {
      state.obsError = err.message;
    } finally {
      state.obsBusy = false;
      hooks.rerender();
    }
  });
}
