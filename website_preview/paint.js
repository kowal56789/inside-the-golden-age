/* Layers lens and the tutorial for painting by hand.
   Everything is calculated in the browser from the four analyses in data.js:
   palette -> flat colour areas, lineart -> sketch, depth -> order of painting, attention -> finishing. */
(function(){
"use strict";
const q = (s, r = document) => r.querySelector(s), qa = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const clamp = (v, a, b) => Math.min(b, Math.max(a, v)), PAPER = [247, 241, 228];
const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)), hex = c => "#" + c.map(v => Math.round(clamp(v, 0, 255)).toString(16).padStart(2, "0")).join("");
const canvas = (w, h) => { const c = document.createElement("canvas"); c.width = w; c.height = h; return c; };
const LIN = Float32Array.from({length:256}, (_, i) => { const c = i / 255; return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4; });
function lab(r, g, b){
  r = LIN[r]; g = LIN[g]; b = LIN[b];
  const l = Math.cbrt(.4122214708*r + .5363325363*g + .0514459929*b), m = Math.cbrt(.2119034982*r + .6806995451*g + .1073969566*b), s = Math.cbrt(.0883024619*r + .2817188376*g + .6299787005*b);
  return [.2104542553*l + .793617785*m - .0040720468*s, 1.9779984951*l - 2.428592205*m + .4505937099*s, .0259040371*l + .7827717662*m - .808675766*s];
}
const dist = (a, b) => (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2;

/* ---------- image tools ---------- */
function pixels(src, W, H){
  return new Promise((ok, no) => { const im = new Image(); im.onload = () => {
    if (!W){ const m = Math.min(1, 900 / Math.max(im.naturalWidth, im.naturalHeight)); W = Math.round(im.naturalWidth * m); H = Math.round(im.naturalHeight * m); }
    const c = canvas(W, H), x = c.getContext("2d", {willReadFrequently:true}); x.drawImage(im, 0, 0, W, H);
    try { ok({W, H, im, d:x.getImageData(0, 0, W, H).data}); } catch (e) { no(new Error("Open the site with start_website.bat, so the browser can read the painting.")); }
  }; im.onerror = () => no(new Error("A picture of this painting couldn't be loaded.")); im.src = src; });
}
function blur(a, W, H, r){ // box mean, twice, close to a gaussian
  if (r < 1) return a;
  for (let n = 0; n < 2; n++){
    const t = new Float32Array(a.length), o = new Float32Array(a.length), k = 2 * r + 1;
    for (let y = 0; y < H; y++){ let s = 0; for (let x = -r; x <= r; x++) s += a[y*W + clamp(x, 0, W-1)]; for (let x = 0; x < W; x++){ t[y*W + x] = s / k; s += a[y*W + Math.min(W-1, x+r+1)] - a[y*W + Math.max(0, x-r)]; } }
    for (let x = 0; x < W; x++){ let s = 0; for (let y = -r; y <= r; y++) s += t[clamp(y, 0, H-1)*W + x]; for (let y = 0; y < H; y++){ o[y*W + x] = s / k; s += t[Math.min(H-1, y+r+1)*W + x] - t[Math.max(0, y-r)*W + x]; } }
    a = o;
  }
  return a;
}
function areas(lb, W, H, visit){ // connected areas of one label
  const seen = new Uint8Array(lb.length), st = new Int32Array(lb.length);
  for (let s = 0; s < lb.length; s++){
    if (seen[s]) continue; let head = 0, n = 0; st[n++] = s; seen[s] = 1; const v = lb[s], near = {};
    while (head < n){ const i = st[head++], x = i % W; for (const j of [x ? i-1 : -1, x < W-1 ? i+1 : -1, i-W, i+W < lb.length ? i+W : -1]){ if (j < 0) continue; if (lb[j] === v){ if (!seen[j]){ seen[j] = 1; st[n++] = j; } } else near[lb[j]] = (near[lb[j]] || 0) + 1; } }
    visit(v, st.subarray(0, n), near);
  }
}
function tidy(lb, W, H, min){ // small specks join the colour around them, which also closes thin gaps
  areas(lb, W, H, (v, cells, near) => { if (cells.length >= min) return; const k = Object.keys(near).sort((a, b) => near[b] - near[a])[0]; if (k != null) for (const i of cells) lb[i] = +k; }); return lb;
}
function contours(mask, W, H){ // marching squares, returns closed outlines
  const P = 4, w = W + 2*P, h = H + 2*P, a = new Float32Array(w*h); for (let y = 1; y < h-1; y++) for (let x = 1; x < w-1; x++) a[y*w + x] = mask[clamp(y-P, 0, H-1)*W + clamp(x-P, 0, W-1)]; // runs a little past the edge, so it stays straight
  const f = new Float32Array(w*h), iso = .5; for (let y = 1; y < h-1; y++) for (let x = 1; x < w-1; x++){ const i = y*w + x; f[i] = (a[i]*4 + (a[i-1] + a[i+1] + a[i-w] + a[i+w])*2 + a[i-w-1] + a[i-w+1] + a[i+w-1] + a[i+w+1]) / 16; }
  const next = new Int32Array(w*h*2).fill(-1), C = {1:["LT"],2:["TR"],3:["LR"],4:["RB"],5:["LT","RB"],6:["TB"],7:["LB"],8:["BL"],9:["BT"],10:["TR","BL"],11:["BR"],12:["RL"],13:["RT"],14:["TL"]};
  for (let y = 0; y < h-1; y++) for (let x = 0; x < w-1; x++){ const i = y*w + x, c = (f[i] >= iso ? 1:0) | (f[i+1] >= iso ? 2:0) | (f[i+w+1] >= iso ? 4:0) | (f[i+w] >= iso ? 8:0); if (!c || c === 15) continue; const E = {T:2*i, B:2*(i+w), L:2*i+1, R:2*(i+1)+1}; for (const s of C[c]) next[E[s[0]]] = E[s[1]]; }
  const pt = e => { const i = e >> 1, x = i % w, y = (i / w) | 0, v = e & 1, j = v ? i+w : i+1, t = (iso - f[i]) / (f[j] - f[i] || 1); return [x - P + .5 + (v ? 0 : t), y - P + .5 + (v ? t : 0)]; }, out = [];
  for (let e = 0; e < next.length; e++){ if (next[e] < 0) continue; const loop = []; let c = e; while (next[c] >= 0){ loop.push(pt(c)); const n = next[c]; next[c] = -1; c = n; } if (loop.length > 5) out.push(loop); }
  return out;
}
function simplify(p, eps){ // Ramer-Douglas-Peucker on a closed loop
  const keep = new Uint8Array(p.length), mid = p.length >> 1, st = [[0, mid], [mid, p.length]]; keep[0] = keep[mid] = 1;
  while (st.length){ const [a, b] = st.pop(), A = p[a], B = p[b % p.length], dx = B[0]-A[0], dy = B[1]-A[1], l = Math.hypot(dx, dy) || 1; let m = 0, k = -1; for (let i = a+1; i < b; i++){ const d = Math.abs((p[i][0]-A[0])*dy - (p[i][1]-A[1])*dx) / l; if (d > m){ m = d; k = i; } } if (m > eps){ keep[k] = 1; st.push([a, k], [k, b]); } }
  return p.filter((_, i) => keep[i]);
}
const f2 = v => +v.toFixed(2);
function pathOf(loops, eps = .6){ // smooth curves through the simplified outline
  return loops.map(l => { const p = simplify(l, eps), n = p.length; if (n < 3) return ""; const to = (a, b) => { const d = Math.hypot(b[0]-a[0], b[1]-a[1]) || 1, t = Math.min(.5, 3/d); return f2(a[0] + (b[0]-a[0])*t) + " " + f2(a[1] + (b[1]-a[1])*t); }; let s = "M" + to(p[0], p[1]); for (let i = 1; i <= n; i++){ const c = p[i % n]; s += `L${to(c, p[i-1])}Q${f2(c[0])} ${f2(c[1])} ${to(c, p[(i+1) % n])}`; } return s + "Z"; }).join("");
}
const areaOf = l => Math.abs(l.reduce((s, p, i) => { const r = l[(i+1) % l.length]; return s + p[0]*r[1] - r[0]*p[1]; }, 0) / 2);

/* ---------- a painting, prepared ---------- */
const cache = new Map();
function prepare(p){
  if (!cache.has(p.id)){ if (cache.size > 2) cache.delete(cache.keys().next().value); cache.set(p.id, (async () => {
    const A = await pixels(p.painting), {W, H} = A, N = W*H; A.L = new Float32Array(N); A.a = new Float32Array(N); A.b = new Float32Array(N);
    for (let i = 0; i < N; i++){ const c = lab(A.d[4*i], A.d[4*i+1], A.d[4*i+2]); A.L[i] = c[0]; A.a[i] = c[1]; A.b[i] = c[2]; }
    return A;
  })().catch(e => { cache.delete(p.id); throw e; })); }
  return cache.get(p.id);
}
/* the painting in n flat colours: okolors palette, closest colours merged, specks removed */
function flat(A, palette, n, simple){
  const {W, H} = A, N = W*H, r = Math.round(1 + simple * 1.3), L = blur(A.L, W, H, r), a = blur(A.a, W, H, r), b = blur(A.b, W, H, r); let cs = palette.map(h => ({lab:lab(...rgb(h)), hex:h, n:0}));
  const lb = new Uint8Array(N), assign = () => { cs.forEach(c => c.n = 0); for (let i = 0; i < N; i++){ let k = 0, bd = 9; for (let j = 0; j < cs.length; j++){ const c = cs[j].lab, d = (L[i]-c[0])**2 + 2*(a[i]-c[1])**2 + 2*(b[i]-c[2])**2; if (d < bd){ bd = d; k = j; } } lb[i] = k; cs[k].n++; } };
  assign();
  while (cs.length > n){ let bi = 0, bj = 1, bd = 1e9; for (let i = 0; i < cs.length; i++) for (let j = i+1; j < cs.length; j++){ const d = dist(cs[i].lab, cs[j].lab) * (cs[i].n*cs[j].n + 1) / (cs[i].n + cs[j].n + 1); if (d < bd){ bd = d; bi = i; bj = j; } } const x = cs[bi], y = cs[bj]; if (y.n > x.n){ x.lab = y.lab; x.hex = y.hex; } x.n += y.n; cs.splice(bj, 1); }
  cs.sort((x, y) => x.lab[0] - y.lab[0]); assign(); tidy(lb, W, H, Math.round(N / 60000 * (1 + simple * 5)));
  cs.forEach(c => c.n = 0); for (let i = 0; i < N; i++) cs[lb[i]].n++; return {lb, cols:cs.map(c => ({hex:c.hex, rgb:rgb(c.hex), pct:c.n / N * 100}))};
}

/* ---------- Layers lens ("shapes" in the code) ---------- */
let shape = {n:6, simple:3}, shapeNow = null;
function lensControls(){ return `<div class="shrow"><label for="sh-n">Colours</label><input id="sh-n" data-sh type="range" min="2" max="10" value="${shape.n}"><b id="sh-nv">${shape.n}</b></div><div class="shrow"><label for="sh-s">Simplify</label><input id="sh-s" data-sh type="range" min="0" max="8" value="${shape.simple}"></div><button class="clear" data-sh id="sh-svg">Download these layers (SVG)</button>`; }
async function drawShapes(p, img, hint){
  const key = p.id; hint("Finding the layers…");
  try { const A = await prepare(p); await new Promise(r => setTimeout(r, 20)); const F = flat(A, p.palette, shape.n, shape.simple); shapeNow = {p, A, F}; const c = canvas(A.W, A.H), x = c.getContext("2d"), o = x.createImageData(A.W, A.H); for (let i = 0; i < F.lb.length; i++){ const k = F.cols[F.lb[i]].rgb; o.data[4*i] = k[0]; o.data[4*i+1] = k[1]; o.data[4*i+2] = k[2]; o.data[4*i+3] = 255; } x.putImageData(o, 0, 0); drawShapes.last = key; img.src = c.toDataURL(); hint(`The painting in ${F.cols.length} flat colours. Drag across the picture to compare`); } catch (e) { hint(e.message); }
}
function wireLens(p, img, hint){
  const n = q("#sh-n"); if (!n) return; let t; const go = () => { clearTimeout(t); t = setTimeout(() => drawShapes(p, img, hint), 120); };
  n.oninput = () => { shape.n = +n.value; q("#sh-nv").textContent = n.value; go(); }; q("#sh-s").oninput = e => { shape.simple = +e.target.value; go(); };
  q("#sh-svg").onclick = () => { if (!shapeNow || shapeNow.p !== p) return; const {A, F} = shapeNow; save(new Blob([svgDoc(A.W, A.H, A.W + "px", A.H + "px", colourPaths(A, F).map((d, i) => `<path id="layer-${i+1}" fill="${F.cols[i].hex}" stroke="${F.cols[i].hex}" stroke-width=".7" fill-rule="evenodd" d="${d}"/>`).join(""))], {type:"image/svg+xml"}), slug(p.title) + "-layers.svg"); };
}
const colourPaths = (A, F) => F.cols.map((_, k) => pathOf(contours(Uint8Array.from(F.lb, v => v === k ? 1 : 0), A.W, A.H)));
const svgDoc = (w, h, W, H, inner) => `<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${w} ${h}">${inner}</svg>`;
const slug = s => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 50) || "painting";
function save(blob, name){ const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 20000); }

