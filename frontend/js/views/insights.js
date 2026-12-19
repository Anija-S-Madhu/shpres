/**
 * Report Intake screen wired to POST /api/reports.
 * Default parser is deterministic rule-based (NOT AI). Displays the exact
 * extraction_method returned by the API ("rule_based" or "bedrock").
 */
import { api } from "../api.js";

const EXAMPLES = [
  "AIIMS Flyover ke neeche 10-12 log hain, 2 bachche bhi hain.",
  "ISBT ke paas 15 log sote hue mile, unmein ek bujurg aur ek divyang hain.",
  "Purani Dilli station ke bahar 18 se 22 log hain, koi bachcha nahi dikha.",
  "Several people huddled near ISBT tonight, very cold, send help quickly.",
];

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function methodChip(method) {
  if (method === "bedrock") {
    return '<span class="chip chip-info">extraction: bedrock</span>';
  }
  return '<span class="chip chip-moderate">extraction: rule-based</span>';
}

export function renderInsights(container, state, hooks) {
  const result = state.insightsResult || null;
  const busy = Boolean(state.insightsBusy);

  let resultHtml = "";
  if (result) {
    const mChip = methodChip(result.method);
    if (result.kind === "accepted") {
      const r = result.payload.report || {};
      resultHtml = `
        <section class="glass-panel insights-panel" style="border-color: rgba(127, 224, 182, 0.45);">
          <div class="section-heading">
            <h2>Parsed &amp; Accepted</h2>
            <div class="chips-wrap">${mChip}<span class="chip chip-none">persisted</span></div>
          </div>
          <div class="kv-grid">
            <div class="kv-item"><span>Location</span><strong>${escapeHtml(r.location)}</strong></div>
            <div class="kv-item"><span>Zone ID</span><strong>${escapeHtml(r.zone_id)}</strong></div>
            <div class="kv-item"><span>People range</span><strong>${escapeHtml(r.min_people)} – ${escapeHtml(r.max_people)}</strong></div>
            <div class="kv-item"><span>Children</span><strong>${String(r.children)}</strong></div>
            <div class="kv-item"><span>Elderly</span><strong>${String(r.elderly)}</strong></div>
            <div class="kv-item"><span>Disability</span><strong>${String(r.disability)}</strong></div>
          </div>
          <div style="font-size:0.78rem; color:var(--ink-muted);">
            Report ID: ${escapeHtml(r.report_id)} &middot;
            Method: ${escapeHtml(result.method === "bedrock" ? "bedrock" : "rule-based (not AI-generated)")}
          </div>
        </section>
      `;
    } else if (result.kind === "review") {
      resultHtml = `
        <section class="glass-panel insights-panel" style="border-color: rgba(245, 195, 108, 0.5);">
          <div class="section-heading">
            <h2>Needs Manual Review</h2>
            <div class="chips-wrap">${mChip}<span class="chip chip-moderate">not persisted</span></div>
          </div>
          <div class="alert-box alert-warn">
            <strong>Reason from API:</strong> ${escapeHtml(result.reason)}
          </div>
          <div style="font-size:0.8rem; color:var(--ink-muted);">
            No values were invented or silently substituted.
          </div>
        </section>
      `;
    } else {
      resultHtml = `
        <div class="alert-box alert-danger">${escapeHtml(result.reason)}</div>
      `;
    }
  }

  container.innerHTML = `
    <section class="glass-panel insights-panel">
      <div class="section-heading">
        <h2>Submit Volunteer Sighting Report</h2>
        <div class="chips-wrap">
          <span class="chip chip-moderate">extraction: rule-based</span>
          <span class="chip chip-info">POST /api/reports</span>
        </div>
      </div>
      <p style="margin:0; font-size:0.88rem; color:var(--ink-secondary); line-height:1.55;">
        Enter a Hindi-English (Hinglish) or English field message. When Bedrock is
        disabled (<code>BEDROCK_ENABLED=false</code>, default), messages are parsed
        by deterministic regex and keyword rules — not an LLM. Missing or ambiguous
        counts and unknown locations are flagged <strong>needs manual review</strong>.
      </p>

      <div class="example-chips">
        ${EXAMPLES.map(
          (ex, i) =>
            `<button type="button" class="example-chip" data-example-idx="${i}">${escapeHtml(ex)}</button>`
        ).join("")}
      </div>

      <textarea
        id="report-text-input"
        class="glass-textarea"
        placeholder="e.g. Flyover ke neeche 10-12 log hain, 2 bachche bhi hain."
      >${escapeHtml(state.insightsDraft || "")}</textarea>

      <div class="toolbar-group" style="justify-content: space-between;">
        <label style="display:inline-flex; align-items:center; gap:0.5rem; font-size:0.84rem; color:var(--ink-secondary); cursor:pointer;">
          <input type="checkbox" id="report-synthetic-check" ${state.insightsSynthetic !== false ? "checked" : ""} />
          Mark record as <strong>is_synthetic: true</strong>
        </label>
        <button type="button" class="glass-btn glass-btn-sm" id="submit-report-btn" ${busy ? "disabled" : ""}>
          ${busy ? "Parsing…" : "Submit report"}
        </button>
      </div>
    </section>

    ${resultHtml}
  `;

  const textarea = container.querySelector("#report-text-input");
  const synthCheck = container.querySelector("#report-synthetic-check");

  textarea?.addEventListener("input", () => {
    state.insightsDraft = textarea.value;
  });
  synthCheck?.addEventListener("change", () => {
    state.insightsSynthetic = synthCheck.checked;
  });

  container.querySelectorAll(".example-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const idx = Number(chip.dataset.exampleIdx);
      state.insightsDraft = EXAMPLES[idx];
      if (textarea) textarea.value = EXAMPLES[idx];
    });
  });

  container.querySelector("#submit-report-btn")?.addEventListener("click", async () => {
    const text = (textarea?.value || "").trim();
    if (!text) {
      state.insightsResult = {
        kind: "error",
        method: "rule_based",
        reason: "Please enter a volunteer report message first.",
      };
      hooks.rerender();
      return;
    }

    state.insightsDraft = text;
    state.insightsBusy = true;
    state.insightsResult = null;
    hooks.rerender();

    try {
      const resp = await api.submitReport({
        text,
        is_synthetic: Boolean(synthCheck?.checked ?? true),
      });
      state.insightsResult = {
        kind: "accepted",
        method: resp.extraction_method || "rule_based",
        payload: resp,
      };
    } catch (err) {
      if (err.status === 422 && err.payload?.needs_manual_review) {
        state.insightsResult = {
          kind: "review",
          method: err.payload.extraction_method || "rule_based",
          reason: err.payload.reason || err.message,
        };
      } else {
        state.insightsResult = {
          kind: "error",
          method: "rule_based",
          reason: err.message,
        };
      }
    } finally {
      state.insightsBusy = false;
      hooks.rerender();
    }
  });
}
