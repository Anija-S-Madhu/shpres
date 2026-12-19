/**
 * Live operations map (hand-written SVG lat/lon projection, no external tiles).
 */

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function rankColor(rank, total) {
  if (rank === 1) return "#ff8266";
  if (rank === 2) return "#f5ae5d";
  if (rank === 3) return "#f2d06b";
  const ratio = total > 1 ? (rank - 1) / (total - 1) : 0;
  return ratio < 0.65 ? "#8ec8ff" : "#7fa0c9";
}

export function renderMap(container, state) {
  const { hotspots, priority, simulate } = state;
  const hotspotList = hotspots?.hotspots || [];
  const rankedList = priority?.ranked_hotspots || [];

  const rankById = new Map(rankedList.map((r) => [r.hotspot_id, r]));
  const reportPoints = hotspotList.map((hs) => {
    const ranked = rankById.get(hs.hotspot_id) || {};
    return {
      ...hs,
      source: ranked.source || hs.source || "reports",
      rank: ranked.rank ?? 99,
      priority_score: ranked.priority_score ?? 0,
      has_vulnerability:
        ranked.has_vulnerability ?? Boolean(hs.children || hs.elderly || hs.disability),
      low_confidence: ranked.low_confidence ?? hs.confidence === "low",
      uncertain: ranked.uncertain ?? false,
    };
  });

  // Include forecast_only hotspots from /api/priority (zones with no reports tonight).
  const reportIds = new Set(hotspotList.map((h) => h.hotspot_id));
  const forecastOnlyPoints = rankedList
    .filter((r) => r.source === "forecast_only" && !reportIds.has(r.hotspot_id))
    .map((r) => ({
      hotspot_id: r.hotspot_id,
      location: r.location,
      zone_id: r.zone_id,
      latitude: r.latitude,
      longitude: r.longitude,
      expected_people: r.components?.P ?? 0,
      min_people: r.lower_80 ?? r.components?.P ?? 0,
      max_people: r.upper_80 ?? r.components?.P ?? 0,
      report_count: 0,
      confidence: r.confidence || "low",
      source: "forecast_only",
      rank: r.rank ?? 99,
      priority_score: r.priority_score ?? 0,
      has_vulnerability: false,
      low_confidence: true,
      uncertain: Boolean(r.uncertain),
    }));

  const points = [...reportPoints, ...forecastOnlyPoints];

  if (points.length === 0) {
    container.innerHTML = `
      <div class="glass-panel state-card">
        <h2>No hotspots to display</h2>
        <p>No clustered hotspots were returned for the selected night.</p>
      </div>
    `;
    return;
  }

  const width = 800;
  const height = 500;
  const padX = 76;
  const padY = 58;

  const shelterList = state.shelters?.shelters || [];
  const allLats = [
    ...points.map((p) => Number(p.latitude)),
    ...shelterList.map((s) => Number(s.latitude)),
  ];
  const allLons = [
    ...points.map((p) => Number(p.longitude)),
    ...shelterList.map((s) => Number(s.longitude)),
  ];
  const minLat = Math.min(...allLats) - 0.015;
  const maxLat = Math.max(...allLats) + 0.015;
  const minLon = Math.min(...allLons) - 0.018;
  const maxLon = Math.max(...allLons) + 0.018;

  const latSpan = Math.max(0.01, maxLat - minLat);
  const lonSpan = Math.max(0.01, maxLon - minLon);

  const projectX = (lon) => padX + ((lon - minLon) / lonSpan) * (width - padX * 2);
  const projectY = (lat) => height - padY - ((lat - minLat) / latSpan) * (height - padY * 2);

  const maxPeople = Math.max(...points.map((p) => Number(p.expected_people || 1)), 1);
  const radiusFor = (people) => 11 + (Math.sqrt(Math.max(1, people)) / Math.sqrt(maxPeople)) * 18;

  // Grid lines (lat/lon)
  const gridLines = [];
  for (let i = 0; i <= 4; i += 1) {
    const gx = padX + (i / 4) * (width - padX * 2);
    const lonVal = minLon + (i / 4) * lonSpan;
    gridLines.push(`
      <line x1="${gx.toFixed(1)}" y1="${padY}" x2="${gx.toFixed(1)}" y2="${height - padY}"
            stroke="rgba(255,255,255,0.08)" stroke-dasharray="4 6" />
      <text x="${gx.toFixed(1)}" y="${height - 24}" text-anchor="middle"
            fill="rgba(210,222,248,0.52)" font-size="11">${lonVal.toFixed(3)}°E</text>
    `);

    const gy = padY + (i / 4) * (height - padY * 2);
    const latVal = maxLat - (i / 4) * latSpan;
    gridLines.push(`
      <line x1="${padX}" y1="${gy.toFixed(1)}" x2="${width - padX}" y2="${gy.toFixed(1)}"
            stroke="rgba(255,255,255,0.08)" stroke-dasharray="4 6" />
      <text x="${padX - 10}" y="${(gy + 4).toFixed(1)}" text-anchor="end"
            fill="rgba(210,222,248,0.52)" font-size="11">${latVal.toFixed(3)}°N</text>
    `);
  }

  // Draw lower-priority nodes first so rank #1 sits crisply on top
  const sortedDraw = [...points].sort((a, b) => b.rank - a.rank);
  const nodesSvg = sortedDraw
    .map((p) => {
      const cx = projectX(Number(p.longitude));
      const cy = projectY(Number(p.latitude));
      const r = radiusFor(Number(p.expected_people || 1));
      const isForecastOnly = p.source === "forecast_only";
      const color = isForecastOnly ? "#8ec8ff" : rankColor(p.rank, points.length);
      const vulnRing = p.has_vulnerability
        ? `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(r + 6).toFixed(1)}"
                   fill="none" stroke="rgba(255,244,216,0.78)" stroke-width="1.8" opacity="0.9" />`
        : "";
      const dashAttr = isForecastOnly
        ? 'stroke-dasharray="2 3"'
        : p.low_confidence
          ? 'stroke-dasharray="4 3"'
          : "";
      const strokeColor = isForecastOnly
        ? "#8ec8ff"
        : p.low_confidence
          ? "#ffe2a6"
          : "rgba(255,255,255,0.85)";
      const fillOpacity = isForecastOnly ? "0.26" : "0.72";
      const labelColor = isForecastOnly ? "#e8f4ff" : "#020b1f";
      const labelText = isForecastOnly ? `E${p.rank}` : `${p.rank}`;
      return `
        <g class="map-node" tabindex="0" data-hotspot-id="${escapeHtml(p.hotspot_id)}"
           aria-label="${escapeHtml(p.location)}, rank ${p.rank}, ${p.expected_people} expected people${isForecastOnly ? ' (forecast estimate only)' : ''}">
          ${vulnRing}
          <circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(1)}"
                  fill="${color}" fill-opacity="${fillOpacity}"
                  stroke="${strokeColor}" stroke-width="${isForecastOnly ? '2.0' : '1.8'}" ${dashAttr} />
          <text x="${cx.toFixed(1)}" y="${(cy + 4).toFixed(1)}" text-anchor="middle"
                fill="${labelColor}" font-size="${isForecastOnly ? '10' : '11'}" font-weight="700">${labelText}</text>
        </g>
      `;
    })
    .join("");

  const sheltersSvg = shelterList
    .map((s) => {
      const cx = projectX(Number(s.longitude));
      const cy = projectY(Number(s.latitude));
      const full = Number(s.available_beds) <= 0;
      const fill = full ? "#ff7a7a" : "#7fe0b6";
      return `
        <g class="map-shelter" tabindex="0" data-shelter-id="${escapeHtml(s.shelter_id)}"
           aria-label="Shelter ${escapeHtml(s.name)}, ${s.available_beds} free beds">
          <rect x="${(cx - 7).toFixed(1)}" y="${(cy - 7).toFixed(1)}" width="14" height="14" rx="3"
                transform="rotate(45 ${cx.toFixed(1)} ${cy.toFixed(1)})"
                fill="${fill}" fill-opacity="0.88" stroke="#020b1f" stroke-width="1.5" />
        </g>
      `;
    })
    .join("");

  const miniListHtml = [...points]
    .sort((a, b) => a.rank - b.rank)
    .map(
      (p) => `
      <div class="hotspot-mini">
        <span><strong>#${p.rank}</strong> ${escapeHtml(p.location)}</span>
        <span style="color: var(--glow-white-gold); font-variant-numeric: tabular-nums;">
          ${Number(p.expected_people).toFixed(1)}
        </span>
      </div>
    `
    )
    .join("");

  container.innerHTML = `
    <div class="section-heading">
      <h2>Delhi Hotspot Projection (No External Tiles)</h2>
      <span>
        Night: ${escapeHtml(hotspots?.night || "latest")}
        ${simulate ? '&middot; <span class="badge badge-simulated">SIMULATED SCENARIO</span>' : ""}
      </span>
    </div>

    <div class="map-layout">
      <div class="glass-panel map-panel">
        <div class="ops-svg-wrap" id="ops-svg-wrap">
          <svg class="ops-svg" viewBox="0 0 ${width} ${height}" role="img"
               aria-label="Projected latitude and longitude map of outreach hotspots and shelters">
            ${gridLines.join("")}
            ${sheltersSvg}
            ${nodesSvg}
          </svg>
          <div class="map-tooltip" id="map-tooltip" hidden></div>
        </div>
      </div>

      <aside class="glass-panel legend-panel">
        <h3>Legend</h3>
        <div class="legend-item">
          <span class="legend-swatch" style="background: #ff8266; border: 1.5px solid #fff;"></span>
          <span>Priority rank #1 (highest urgency)</span>
        </div>
        <div class="legend-item">
          <span class="legend-swatch" style="background: #f5ae5d; border: 1.5px solid #fff;"></span>
          <span>Rank #2 &ndash; #3 (amber/gold)</span>
        </div>
        <div class="legend-item">
          <span class="legend-swatch" style="background: #8ec8ff; border: 1.5px solid #fff;"></span>
          <span>Lower priority ranks</span>
        </div>
        <div class="legend-item">
          <span class="legend-swatch" style="background: transparent; border: 2px solid rgba(255,244,216,0.85);"></span>
          <span>Outer ring = vulnerability flag present</span>
        </div>
        <div class="legend-item">
          <span class="legend-swatch" style="background: transparent; border: 2px dashed #ffe2a6;"></span>
          <span>Dashed outline = low confidence (1 report)</span>
        </div>
        <div class="legend-item">
          <span class="legend-swatch" style="background: rgba(142,200,255,0.26); border: 2px dotted #8ec8ff;"></span>
          <span>Forecast-only estimate (no reports tonight)</span>
        </div>
        <div class="legend-item">
          <span class="legend-swatch" style="background: #7fe0b6; border-radius: 3px; transform: rotate(45deg) scale(0.72); border: 1.5px solid #020b1f;"></span>
          <span>Shelter with free beds (diamond)</span>
        </div>
        <div class="legend-item">
          <span class="legend-swatch" style="background: #ff7a7a; border-radius: 3px; transform: rotate(45deg) scale(0.72); border: 1.5px solid #020b1f;"></span>
          <span>Full shelter (0 free beds)</span>
        </div>
        <div class="legend-item" style="font-size: 0.78rem; color: var(--ink-muted);">
          Circle size scales with expected_people (median estimate).
        </div>

        <h3 style="margin-top: 0.4rem;">Ranked Hotspots (${points.length})</h3>
        <div class="legend-list">${miniListHtml}</div>
      </aside>
    </div>

    <div class="glass-panel note-banner">
      Hover or focus any hotspot circle or shelter diamond for exact details.
    </div>
  `;

  const wrap = container.querySelector("#ops-svg-wrap");
  const tooltip = container.querySelector("#map-tooltip");
  const byId = new Map(points.map((p) => [p.hotspot_id, p]));

  function showTooltip(node) {
    const p = byId.get(node.dataset.hotspotId);
    if (!p) return;

    const flags = [];
    if (p.source === "forecast_only") {
      flags.push('<span class="badge badge-estimate">estimate</span>');
      flags.push('<span class="chip chip-info">forecast only</span>');
      flags.push('<span class="chip chip-moderate">uncertain</span>');
    } else {
      if (p.children) flags.push('<span class="chip chip-severe">children</span>');
      if (p.elderly) flags.push('<span class="chip chip-high">elderly</span>');
      if (p.disability) flags.push('<span class="chip chip-moderate">disability</span>');
      if (p.low_confidence) flags.push('<span class="chip chip-moderate">low confidence</span>');
      if (flags.length === 0) flags.push('<span class="chip chip-none">no flags</span>');
    }

    tooltip.innerHTML = `
      <h4>${escapeHtml(p.location)}</h4>
      <div class="map-tooltip-row"><span>Priority rank</span><strong>#${p.rank} (${Number(p.priority_score).toFixed(3)})</strong></div>
      <div class="map-tooltip-row"><span>${p.source === "forecast_only" ? "Forecast (est.)" : "Expected people"}</span><strong>${Number(p.expected_people).toFixed(1)} (${p.min_people}–${p.max_people})</strong></div>
      <div class="map-tooltip-row"><span>Source</span><span>${escapeHtml(p.source)} (${escapeHtml(p.confidence)})</span></div>
      <div class="map-tooltip-row"><span>Coords</span><span>${Number(p.latitude).toFixed(4)}, ${Number(p.longitude).toFixed(4)}</span></div>
      <div class="map-tooltip-flags">${flags.join("")}</div>
    `;
    tooltip.hidden = false;

    const wrapRect = wrap.getBoundingClientRect();
    const nodeRect = node.getBoundingClientRect();
    const left = nodeRect.left - wrapRect.left + nodeRect.width / 2 + 14;
    const top = nodeRect.top - wrapRect.top - 10;

    const maxLeft = Math.max(8, wrapRect.width - 255);
    const maxTop = Math.max(8, wrapRect.height - 155);
    tooltip.style.left = `${Math.max(8, Math.min(left, maxLeft))}px`;
    tooltip.style.top = `${Math.max(8, Math.min(top, maxTop))}px`;
  }

  function hideTooltip() {
    tooltip.hidden = true;
  }

  const shelterById = new Map(shelterList.map((s) => [s.shelter_id, s]));

  function showShelterTooltip(node) {
    const s = shelterById.get(node.dataset.shelterId);
    if (!s) return;
    tooltip.innerHTML = `
      <h4>${escapeHtml(s.name)}</h4>
      <div class="map-tooltip-row"><span>Beds</span><strong>${s.occupied_beds} / ${s.total_beds}</strong></div>
      <div class="map-tooltip-row"><span>Free beds</span><strong>${s.available_beds}</strong></div>
      <div class="map-tooltip-row"><span>Coords</span><span>${Number(s.latitude).toFixed(4)}, ${Number(s.longitude).toFixed(4)}</span></div>
      <div class="map-tooltip-flags"><span class="chip ${s.available_beds <= 0 ? "chip-severe" : "chip-none"}">${s.available_beds <= 0 ? "FULL" : "OPEN"}</span></div>
    `;
    tooltip.hidden = false;
    const wrapRect = wrap.getBoundingClientRect();
    const nodeRect = node.getBoundingClientRect();
    tooltip.style.left = `${Math.max(8, Math.min(nodeRect.left - wrapRect.left + 16, wrapRect.width - 255))}px`;
    tooltip.style.top = `${Math.max(8, Math.min(nodeRect.top - wrapRect.top - 10, wrapRect.height - 140))}px`;
  }

  container.querySelectorAll(".map-node").forEach((node) => {
    node.addEventListener("mouseenter", () => showTooltip(node));
    node.addEventListener("focus", () => showTooltip(node));
    node.addEventListener("mouseleave", hideTooltip);
    node.addEventListener("blur", hideTooltip);
  });

  container.querySelectorAll(".map-shelter").forEach((node) => {
    node.addEventListener("mouseenter", () => showShelterTooltip(node));
    node.addEventListener("focus", () => showShelterTooltip(node));
    node.addEventListener("mouseleave", hideTooltip);
    node.addEventListener("blur", hideTooltip);
  });
}