/* ---------- colour mixing: a starting point with six common tubes ---------- */
const TUBES = [["white", [244,243,238]], ["black", [34,32,32]], ["yellow ochre", [196,142,58]], ["burnt umber", [84,52,36]], ["red", [178,42,34]], ["blue", [38,58,128]]].map(([n, c]) => [n, c.map(v => Math.log(LIN[v]))]);
const mixes = {};
function mix(h){
  if (mixes[h]) return mixes[h]; const t = lab(...rgb(h)); let best = null; const un = v => { const c = Math.exp(v); return Math.round(255 * (c <= .0031308 ? c*12.92 : 1.055 * c ** (1/2.4) - .055)); };
  for (let i = 0; i < 6; i++) for (let j = i+1; j < 6; j++) for (let k = j+1; k < 6; k++) for (let a = 0; a <= 8; a++) for (let b = 0; a+b <= 8; b++){ const c = 8-a-b, m = [0, 1, 2].map(z => un((TUBES[i][1][z]*a + TUBES[j][1][z]*b + TUBES[k][1][z]*c) / 8)), d = dist(lab(...m), t) + [a, b, c].filter(Boolean).length * .00008; if (!best || d < best.d) best = {d, p:[[i, a], [j, b], [k, c]]}; }
  const ps = best.p.filter(x => x[1]).sort((x, y) => y[1] - x[1]); return mixes[h] = ps.length === 1 ? "Mostly " + TUBES[ps[0][0]][0] : ps.map(([i, n]) => `${n} part${n > 1 ? "s" : ""} ${TUBES[i][0]}`).join(", ");
}

