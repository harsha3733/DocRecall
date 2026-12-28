// Draws the pages that drift in the dark. Backdrop.jsx starts it and tells it what the visitor should see.

const COUNT = 62;
const TEXT_HALF = 340; // half the width of the chat column in styles.css

// spin: how fast the pages circle. dim: how far they fade. glow: how much of the light sits behind the answer.
const MOODS = {
  calm: { spin: 0.05, dim: 0, glow: 0 },
  working: { spin: 0.32, dim: 0.45, glow: 0 },
  answered: { spin: 0.03, dim: 0.8, glow: 1 },
};

const between = (low, high) => low + Math.random() * (high - low);

function newSheet(_, i) {
  return {
    angle: i * 2.4, // the golden angle, so they never line up
    distance: between(0.5, 1.25),
    size: 0.35 + Math.random() ** 2 * 1.15,
    tilt: between(-0.55, 0.55),
    turn: between(-0.75, 0.75),
    phase: between(0, 6.3),
    place: Math.random(), // where in the document it is, 0 to 1
    lines: Array.from({ length: 9 }, () => between(0.35, 0.75)),
    slot: -1, // its position in the list of lit pages, or -1
    label: "", // the page number while it is lit
    near: 0, // how close the cursor is, 0 to 1
    front: 0, // how far it has flown forward, 0 to 1
    home: [0, 0], // where it flies to
  };
}

/** Lights the given pages. One already in front stays, and a new one comes from its own side, so none crosses the text. */
function lightUp(sheets, pages) {
  for (const sheet of sheets) if (pages[sheet.slot] !== sheet.label) sheet.slot = -1;
  pages.forEach((page, slot) => {
    if (sheets.some((sheet) => sheet.slot === slot)) return;
    const [side, height] = [slot % 2 ? 1 : -1, slot < 2 ? -0.4 : 0.6];
    const gap = (sheet) => Math.hypot(Math.cos(sheet.angle) - side, Math.sin(sheet.angle) - height);
    const free = sheets.filter((sheet) => sheet.slot < 0 && sheet.front < 0.05 && sheet.size > 0.5);
    const closest = free.sort((a, b) => gap(a) - gap(b))[0];
    if (closest) Object.assign(closest, { slot, label: page });
  });
}

/** Points the canvas at one sheet: moved, scaled, tilted, and turned a little towards the cursor. */
function place(ctx, dpr, { x, y, size, tilt, turn, lean }) {
  const { cos, sin } = Math;
  ctx.setTransform(
    dpr * size * cos(turn) * cos(tilt),
    dpr * size * (cos(lean) * sin(tilt) + sin(lean) * sin(turn) * cos(tilt)),
    -dpr * size * cos(turn) * sin(tilt),
    dpr * size * (cos(lean) * cos(tilt) - sin(lean) * sin(turn) * sin(tilt)),
    dpr * x,
    dpr * y,
  );
}

function drawSheet(ctx, sheet, bright, visible, label) {
  ctx.globalAlpha = 1;
  ctx.fillStyle = `rgb(${10 + 48 * bright},${6 + 24 * bright},${20 + 110 * bright})`;
  ctx.beginPath();
  ctx.roundRect(-62, -84, 124, 168, 7);
  ctx.fill();
  ctx.globalAlpha = visible * (0.2 + 0.8 * bright);
  ctx.fillStyle = "#a47bff";
  sheet.lines.forEach((width, i) => ctx.fillRect(-46, -62 + i * 13, 92 * (i % 4 === 3 ? width * 0.7 : width + 0.25), 3.2));
  ctx.globalAlpha = visible * (0.12 + 0.88 * bright);
  ctx.fillStyle = "#fff";
  ctx.textAlign = "right";
  ctx.font = `500 ${13 + 13 * sheet.front}px "Onest Variable", sans-serif`;
  ctx.fillText(label, 47, 73);
}

