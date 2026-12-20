/**
 * Priority Queue screen renderer wired to GET /api/priority.
 */

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function whyThisRank(item) {
  if (item.source === "forecast_only") {
    const interval =
      item.lower_80 !== undefined && item.upper_80 !== undefined
        ? ` (80% interval: ${item.lower_80}–${item.upper_80})`
        : "";
    return `Forecast estimate only — no reports tonight${interval}. Flags unknown (partial weight applied).`;
  }
  if (item.rank_adjusted && item.rank_adjustment_reason) {
    return item.rank_adjustment_reason;
  }
  const c = item.components || {};
  const details = `${c.P} expected people, cold severity ${Number(c.C || 0).toFixed(2)}.`;
  if (item.has_vulnerability) {
    return `Elevated by vulnerability weight; ${details}`;
  }
  return `Driven by ${details}`;
}

export function renderPriority(container, state) {
  const { priority, simulate, simTemp } = state;
  const rows = priority?.ranked_hotspots || [];

  const rowsHtml = rows
    .map((item) => {
      const c = item.components || {};
      const isForecastOnly = item.source === "forecast_only";
      const formula = `${Number(c.C ?? 0).toFixed(2)} × ${Number(c.P ?? 0).toFixed(1)} × ${Number(c.V ?? 1).toFixed(2)} / (1 + ${Number(c.T_minutes ?? 0).toFixed(0)})`;

      const chips = [];
      if (isForecastOnly) {
        chips.push('<span class="badge badge-estimate">estimate</span>');
        chips.push('<span class="chip chip-info">forecast only</span>');
      } else {
        chips.push('<span class="chip chip-none">reports</span>');
      }
      chips.push(
        `<span class="chip ${item.low_confidence ? "chip-moderate" : "chip-none"}">${escapeHtml(item.confidence)} conf</span>`
      );
      if (item.has_vulnerability) {
        chips.push('<span class="chip chip-high">vulnerable</span>');
      }
      if (item.uncertain) {
        chips.push('<span class="chip chip-moderate">uncertain</span>');
      }
      if (item.rank_adjusted) {
        chips.push('<span class="chip chip-info">rank adjusted</span>');
      }
      if (c.T_capped) {
        chips.push('<span class="chip chip-info">T capped</span>');
      }

      return `
        <tr class="${isForecastOnly ? "row-forecast-only" : ""}">
          <td>
            <span class="rank-pill ${item.rank <= 3 ? "rank-top" : ""}">${item.rank}</span>
          </td>
          <td>
            <strong style="color: #fffaf0;">${escapeHtml(item.location)}</strong>
            ${isForecastOnly ? ' <span class="badge badge-estimate" style="margin-left:0.3rem;">estimate</span>' : ""}
            <div style="font-size: 0.74rem; color: var(--ink-muted); margin-top: 0.15rem;">
              ${escapeHtml(item.zone_id || "")}
            </div>
          </td>
          <td style="font-weight: 700; color: var(--glow-white-gold); font-variant-numeric: tabular-nums;">
            ${Number(item.priority_score ?? 0).toFixed(4)}
          </td>
          <td>
            <div class="formula-line">${formula}</div>
            <div style="font-size: 0.72rem; color: var(--ink-muted); margin-top: 0.2rem;">
              C=${Number(c.C ?? 0).toFixed(2)} &middot; P=${Number(c.P ?? 0).toFixed(1)} &middot; V=${Number(c.V ?? 1).toFixed(2)} &middot; T=${Number(c.T_minutes ?? 0).toFixed(0)}m
            </div>
          </td>
          <td><div class="chips-wrap">${chips.join("")}</div></td>
          <td>
            <div class="why-text ${item.rank_adjusted ? "why-adjusted" : ""}">
              ${escapeHtml(whyThisRank(item))}
            </div>
          </td>
        </tr>
      `;
    })
    .join("");

  container.innerHTML = `
    <div class="glass-panel note-banner">
      <strong>Travel time note:</strong>
      Travel time is a default estimate here; haversine travel-time estimates appear in the dispatch plan.
      ${
        simulate
          ? ` &nbsp;<span class="badge badge-simulated">SIMULATED SCENARIO (${escapeHtml(simTemp)}°C)</span>`
          : ""
      }
    </div>

    <div class="section-heading">
      <h2>Ranked Hotspots (${rows.length})</h2>
      <span>Cold severity (internal): ${escapeHtml(priority?.cold_severity)}</span>
    </div>

    <div class="glass-panel table-panel">
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>Rank</th>
              <th>Location</th>
              <th>Score</th>
              <th>C × P × V / (1 + T)</th>
              <th>Flags</th>
              <th>Why this rank</th>
            </tr>
          </thead>
          <tbody>
            ${rowsHtml || '<tr><td colspan="6" style="text-align:center; color:var(--ink-muted);">No hotspots available.</td></tr>'}
          </tbody>
        </table>
      </div>
    </div>

    <div class="glass-panel note-banner">
      ${escapeHtml(priority?.note || "cold_severity is an internal Shpres score, not an official IMD classification.")}
    </div>
  `;
}