/* ---------- the steps ---------- */
const NAMES = ["Sketch", "Darks", "Background", "Foreground", "Light and focus"], LAST = NAMES.length - 1;
function where(mask, W, H){ let x = 0, y = 0, n = 0; for (let i = 0; i < mask.length; i += 3) if (mask[i]){ x += i % W; y += (i / W) | 0; n++; } if (!n) return ""; x /= n*W; y /= n*H; const v = y < .42 ? "upper" : y > .58 ? "lower" : "", h = x < .42 ? "left" : x > .58 ? "right" : ""; return v && h ? `the ${v} ${h}` : v ? `the ${v} half` : h ? `the ${h} side` : "the centre"; }
const quant = (v, t) => { const s = Float32Array.from(v.filter((_, i) => i % 5 === 0)).sort(); return s[clamp(Math.floor(s.length * t), 0, s.length - 1)]; };
async function plan(p){
  const A = await prepare(p), {W, H} = A, N = W*H, [ln, dp, gz] = await Promise.all([pixels(p.lineart, W, H), pixels(p.depth, W, H), pixels(p.gaze, W, H)]);
  const F = flat(A, p.palette, 8, 3), line = Float32Array.from({length:N}, (_, i) => ln.d[4*i]), depth = blur(Float32Array.from({length:N}, (_, i) => dp.d[4*i]), W, H, 3);
  const cut = quant(depth, 2/3), zone = tidy(behind(Uint8Array.from(depth, v => v >= cut ? 0 : 1), F, W, H), W, H, Math.round(N / 250)); // 0 background, 1 foreground
  areas(zone, W, H, (v, cells) => { if (v && !cells.some(i => i > N*.62)) for (const i of cells) zone[i] = 0; }); // a near patch that floats above the ground is a misread piece of sky or wall
  const soft = blur(A.L, W, H, 5), dk = quant(soft, .3), hi = quant(soft, .9), dark = tidy(Uint8Array.from(soft, v => v <= dk ? 1 : 0), W, H, Math.round(N / 2500));
  const g0 = blur(glow(gz.d, A.d, N), W, H, 6), gq = quant(g0, .92), light = tidy(Uint8Array.from(soft, (v, i) => v >= hi || g0[i] >= gq ? 1 : 0), W, H, Math.round(N / 2500));
  const T = {p, A, W, H, N, F, line, zone, dark, light, darkCol:F.cols[0], thr:205};
  T.mask = s => s === 0 ? new Uint8Array(N).fill(1) : s === 1 ? dark : s === LAST ? light : Uint8Array.from(zone, z => z === s-2 ? 1 : 0);
  T.masks = NAMES.map((_, s) => T.mask(s)); T.where = T.masks.map((m, i) => where(i === LAST ? Uint8Array.from(g0, v => v >= gq ? 1 : 0) : m, W, H));
  T.colours = s => { if (s === 0) return []; if (s === 1) return [{k:-1, ...T.darkCol, pct:100}]; const n = F.cols.map(() => 0); let t = 0; for (let i = 0; i < N; i++) if (T.masks[s][i]){ n[F.lb[i]]++; t++; } return n.map((v, k) => ({k, ...F.cols[k], pct:v / t * 100})).filter(c => c.pct > 4).sort((a, b) => s === LAST ? b.k - a.k : b.pct - a.pct).slice(0, 5); };
  T.cols = NAMES.map((_, s) => T.colours(s)); return T;
}
/* depth maps often read the edges of a sky or wall as near. Whatever is joined to the top edge, lies above
   the far distance and has its colours, belongs to the background */
