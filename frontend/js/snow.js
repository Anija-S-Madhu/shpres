/**
 * Shared full-screen snowfall canvas for Shpres.
 * - Fixed behind page content (z-index: 1), above deep navy background.
 * - Pointer-events disabled.
 * - Handles devicePixelRatio and viewport resize cleanly.
 * - Pauses when the tab is hidden.
 * - Respects prefers-reduced-motion with fewer, slower flakes.
 */

const CANVAS_ID = "shpres-snow-canvas";

export function initSnow() {
  if (document.getElementById(CANVAS_ID)) return;

  const canvas = document.createElement("canvas");
  canvas.id = CANVAS_ID;
  canvas.setAttribute("aria-hidden", "true");
  Object.assign(canvas.style, {
    position: "fixed",
    inset: "0",
    width: "100vw",
    height: "100vh",
    pointerEvents: "none",
    zIndex: "3",
    display: "block",
  });
  document.body.prepend(canvas);

  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  let reducedMotion = reducedMotionQuery.matches;
  let width = 0;
  let height = 0;
  let dpr = 1;
  let flakes = [];
  let rafId = null;
  let lastTime = 0;

  function makeFlake(startAnywhere = true) {
    const size = reducedMotion
      ? 2 + Math.random() * 2.2
      : 2 + Math.random() * 3.1; // 2–5 px medium snow
    const baseSpeed = reducedMotion
      ? 10 + Math.random() * 14
      : 26 + Math.random() * 44; // px / sec
    return {
      x: Math.random() * width,
      y: startAnywhere ? Math.random() * height : -size - Math.random() * 40,
      r: size * 0.5,
      speedY: baseSpeed,
      driftAmp: reducedMotion ? 8 + Math.random() * 10 : 14 + Math.random() * 26,
      driftFreq: 0.4 + Math.random() * 0.7,
      phase: Math.random() * Math.PI * 2,
      wind: reducedMotion ? 4 + Math.random() * 4 : 8 + Math.random() * 14,
      alpha: 0.35 + Math.random() * 0.5,
    };
  }

  function targetFlakeCount() {
    const area = width * height;
    const base = Math.round(area / 18000);
    const clamped = Math.max(36, Math.min(130, base));
    return reducedMotion ? Math.max(18, Math.round(clamped * 0.4)) : clamped;
  }

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = window.innerWidth;
    height = window.innerHeight;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const desired = targetFlakeCount();
    while (flakes.length < desired) {
      flakes.push(makeFlake(true));
    }
    if (flakes.length > desired) {
      flakes.length = desired;
    }
  }

  function drawFrame(now) {
    if (document.hidden) {
      rafId = null;
      return;
    }

    const dt = lastTime ? Math.min(0.05, (now - lastTime) / 1000) : 0.016;
    lastTime = now;
    const timeSec = now / 1000;

    ctx.clearRect(0, 0, width, height);

    for (let i = 0; i < flakes.length; i += 1) {
      const f = flakes[i];
      f.y += f.speedY * dt;
      const sway = Math.sin(timeSec * f.driftFreq + f.phase) * f.driftAmp * dt;
      f.x += f.wind * dt + sway;

      if (f.y - f.r > height + 8) {
        flakes[i] = makeFlake(false);
        continue;
      }
      if (f.x - f.r > width + 10) {
        f.x = -f.r;
      } else if (f.x + f.r < -10) {
        f.x = width + f.r;
      }

      ctx.beginPath();
      ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(255, 250, 240, ${f.alpha.toFixed(3)})`;
      ctx.fill();
    }

    rafId = window.requestAnimationFrame(drawFrame);
  }

  function startLoop() {
    if (rafId !== null || document.hidden) return;
    lastTime = 0;
    rafId = window.requestAnimationFrame(drawFrame);
  }

  function stopLoop() {
    if (rafId !== null) {
      window.cancelAnimationFrame(rafId);
      rafId = null;
    }
  }

  function onVisibilityChange() {
    if (document.hidden) {
      stopLoop();
    } else {
      startLoop();
    }
  }

  function onMotionChange(event) {
    reducedMotion = event.matches;
    flakes = [];
    resize();
  }

  resize();
  window.addEventListener("resize", resize, { passive: true });
  document.addEventListener("visibilitychange", onVisibilityChange);
  if (typeof reducedMotionQuery.addEventListener === "function") {
    reducedMotionQuery.addEventListener("change", onMotionChange);
  } else if (typeof reducedMotionQuery.addListener === "function") {
    reducedMotionQuery.addListener(onMotionChange);
  }

  startLoop();
}