export function startPages(canvas) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return { show() {}, point() {}, stop() {} };

  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const sheets = Array.from({ length: COUNT }, newSheet).sort((a, b) => a.size - b.size);
  const now = { ...MOODS.calm };
  let target = MOODS.calm;
  let pageCount = 1;
  let cursor = null; // where it is, as parts of the window
  let light = [0.6, 0.4]; // follows the cursor softly
  let time = 0;
  let last = performance.now();
  let request;

  function frame(stamp) {
    const passed = Math.min((stamp - last) / 1000, 0.05);
    last = stamp;
    if (!still) time += passed;
    const ease = (rate) => 1 - Math.exp(-passed * rate);
    const [W, H, dpr] = [canvas.clientWidth, canvas.clientHeight, Math.min(devicePixelRatio || 1, 2)];
    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
      canvas.width = Math.round(W * dpr);
      canvas.height = Math.round(H * dpr);
    }
    for (const key in now) now[key] += (target[key] - now[key]) * ease(2.2);

    // Until the cursor arrives, the light wanders by itself
    const aim = cursor ?? [0.5 + 0.32 * Math.cos(time * 0.35), 0.5 + 0.3 * Math.sin(time * 0.5)];
    light = light.map((value, i) => value + (aim[i] - value) * ease(6));
    const [lx, ly] = [light[0] * W, light[1] * H];

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.globalAlpha = 1;
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, W, H);
    // With an answer on screen the light settles behind it, and only leans towards the cursor
    const gx = lx + (W / 2 - lx) * 0.85 * now.glow;
    const gy = ly + (H * 0.42 - ly) * 0.85 * now.glow;
    const radius = 460 + 180 * now.glow;
    const halo = ctx.createRadialGradient(gx, gy, 0, gx, gy, radius);
    halo.addColorStop(0, `rgba(112,60,255,${0.3 + 0.1 * now.glow})`);
    halo.addColorStop(1, "rgba(112,60,255,0)");
    ctx.fillStyle = halo;
    ctx.fillRect(0, 0, W, H);

    const reach = Math.max(Math.hypot(W, H) / 2, 460);
    for (const sheet of sheets) {
      if (!still) sheet.angle += passed * now.spin * (0.5 + sheet.size * 0.7);
      const isLit = sheet.slot >= 0;
      sheet.front += ((isLit ? 1 : 0) - sheet.front) * ease(3);
      const { front } = sheet;

      const far = sheet.distance + Math.min(now.dim, 0.5) * 0.45; // make room for the text
      let x = W / 2 + Math.cos(sheet.angle) * reach * far * 1.08 - (light[0] - 0.5) * 90 * sheet.size;
      let y = H / 2 + Math.sin(sheet.angle) * reach * far * 0.78 - (light[1] - 0.5) * 60 * sheet.size;
      y += Math.sin(time * 0.7 + sheet.phase) * 12;
      if (isLit) {
        const side = sheet.slot % 2 ? 1 : -1;
        const gap = Math.max((W / 2 - TEXT_HALF) / 2, 30);
        sheet.home = [W / 2 + side * (W / 2 - gap), H * (sheet.slot < 2 ? 0.34 : 0.74) + Math.sin(time + sheet.phase) * 8];
      }
      x += (sheet.home[0] - x) * front;
      y += (sheet.home[1] - y) * front;

      // Pages near the cursor glow and move out of its way
      const [dx, dy] = [x - lx, y - ly];
      const away = Math.hypot(dx, dy) || 1;
      sheet.near += (Math.max(0, 1 - away / 330) - sheet.near) * ease(7);
      x += (dx / away) * sheet.near * 46 * (1 - front);
      y += (dy / away) * sheet.near * 46 * (1 - front);

      const sway = still ? 0 : Math.sin(time * 0.5 + sheet.phase) * 0.35;
      place(ctx, dpr, {
        x,
        y,
        size: sheet.size * (1 - front) + front * Math.min(1.25, W / 620),
        tilt: sheet.tilt * (1 - front) + front * (sheet.slot % 2 ? 0.07 : -0.07),
        turn: (sheet.turn + sway) * (1 - front) + (light[0] - 0.5) * 0.7,
        lean: (light[1] - 0.5) * -0.6,
      });
      const visible = (1 - now.dim * (1 - front)) * Math.min(1, 0.3 + sheet.size * 0.75);
      const beside = W / 2 - TEXT_HALF > 120; // on a narrow screen it ends up behind the text, so it stays dark enough to read over
      const bright = Math.max(sheet.near * (1 - now.dim), front * (beside ? 1 : 0.3));
      drawSheet(ctx, sheet, bright, visible, isLit ? sheet.label : 1 + Math.floor(sheet.place * pageCount));
    }
    request = requestAnimationFrame(frame);
  }
  request = requestAnimationFrame(frame);

  return {
    show(next) {
      target = MOODS[next.mood];
      pageCount = next.pageCount;
      lightUp(sheets, next.lit);
    },
    point(x, y) {
      cursor = [x / innerWidth, y / innerHeight];
    },
    stop: () => cancelAnimationFrame(request),
  };
}