function behind(z, F, W, H){
  const low = new Int32Array(W).fill(-1), n = F.cols.length, far = new Float32Array(n), all = new Float32Array(n);
  for (let x = 0; x < W; x++){ const ys = []; for (let y = 0; y < H; y++) if (z[y*W + x] === 0) ys.push(y); if (ys.length > H*.04) low[x] = ys[Math.floor(ys.length*.9)]; }
  if (!low.some(v => v >= 0)) return z;
  const near = Int32Array.from(low, (v, x) => { for (let d = 0; d < W; d++){ if (low[x-d] >= 0) return low[x-d]; if (low[x+d] >= 0) return low[x+d]; } return 0; });
  const r = Math.round(W*.12), full = near.map((_, x) => { let m = 0; for (let k = Math.max(0, x-r); k <= Math.min(W-1, x+r); k++) m = Math.max(m, near[k]); return m; }); // even out single columns
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) if (y <= full[x]){ const i = y*W + x; all[F.lb[i]]++; if (!z[i]) far[F.lb[i]]++; }
  let top = 0; for (let x = 0; x < W; x++) if (z[2*W + x]) top++;
  const same = F.cols.map((_, k) => far[k] > all[k]*.3), labs = F.cols.map(c => lab(...c.rgb));
  if (top > W*.6) labs.forEach((c, k) => { if (labs.some((d, j) => far[j] > all[j]*.3 && dist(c, d) < .0225)) same[k] = true; }); // the whole top edge is misread: accept similar tones too
  const ok = i => ((i / W) | 0) <= full[i % W] && same[F.lb[i]], seen = new Uint8Array(z.length), st = [];
  for (let x = 0; x < W; x++) if (ok(x)){ seen[x] = 1; st.push(x); }
  while (st.length){ const i = st.pop(), x = i % W; z[i] = 0; for (const j of [x ? i-1 : -1, x < W-1 ? i+1 : -1, i-W, i+W]) if (j >= 0 && j < z.length && !seen[j] && ok(j)){ seen[j] = 1; st.push(j); } }
  return z;
}
/* attention maps show the darkened painting with a glow on top: undo the darkening, keep the glow */
function glow(g, d, N){
  const sum = (a, i) => a[4*i] + a[4*i+1] + a[4*i+2], ratios = []; for (let i = 0; i < N; i += 23) if (sum(d, i) > 90) ratios.push(sum(g, i) / sum(d, i)); ratios.sort((a, b) => a - b); const k = ratios[ratios.length >> 1] || .4;
  return Float32Array.from({length:N}, (_, i) => Math.max(0, g[4*i] - k*d[4*i]) + Math.max(0, g[4*i+1] - k*d[4*i+1]) + Math.max(0, g[4*i+2] - k*d[4*i+2]));
}
function guideFor(T, s){ // what the painting should look like at the end of this step
  const {W, H, N, F} = T, c = canvas(W, H), x = c.getContext("2d"), o = x.createImageData(W, H), D = o.data, dk = T.darkCol.rgb;
  for (let i = 0; i < N; i++){ let r = PAPER, fill = false; if (s >= 1 && T.dark[i]) r = dk.map((v, j) => v*.7 + PAPER[j]*.3); if (s >= 2 && T.zone[i] <= s-2){ r = F.cols[F.lb[i]].rgb; fill = true; } if (s === LAST && T.light[i]) r = [T.A.d[4*i], T.A.d[4*i+1], T.A.d[4*i+2]]; const l = fill ? 1 : T.line[i] < T.thr ? T.line[i] / 255 * .8 : 1; D[4*i] = r[0]*l; D[4*i+1] = r[1]*l; D[4*i+2] = r[2]*l; D[4*i+3] = 255; }
  x.putImageData(o, 0, 0); return c;
}
function lesson(T, s){
  const w = T.where[s], c = T.cols[s][0], light = T.cols[s].slice().sort((a, b) => b.k - a.k)[0];
  return [
    {h:"Draw the big lines first", b:["Start with the longest outlines: horizon, buildings, bodies. Press lightly.", "Compare distances before details. Where does each line start and stop?", "Add small lines only when the large ones sit right."], t:"Use fewer lines if the guide looks crowded."},
    {h:"Find the dark areas", b:[`Squint at the painting. The darkest third sits mainly towards ${w}.`, "Fill these areas as simple, flat shapes with one thin dark colour.", "Join neighbouring darks into one shape. Ignore what they are."], t:"This is called blocking in. It sets the light before any colour is there."},
    {h:"Paint what is far away", b:["Work from back to front, and let it dry a little before you go on.", `Begin with the largest colour here, about ${Math.round(c ? c.pct : 0)}% of the background.`, "Keep edges soft and contrasts low. Distance looks paler and calmer."], t:`The background lies mainly towards ${w}, judging by the depth map.`},
    {h:"Bring the foreground forward", b:[`Paint the nearest things, mainly towards ${w}.`, "Use the strongest contrast and the sharpest edges here.", "Follow the form with your brush: along a sleeve, across a table, down a trunk."], t:"If something doesn't stand out, darken what is behind it before you lighten it."},
    {h:"Finish with light and detail", b:[`Look where the eye goes first, mainly towards ${w}. Spend your details there.`, `Add the lightest colour${light ? ` (${light.hex})` : ""} last, in a few small touches.`, "Stop early. Leave the quiet areas simple."], t:"The marked area combines the brightest parts with the attention map."}][s];
}

