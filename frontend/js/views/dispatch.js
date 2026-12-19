/**
 * Team Dispatch screen (main demo flow):
 * Generate plan -> inspect briefing & gap -> Approve -> Reroute around full shelter.
 */
import { api } from "../api.js";

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function renderDispatch(container, state, hooks) {
  const { plan, shelters, simulate, simTemp, dispatchError, dispatchBusy, dispatchNotice } = state;
  const shelterList = shelters?.shelters || [];

  const assignedShelterIds = new Set(
    (plan?.assignments || []).map((a) => a.shelter_id)
  );
  const rerouteOptions = shelterList
    .map((s) => {
      const tag = assignedShelterIds.has(s.shelter_id) ? " (in current plan)" : "";
      return `<option value="${escapeHtml(s.shelter_id)}">${escapeHtml(s.name)} — ${s.available_beds} free${tag}</option>`;
    })
    .join("");

  const defaultRerouteId =
    plan?.assignments?.[0]?.shelter_id || shelterList[0]?.shelter_id || "";

  let planHtml = `
    <div class="glass-panel state-card">
      <h2>No dispatch plan generated yet</h2>
      <p>
        Click <strong>Generate plan</strong> to run the nearest-neighbor capacity-constrained
        heuristic over tonight's hotspots, available teams, and free shelter beds.
        Every plan starts as <strong>proposed</strong> and requires explicit human approval.
      </p>
    </div>
  `;

  if (plan) {
    const isApproved = plan.status === "approved";
    const statusChip = isApproved
      ? '<span class="chip chip-none">approved</span>'
      : '<span class="chip chip-moderate">proposed</span>';

    const briefing = plan.briefing || null;
    const isBedrock = briefing?.source === "bedrock";
    const briefingSourceChip = isBedrock
      ? '<span class="chip chip-info">source: bedrock (AI)</span>'
      : '<span class="chip chip-moderate">source: template (not AI-generated)</span>';

    const assignmentsHtml = (plan.assignments || [])
      .map((a) => {
        const aChip =
          a.status === "approved"
            ? '<span class="chip chip-none">approved</span>'
            : '<span class="chip chip-moderate">proposed</span>';
        const reasons = (a.reasons || [])
          .map((r) => `<span class="chip">${escapeHtml(r)}</span>`)
          .join("");
        return `
          <article class="glass-panel glass-refract assignment-card">
            <div class="assignment-head">
              <div>
                <div class="assignment-title">${escapeHtml(a.team_name || a.team_id)}</div>
                <div style="font-size:0.75rem; color:var(--ink-muted);">${escapeHtml(a.team_id)} &middot; ${escapeHtml(a.assignment_id)}</div>
              </div>
              ${aChip}
            </div>
            <div class="assignment-route">
              <div><strong>Hotspot:</strong> ${escapeHtml(a.hotspot_location?.name || a.hotspot_id)}</div>
              <div><strong>Shelter:</strong> ${escapeHtml(a.shelter_name || a.shelter_id)}</div>
            </div>
            <div class="assignment-metrics">
              <div class="mini-stat">
                <span>People</span>
                <strong>${escapeHtml(a.people_to_help)}</strong>
              </div>
              <div class="mini-stat">
                <span>To hotspot</span>
                <strong>${escapeHtml(a.travel_to_hotspot_min)} min</strong>
              </div>
              <div class="mini-stat">
                <span>To shelter</span>
                <strong>${escapeHtml(a.travel_hotspot_to_shelter_min)} min</strong>
              </div>
            </div>
            <div class="chips-wrap">${reasons}</div>
          </article>
        `;
      })
      .join("");

    const changes = plan.changes || [];
    let changesHtml = "";
    if (changes.length > 0) {
      const movedIds = new Set(changes.map((c) => `${c.team_id}:${c.hotspot_id}`));
      const untouched = (plan.assignments || []).filter(
        (a) =>
          !movedIds.has(`${a.team_id}:${a.hotspot_id}`) &&
          !(a.reasons || []).some((r) => r.startsWith("rerouted_from="))
      );
      changesHtml = `
        <section class="glass-panel changes-panel" aria-label="Reroute changes">
          <div class="section-heading">
            <h2>Reroute Changes</h2>
            <span>${changes.length} changed &middot; ${untouched.length} untouched</span>
          </div>
          ${changes
            .map(
              (c) => `
            <div class="change-row">
              <span>
                <strong>${escapeHtml(c.team_id)}</strong> &middot; ${escapeHtml(c.hotspot_id)}:
                <code>${escapeHtml(c.old_shelter_id)}</code> &rarr;
                <code>${escapeHtml(c.new_shelter_id || "UNSHELTERED")}</code>
                (${escapeHtml(c.people_moved)} people)
              </span>
              <span class="chip ${c.action === "rerouted" ? "chip-info" : "chip-severe"}">
                ${escapeHtml(c.action)}
              </span>
            </div>
          `
            )
            .join("")}
          ${
            untouched.length > 0
              ? `<div style="font-size:0.8rem; color:var(--ink-muted);">
                   Untouched assignments: ${untouched
                     .map((u) => `${escapeHtml(u.team_id)} → ${escapeHtml(u.shelter_name || u.shelter_id)} (${u.people_to_help})`)
                     .join(" &middot; ")}
                 </div>`
              : `<div style="font-size:0.8rem; color:var(--ink-muted);">No assignments remained untouched.</div>`
          }
        </section>
      `;
    }

    const unassignedHtml =
      (plan.unassigned_hotspots || []).length > 0
        ? `
        <div class="glass-panel note-banner">
          <strong>Unassigned / unmet demand (${plan.unassigned_hotspots.length} entries):</strong>
          ${plan.unassigned_hotspots
            .slice(0, 6)
            .map(
              (u) =>
                `${escapeHtml(u.hotspot_id)} (${u.unsheltered_remaining} remaining — ${escapeHtml(u.reason)})`
            )
            .join(" &middot; ")}
          ${plan.unassigned_hotspots.length > 6 ? ` &middot; +${plan.unassigned_hotspots.length - 6} more` : ""}
        </div>
      `
        : "";

    planHtml = `
      <section class="gap-banner" aria-label="Unsheltered demand gap">
        <div>
          <div style="font-size:0.75rem; text-transform:uppercase; letter-spacing:0.08em; color:#ffd7c2;">
            Unsheltered remaining
          </div>
          <div class="gap-number">${escapeHtml(plan.unsheltered_remaining ?? 0)}</div>
        </div>
        <div style="flex:1; min-width:220px;">
          <strong style="color:#fffaf0;">Demand exceeds available beds and teams. This is the gap planners need to see.</strong>
          <div style="font-size:0.82rem; color:var(--ink-secondary); margin-top:0.25rem;">
            Assigned: <strong>${escapeHtml(plan.total_people_assigned ?? 0)}</strong> people &middot;
            Plan status: ${statusChip} &middot;
            ${plan.simulated_scenario ? '<span class="badge badge-simulated">SIMULATED SCENARIO</span>' : ""}
          </div>
        </div>
      </section>

      ${
        briefing
          ? `
        <section class="glass-panel briefing-card">
          <div class="section-heading">
            <h2>Dispatch Briefing</h2>
            ${briefingSourceChip}
          </div>
          <p>${escapeHtml(briefing.text)}</p>
          ${
            !isBedrock && briefing.fallback_reason
              ? `<div style="font-size:0.76rem; color:var(--ink-muted);">Reason for template wording: ${escapeHtml(briefing.fallback_reason)}</div>`
              : ""
          }
        </section>
      `
          : ""
      }

      ${changesHtml}

      <div class="section-heading">
        <h2>Assignments (${(plan.assignments || []).length})</h2>
        <span>${escapeHtml(plan.algorithm || "nearest-neighbor heuristic")} &middot; travel times are haversine estimates</span>
      </div>

      <section class="cards-grid-2">
        ${assignmentsHtml || '<div class="glass-panel state-card"><p>No feasible team assignments for this plan.</p></div>'}
      </section>

      ${unassignedHtml}
    `;
  }

  container.innerHTML = `
    <div class="glass-panel toolbar-panel">
      <div class="toolbar-group">
        <button type="button" class="glass-btn glass-btn-sm" id="gen-plan-btn" ${dispatchBusy ? "disabled" : ""}>
          ${dispatchBusy ? "Working…" : "Generate plan"}
        </button>
        <button
          type="button"
          class="glass-btn glass-btn-sm glass-btn-approve"
          id="approve-plan-btn"
          ${!plan || plan.status === "approved" || dispatchBusy ? "disabled" : ""}
        >
          ${plan?.status === "approved" ? "Plan approved" : "Approve plan"}
        </button>
        ${simulate ? `<span class="badge badge-simulated">Using ${escapeHtml(simTemp)}°C</span>` : ""}
      </div>

      <div class="toolbar-group">
        <select class="glass-select" id="reroute-shelter-select" aria-label="Shelter that became full" ${!plan ? "disabled" : ""}>
          ${rerouteOptions}
        </select>
        <button type="button" class="glass-btn glass-btn-sm" id="reroute-btn" ${!plan || dispatchBusy ? "disabled" : ""}>
          Reroute
        </button>
      </div>
    </div>

    ${dispatchError ? `<div class="alert-box alert-danger">${escapeHtml(dispatchError)}</div>` : ""}
    ${dispatchNotice ? `<div class="alert-box alert-ok">${escapeHtml(dispatchNotice)}</div>` : ""}

    ${planHtml}
  `;

  const selectEl = container.querySelector("#reroute-shelter-select");
  if (selectEl && defaultRerouteId) {
    selectEl.value = defaultRerouteId;
  }

  container.querySelector("#gen-plan-btn")?.addEventListener("click", async () => {
    state.dispatchBusy = true;
    state.dispatchError = null;
    state.dispatchNotice = null;
    hooks.rerender();
    try {
      const body = state.simulate ? { simulate_temp_c: state.simTemp } : {};
      const resp = await api.createDispatchPlan(body);
      state.plan = resp.plan;
      state.dispatchNotice = `Generated plan ${resp.plan.plan_id} with status "proposed". Explicit approval required before dispatch.`;
    } catch (err) {
      state.dispatchError = err.message;
    } finally {
      state.dispatchBusy = false;
      hooks.rerender();
    }
  });

  container.querySelector("#approve-plan-btn")?.addEventListener("click", async () => {
    if (!state.plan) return;
    state.dispatchBusy = true;
    state.dispatchError = null;
    state.dispatchNotice = null;
    hooks.rerender();
    try {
      const resp = await api.approveDispatchPlan(state.plan.plan_id);
      state.plan = resp.plan;
      state.dispatchNotice = `Plan ${resp.plan.plan_id} approved. Teams marked assigned: ${(resp.plan.approved_teams || []).join(", ") || "none"}.`;
      await hooks.refreshTeamsAndShelters();
    } catch (err) {
      state.dispatchError = err.message;
    } finally {
      state.dispatchBusy = false;
      hooks.rerender();
    }
  });

  container.querySelector("#reroute-btn")?.addEventListener("click", async () => {
    const shelterId = selectEl?.value;
    if (!shelterId || !state.plan) return;
    state.dispatchBusy = true;
    state.dispatchError = null;
    state.dispatchNotice = null;
    hooks.rerender();
    try {
      const resp = await api.rerouteDispatchPlan(shelterId);
      state.plan = resp.plan;
      const count = (resp.plan.changes || []).length;
      state.dispatchNotice = `Rerouted around "${shelterId}": ${count} change(s) recorded.`;
    } catch (err) {
      state.dispatchError = err.message;
    } finally {
      state.dispatchBusy = false;
      hooks.rerender();
    }
  });
}
