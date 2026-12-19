/**
 * Landing page choreography for Shpres.
 * - Uses ONE continuous <img> of hands.png revealed via CSS @property --reach mask.
 * - Dynamically aligns the clasp glow (50%, 52%) and bottom-right watermark patch
 *   (x=94.0-97.6%, y=89.4-95.7%) to the exact rendered object-fit: cover image rect
 *   so they stay locked at every viewport size (ultrawide, desktop, tablet, phone).
 */
import { initSnow } from "./snow.js";

initSnow();

const hero = document.getElementById("hero");
const stage = document.getElementById("hands-stage");
const handsImg = document.getElementById("hands-image");
const watermarkPatch = document.getElementById("watermark-patch");
const claspGlow = document.getElementById("clasp-glow");
const missingNotice = document.getElementById("asset-missing");

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const supportsAtProperty =
  typeof window.CSS !== "undefined" && typeof window.CSS.registerProperty === "function";

if (!supportsAtProperty) {
  hero.classList.add("no-at-property");
}

let revealed = false;

function triggerContactReveal() {
  if (revealed) return;
  revealed = true;
  hero.classList.add("contact");
}

function getRenderedCoverRect(imgEl, containerEl) {
  const cw = containerEl.clientWidth;
  const ch = containerEl.clientHeight;
  const nw = imgEl.naturalWidth;
  const nh = imgEl.naturalHeight;
  if (!cw || !ch || !nw || !nh) return null;

  const containerRatio = cw / ch;
  const imageRatio = nw / nh;

  let drawW;
  let drawH;
  if (containerRatio > imageRatio) {
    drawW = cw;
    drawH = cw / imageRatio;
  } else {
    drawH = ch;
    drawW = ch * imageRatio;
  }

  return {
    left: (cw - drawW) * 0.5,
    top: (ch - drawH) * 0.5,
    width: drawW,
    height: drawH,
  };
}

function syncOverlays() {
  const rect = getRenderedCoverRect(handsImg, stage);
  if (!rect) return;

  // Clasp glow anchored at exact (50%, 52%) of the natural image.
  const claspX = rect.left + rect.width * 0.5;
  const claspY = rect.top + rect.height * 0.52;
  claspGlow.style.left = `${claspX.toFixed(1)}px`;
  claspGlow.style.top = `${claspY.toFixed(1)}px`;

  // Gemini sparkle watermark measured at x=94.0-97.6%, y=89.4-95.7% of hands.png.
  // Pad generously around the star with soft radial gradient matching #031020.
  const wmLeft = rect.left + rect.width * 0.905;
  const wmTop = rect.top + rect.height * 0.845;
  const wmWidth = rect.width * 0.11;
  const wmHeight = rect.height * 0.165;
  Object.assign(watermarkPatch.style, {
    left: `${wmLeft.toFixed(1)}px`,
    top: `${wmTop.toFixed(1)}px`,
    width: `${wmWidth.toFixed(1)}px`,
    height: `${wmHeight.toFixed(1)}px`,
  });
}

function showMissingAssetNotice() {
  stage.style.display = "none";
  if (missingNotice) missingNotice.hidden = false;
  triggerContactReveal();
}

handsImg.addEventListener("load", syncOverlays);
handsImg.addEventListener("error", showMissingAssetNotice);
window.addEventListener("resize", syncOverlays, { passive: true });

if (handsImg.complete) {
  if (handsImg.naturalWidth > 0) {
    syncOverlays();
  } else {
    showMissingAssetNotice();
  }
}

if (reducedMotion) {
  triggerContactReveal();
} else {
  handsImg.addEventListener("animationend", triggerContactReveal, { once: true });
  // Safety fallback if animationend does not fire in a throttled/headless tab.
  window.setTimeout(triggerContactReveal, supportsAtProperty ? 3250 : 2450);
}