/* ---------- tutorial page: something to look at while painting by hand ---------- */
let R = null, T = null, step = 0, done = [], pick = null, zoom = 1, hold = false, view, vx, guide, demo = null, token = 0;
const page = () => `<div class="crumbs"><button data-a="back">← Back to the analysis</button><span>${esc([T.p.artist, T.p.year, T.p.title, T.p.source].filter(Boolean).join(", "))}</span></div>
  <p class="pt-proto"><span class="proto">Prototype</span> This tutorial for painting by hand is a first version. Parts are still missing and will change.</p>
  <ol class="pt-steps" aria-label="Steps">${NAMES.map((n, i) => `<li><button data-s="${i}">${i+1}. ${n}</button></li>`).join("")}</ol>
  <div class="pt-layout"><div class="pt-board"><div class="pt-view"><canvas id="pt-cv" role="img"></canvas></div>
    <div class="pt-foot"><button class="clear" data-hold style="margin:0">Hold to see the painting</button>
      <span class="push"><button class="clear" data-a="zo" style="margin:0" aria-label="Zoom out">Smaller</button> · <button class="clear" data-a="zi" style="margin:0" aria-label="Zoom in">Larger</button></span></div></div>
  <div class="pt-side" id="pt-side"></div></div>`;
async function open(p){
  const me = ++token; R = q("#paint"); stopDemo(); T = null; R.innerHTML = '<p style="padding:48px 0">Preparing the tutorial from the analysis…</p>';
  let t; try { t = await plan(p); } catch (e) { if (me === token) R.innerHTML = `<p style="padding:48px 0">${esc(e.message)}</p>`; return; } if (me !== token) return;
  T = t; R.innerHTML = page(); view = q("#pt-cv"); const k = Math.min(1500 / Math.max(T.W, T.H), 1.7); view.width = Math.round(T.W * k); view.height = Math.round(T.H * k); vx = view.getContext("2d"); zoom = 1; step = 0; done = [];
  try { localStorage.setItem("lastPaint", p.id); const m = JSON.parse(localStorage.getItem("steps:" + p.id)); if (m){ step = clamp(m.step | 0, 0, LAST); done = m.done.filter(s => s <= LAST); } } catch (e) {}
  wire(); setStep(step); fitView();
}
function close(){ token++; stopDemo(); }
function remember(){ try { localStorage.setItem("steps:" + T.p.id, JSON.stringify({step, done})); } catch (e) {} }
function setStep(s){ stopDemo(); step = s; pick = null; guide = guideFor(T, s); side(); marks(); draw(); remember(); }
function marks(){ qa("[data-k]", R).forEach(b => b.setAttribute("aria-pressed", +b.dataset.k === pick)); qa(".pt-steps li", R).forEach((l, i) => { l.classList.toggle("done", done.includes(i)); i === step ? l.setAttribute("aria-current", "step") : l.removeAttribute("aria-current"); }); }
function side(){
  const l = lesson(T, step), c = T.cols[step]; view.setAttribute("aria-label", `${T.p.title} after step ${step+1}, ${NAMES[step]}`);
  q("#pt-side").innerHTML = `<h2>${l.h}</h2><ol>${l.b.map(b => `<li>${esc(b)}</li>`).join("")}</ol><p class="tip">${esc(l.t)}</p>
    ${step === 0 ? `<div class="shrow"><label for="pt-thr">Lines to draw</label><input id="pt-thr" type="range" min="90" max="245" value="${T.thr}"></div>` : `<h3>Colours for this step</h3><div class="pt-cols">${c.map(c => `<button data-k="${c.k}" aria-pressed="false"><i style="background:${c.hex}"></i><span>${c.hex}${step > 1 ? `, ${Math.max(1, Math.round(c.pct))}% of this area` : ""}<small>${esc(mix(c.hex))}</small></span></button>`).join("")}</div><p class="tip" style="margin-top:8px">Click a colour to see where it goes. The mixes are calculated starting points, so test them on scrap paper.</p>`}
    <div class="pt-btns">${step === 0 ? '<button class="b" data-a="demo">Show me how</button>' : '<button class="b" disabled>Show me how · coming soon</button>'}<button class="go" data-a="next">${step < LAST ? "Done, next step" : "Finish"}</button></div>
    <h3>Print it</h3><p class="tip">The sketch, a numbered sheet and a colour plan, to trace or keep next to you.</p><button class="b" data-a="sheets">Sheets for paper</button>`;
  const t = q("#pt-thr"); if (t) t.oninput = () => { T.thr = +t.value; stopDemo(); guide = guideFor(T, step); draw(); };
}
function fitView(){ if (!T || !view) return; const v = q(".pt-view"), w = v.clientWidth, h = Math.max(260, innerHeight - 230), k = Math.min(w / view.width, h / view.height) * zoom; view.style.width = Math.round(view.width * k) + "px"; view.style.height = Math.round(view.height * k) + "px"; v.style.placeItems = zoom > 1 ? "start" : "center"; }
function draw(){
  if (!T) return; const w = view.width, h = view.height; vx.drawImage(hold ? T.A.im : demo ? demo.c : guide, 0, 0, w, h);
  if (pick != null && !hold && !demo) vx.drawImage(veil(), 0, 0, w, h);
}
function veil(){ // fades everything except the places of the chosen colour
  const c = canvas(T.W, T.H), x = c.getContext("2d"), o = x.createImageData(T.W, T.H), m = T.masks[step];
  for (let i = 0; i < T.N; i++) if (!(m[i] && (pick < 0 || T.F.lb[i] === pick))){ o.data[4*i] = PAPER[0]; o.data[4*i+1] = PAPER[1]; o.data[4*i+2] = PAPER[2]; o.data[4*i+3] = 205; } x.putImageData(o, 0, 0); return c;
}

