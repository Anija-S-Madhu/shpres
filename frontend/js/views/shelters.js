/**
 * Shelter Management screen wired to GET /api/shelters and POST /api/shelters/update.
 * Refusal messages from the backend are displayed verbatim (never hidden or retried).
 */
import { api } from "../api.js";

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function renderShelters(container, state, hooks) {
  const shelterList = state.shelters?.shelters || [];
  const messages = state.shelterMessages || {};

  const cardsHtml = shelterList
    .map((s) => {
      const total = Math.max(1, Number(s.total_beds || 0));
      const occ = Number(s.occupied_beds || 0);
      const free = Number(s.available_beds ?? 0);
      const pct = Math.max(0, Math.min(100, (occ / total) * 100));
      const isFull = free <= 0;
      const barColor = isFull
        ? "linear-gradient(90deg, #ff7a7a, #ff5252)"
        : pct >= 75
          ? "linear-gradient(90deg, #f5c36c, #f09550)"
          : "linear-gradient(90deg, #7fe0b6, #58bfd6)";

      const msg = messages[s.shelter_id];
      const msgHtml = msg
        ? `<div class="alert-box ${msg.type === "error" ? "alert-danger" : "alert-ok"}">${escapeHtml(msg.text)}</div>`
        : "";

      return `
        <article class="glass-panel glass-refract shelter-card" data-shelter-id="${escapeHtml(s.shelter_id)}">
          <div class="assignment-head">
            <div>
              <div class="assignment-title">${escapeHtml(s.name)}</div>
              <div style="font-size:0.74rem; color:var(--ink-muted);">
                ${escapeHtml(s.shelter_id)} &middot; ${Number(s.latitude).toFixed(4)}, ${Number(s.longitude).toFixed(4)}
              </div>
            </div>
            <span class="chip ${isFull ? "chip-severe" : "chip-none"}">
              ${isFull ? "FULL" : `${free} free`}
            </span>
          </div>

          <div class="severity-bar-wrap">
            <div class="severity-bar-label">
              <span>Occupancy: <strong>${occ} / ${s.total_beds}</strong> beds</span>
              <span>${pct.toFixed(0)}% full</span>
            </div>
            <div class="severity-track">
              <div class="severity-fill" style="width:${pct.toFixed(1)}%; background:${barColor};"></div>
            </div>
          </div>

          <div class="shelter-controls">
            <input
              type="number"
              class="glass-input"
              style="width:82px;"
              value="1"
              step="1"
              aria-label="Bed delta for ${escapeHtml(s.name)}"
              data-delta-input="${escapeHtml(s.shelter_id)}"
            />
            <button type="button" class="glass-btn glass-btn-sm" data-action="apply" data-id="${escapeHtml(s.shelter_id)}">
              Update beds
            </button>
            <button type="button" class="glass-btn glass-btn-sm" data-action="quick" data-delta="1" data-id="${escapeHtml(s.shelter_id)}">
              +1 occupy
            </button>
            <button type="button" class="glass-btn glass-btn-sm" data-action="quick" data-delta="-1" data-id="${escapeHtml(s.shelter_id)}">
              -1 release
            </button>
          </div>

          ${msgHtml}
        </article>
      `;
    })
    .join("");

  container.innerHTML = `
    <div class="section-heading">
      <h2>Shelters (${shelterList.length})</h2>
      <span>available_beds is always derived as total_beds - occupied_beds</span>
    </div>

    <div class="shelters-grid">
      ${cardsHtml || '<div class="glass-panel state-card"><p>No shelters found.</p></div>'}
    </div>
  `;

  async function applyDelta(shelterId, delta) {
    state.shelterMessages = state.shelterMessages || {};
    try {
      const resp = await api.updateShelterBeds(shelterId, delta);
      state.shelterMessages[shelterId] = {
        type: "ok",
        text: `Updated: ${resp.shelter.occupied_beds} / ${resp.shelter.total_beds} occupied (${resp.shelter.available_beds} free).`,
      };
      await hooks.refreshTeamsAndShelters();
    } catch (err) {
      // Display the backend's exact refusal message verbatim.
      state.shelterMessages[shelterId] = {
        type: "error",
        text: err.message,
      };
      hooks.rerender();
    }
  }

  container.querySelectorAll('button[data-action="apply"]').forEach((btn) => {
    btn.addEventListener("click", () => {
      const sid = btn.dataset.id;
      const input = container.querySelector(`input[data-delta-input="${sid}"]`);
      const delta = Number(input?.value);
      applyDelta(sid, Number.isInteger(delta) ? delta : input?.value);
    });
  });

  container.querySelectorAll('button[data-action="quick"]').forEach((btn) => {
    btn.addEventListener("click", () => {
      applyDelta(btn.dataset.id, Number(btn.dataset.delta));
    });
  });
}