/* demonstration of the sketch: the longest lines first */
function stopDemo(){ if (!demo) return; cancelAnimationFrame(demo.r); demo = null; const b = q("[data-a=demo]"); if (b) b.textContent = "Show me how"; if (T) draw(); }
function showDemo(){
  if (demo) return stopDemo(); const k = view.width / T.W, c = canvas(view.width, view.height), x = c.getContext("2d"); x.fillStyle = hex(PAPER); x.fillRect(0, 0, c.width, c.height); x.scale(k, k); x.fillStyle = "#4a3a2c";
  const list = contours(Uint8Array.from(T.line, v => v < T.thr ? 1 : 0), T.W, T.H).map(l => [areaOf(l), l]).sort((a, b) => b[0] - a[0]).slice(0, 6000).map(([, l]) => new Path2D(pathOf([l], .3)));
  demo = {c, r:0, n:0, total:list.length}; q("[data-a=demo]").textContent = "Stop"; const me = demo, t0 = performance.now(), ms = matchMedia("(prefers-reduced-motion:reduce)").matches ? 1 : 7000;
  const go = t => { if (demo !== me) return; const to = Math.min(list.length, Math.ceil(list.length * Math.max(0, t - t0) / ms)); while (me.n < to) x.fill(list[me.n++]); draw(); if (me.n < list.length) me.r = requestAnimationFrame(go); else stopDemo(); }; me.r = requestAnimationFrame(go);
}

const blobOf = c => new Promise((ok, no) => c.toBlob(b => b ? ok(b) : no(new Error("picture couldn't be made")), "image/png"));
function say(t){ const e = q("#toast"); e.textContent = t; e.classList.add("on"); clearTimeout(say.t); say.t = setTimeout(() => e.classList.remove("on"), 3500); }
function dialog(html){ const d = document.createElement("dialog"); d.className = "pt-dlg"; d.innerHTML = html; document.body.appendChild(d); d.addEventListener("close", () => d.remove()); qa("[data-x]", d).forEach(b => b.onclick = () => d.close()); d.showModal(); return d; }
/* ---------- sheets for painting on real paper ---------- */
const SIZES = {A5:[148,210], A4:[210,297], A3:[297,420], A2:[420,594]};
function spots(F, W, H){ // a place for the number inside every area: the point farthest from its edge
  const D = new Float32Array(W*H).fill(1e6), lb = F.lb; for (let y = 0; y < H; y++) for (let x = 0; x < W; x++){ const i = y*W + x; if (!x || !y || x === W-1 || y === H-1 || lb[i] !== lb[i-1] || lb[i] !== lb[i+1] || lb[i] !== lb[i-W] || lb[i] !== lb[i+W]) D[i] = 0; }
  for (let i = W+1; i < W*H; i++) D[i] = Math.min(D[i], D[i-1]+1, D[i-W]+1, D[i-W-1]+1.4); for (let i = W*H-W-2; i >= 0; i--) D[i] = Math.min(D[i], D[i+1]+1, D[i+W]+1, D[i+W+1]+1.4);
  const out = []; areas(lb, W, H, (v, cells) => { let b = cells[0]; for (const i of cells) if (D[i] > D[b]) b = i; if (D[b] > 3.5) out.push({k:v, x:b % W, y:(b / W) | 0, r:D[b]}); }); return out;
}
function makeSheets(o){
  const {W, H, F, p} = T; let [w, h] = SIZES[o.size]; if (W > H) [w, h] = [h, w]; const M = 10, foot = 34, s = Math.min((w - 2*M) / W, (h - 2*M - foot) / H), x = (w - W*s) / 2, y = M, by = esc([p.artist, p.year, p.title, p.source].filter(Boolean).join(", "));
  const frame = (inner, name, extra = "") => svgDoc(w, h, w + "mm", h + "mm", `<rect width="${w}" height="${h}" fill="#fff"/><clipPath id="edge"><rect x="${f2(x)}" y="${y}" width="${f2(W*s)}" height="${f2(H*s)}"/></clipPath><g clip-path="url(#edge)"><g transform="translate(${f2(x)} ${y}) scale(${s.toFixed(5)})">${inner}</g></g><rect x="${f2(x)}" y="${y}" width="${f2(W*s)}" height="${f2(H*s)}" fill="none" stroke="#000" stroke-width=".2"/>${o.grid ? Array.from({length:3}, (_, i) => `<path d="M${f2(x + W*s*(i+1)/4)} ${y}v${f2(H*s)}M${f2(x)} ${f2(y + H*s*(i+1)/4)}h${f2(W*s)}" stroke="#3a7bd5" stroke-width=".15"/>`).join("") : ""}${extra}<g font-family="Arial,sans-serif" font-size="3" fill="#333"><text x="${M}" y="${h - 5}">${esc(name)} · ${by}</text></g>`);
  const lines = pathOf(contours(Uint8Array.from(T.line, v => v < T.thr ? 1 : 0), W, H).filter(l => areaOf(l) > 3), .35), cp = colourPaths(T.A, F), top = y + H*s + 5, cw = (w - 2*M) / 4;
  const key = F.cols.map((c, i) => { const kx = M + (i % 4)*cw, ky = top + ((i / 4) | 0)*12; return `<rect x="${f2(kx)}" y="${f2(ky)}" width="7" height="7" fill="${c.hex}" stroke="#000" stroke-width=".1"/><g font-family="Arial,sans-serif" fill="#000"><text x="${f2(kx + 8.5)}" y="${f2(ky + 3)}" font-size="3">${i+1} · ${c.hex}</text>${mix(c.hex).split(", ").map((t, j) => `<text x="${f2(kx + 8.5)}" y="${f2(ky + 5.6 + j*2.3)}" font-size="2">${esc(t)}</text>`).join("")}</g>`; }).join("");
  const fs = 2.2 / s, num = spots(F, W, H).map(t => `<text x="${t.x}" y="${f2(t.y + Math.min(fs, t.r)*.36)}" font-size="${f2(Math.min(fs, t.r*1.3))}">${t.k+1}</text>`).join("");
  const files = [["1-sketch", frame(`<path d="${lines}" fill="#000" fill-rule="evenodd"/>`, "Sketch")], ["2-paint-by-number", frame(`<g fill="none" stroke="#777" stroke-width="${f2(.15/s)}">${cp.map(d => `<path d="${d}"/>`).join("")}</g><g fill="#333" text-anchor="middle" font-family="Arial,sans-serif">${num}</g>`, "Paint by number", key)], ["3-colour-plan", frame(cp.map((d, i) => `<path d="${d}" fill="${F.cols[i].hex}" stroke="${F.cols[i].hex}" stroke-width=".8" fill-rule="evenodd"/>`).join(""), "Colour plan", key)]];
  if (o.single) F.cols.forEach((c, i) => files.push([`colour-${i+1}-${c.hex.slice(1)}`, frame(`<path d="${cp[i]}" fill="#000" fill-rule="evenodd"/>`, `Colour ${i+1} of ${F.cols.length}, ${c.hex}`)]));
  return {files, w, h};
}
async function sheetsDialog(){
  const d = dialog(`<h2>Sheets for paper</h2><p class="tip">Print or trace these to follow the tutorial with real paint: the sketch, a numbered sheet with mixes, and a colour plan.</p><div class="r"><label for="sz">Paper size</label><select id="sz">${Object.keys(SIZES).map(s => `<option ${s === "A4" ? "selected" : ""}>${s}</option>`).join("")}</select></div><div class="r"><label for="fm">File type</label><select id="fm"><option value="svg">SVG, sharp at any size</option><option value="png">PNG, 200 dpi</option></select></div><div class="r"><label for="gr">Grid to help copying</label><input type="checkbox" id="gr"></div><div class="r"><label for="sg">One extra sheet per colour, for stencils or printing blocks</label><input type="checkbox" id="sg"></div><div class="pt-btns"><button data-x>Cancel</button><button class="main" data-y>Download</button></div>`);
  q("[data-y]", d).onclick = async () => { const o = {size:q("#sz", d).value, png:q("#fm", d).value === "png", grid:q("#gr", d).checked, single:q("#sg", d).checked}, b = q("[data-y]", d); b.textContent = "Making the sheets…"; b.disabled = true; await new Promise(r => setTimeout(r, 30)); try { save(zip(await sheetFiles(o)), slug(T.p.title) + "-sheets.zip"); d.close(); } catch (e) { console.error(e); d.close(); say("The sheets couldn't be made. Try a smaller size or SVG."); } };
}
async function sheetFiles(o){ const S = makeSheets(o); if (!o.png) return S.files.map(([n, t]) => [n + ".svg", t]); const out = []; for (const [n, t] of S.files){ const im = new Image(), u = URL.createObjectURL(new Blob([t], {type:"image/svg+xml"})); await new Promise((ok, no) => { im.onload = ok; im.onerror = no; im.src = u; }); const c = canvas(Math.round(S.w / 25.4 * 200), Math.round(S.h / 25.4 * 200)); c.getContext("2d").drawImage(im, 0, 0, c.width, c.height); URL.revokeObjectURL(u); out.push([n + ".png", withDpi(new Uint8Array(await (await blobOf(c)).arrayBuffer()), 200)]); } return out; }
const CRC = Uint32Array.from({length:256}, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xEDB88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; }), crc = a => { let c = ~0; for (const b of a) c = CRC[(c ^ b) & 255] ^ (c >>> 8); return ~c >>> 0; };
function withDpi(a, dpi){ const c = new Uint8Array(21), v = new DataView(c.buffer), m = Math.round(dpi / .0254); v.setUint32(0, 9); c.set([112, 72, 89, 115], 4); v.setUint32(8, m); v.setUint32(12, m); c[16] = 1; v.setUint32(17, crc(c.subarray(4, 17))); const o = new Uint8Array(a.length + 21); o.set(a.subarray(0, 33)); o.set(c, 33); o.set(a.subarray(33), 54); return o; }
function zip(files){
  const te = new TextEncoder(), parts = [], dir = []; let off = 0;
  for (const [name, data] of files){ const n = te.encode(name), b = typeof data === "string" ? te.encode(data) : data, c = crc(b), h = new Uint8Array(30 + n.length), v = new DataView(h.buffer), e = new Uint8Array(46 + n.length), w = new DataView(e.buffer);
    v.setUint32(0, 0x04034b50, true); v.setUint16(4, 20, true); v.setUint16(6, 0x800, true); v.setUint16(12, 33, true); v.setUint32(14, c, true); v.setUint32(18, b.length, true); v.setUint32(22, b.length, true); v.setUint16(26, n.length, true); h.set(n, 30);
    w.setUint32(0, 0x02014b50, true); w.setUint16(4, 20, true); w.setUint16(6, 20, true); w.setUint16(8, 0x800, true); w.setUint16(14, 33, true); w.setUint32(16, c, true); w.setUint32(20, b.length, true); w.setUint32(24, b.length, true); w.setUint16(28, n.length, true); w.setUint32(42, off, true); e.set(n, 46); dir.push(e); parts.push(h, b); off += h.length + b.length; }
  const ds = dir.reduce((a, b) => a + b.length, 0), z = new Uint8Array(22), v = new DataView(z.buffer); v.setUint32(0, 0x06054b50, true); v.setUint16(8, dir.length, true); v.setUint16(10, dir.length, true); v.setUint32(12, ds, true); v.setUint32(16, off, true); return new Blob([...parts, ...dir, z], {type:"application/zip"});
}

/* ---------- buttons ---------- */
const ACT = {back:() => location.hash = "#/p/" + T.p.id, demo:showDemo, sheets:sheetsDialog, zi:() => { zoom = Math.min(6, zoom*1.5); fitView(); }, zo:() => { zoom = Math.max(1, zoom/1.5); fitView(); },
  next:() => { if (!done.includes(step)) done.push(step); if (step < LAST){ setStep(step+1); window.scrollTo({top:0, behavior:"smooth"}); } else { marks(); remember(); say("Finished! Put your painting next to the original and compare."); } }};
function wire(){
  R.onclick = e => { const b = e.target.closest("button"); if (!b || b.disabled) return; const d = b.dataset; if (d.a) ACT[d.a](); else if (d.s) setStep(+d.s); else if (d.k != null){ pick = pick === +d.k ? null : +d.k; marks(); draw(); } };
  const h = q("[data-hold]", R), off = () => { if (hold){ hold = false; draw(); } }; h.onpointerdown = () => { hold = true; draw(); }; h.onpointerup = h.onpointerleave = h.onpointercancel = off; h.onkeydown = e => { if (e.key === " " || e.key === "Enter"){ e.preventDefault(); hold = true; draw(); } }; h.onkeyup = h.onblur = off;
}
addEventListener("resize", () => { if (R && !R.hidden) fitView(); });

window.Paint = {open, close, lensControls, drawShapes, wireLens, _test:{sheetFiles, plan, get T(){ return T; }, get demo(){ return demo; }}};
})();
