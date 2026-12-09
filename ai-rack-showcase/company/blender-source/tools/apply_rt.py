#!/usr/bin/env python3
"""apply_rt.py: patch a company research page so its scroll-driven hero is drawn in real time (Three.js, WebGL2)
instead of from the image sequence. The image sequence stays on the page as the fallback, and the page says why.

Usage (edits the page in place; Python 3 standard library only):
    python3 -I apply_rt.py <co>/index.html            apply (idempotent: re-applying replaces an older patch)
    python3 -I apply_rt.py <co>/index.html --check    list the patch points found and whether the page's file:// bundles
                                                      (<co>/rt/file-bundle.js, shared/rt/file-bundle.js) are fresh and
                                                      complete; changes nothing; exits 1 when anything is NO or a
                                                      bundle is not fresh (so it can gate an install or a zip)
    python3 -I apply_rt.py <co>/index.html --remove   take the patch out again (gives back the unpatched page)

The page needs the shared hero script (SEQ, tick(), draw(), loadFrames(), #seqCanvas, #top, .stage-note), its own rt/
folder (scene.glb, bake.bin, bake.json, scene.js, ...) and the shared player in ../shared/rt/ (rt-player.js,
rt-graph.js, AgX LUTs). For readers who open the site from disk (file://) both rt/ folders also need file-bundle.js
(make_file_bundle.py, next to this file; run it again after every change in an rt/ folder).

What the patch adds (every piece is marked "rt-hero"):
  - <head>: an importmap for three@0.170.0 on cdn.jsdelivr.net, unless the page already has one.
  - tick(): window.rtHero.draw(f) with the float frame (quantised to 1/512 frame); while it returns false the
    page's draw() paints the image frame exactly as before.
  - loadFrames(): the in-between frames are held while the player runs, and while it starts (for at most 2 s; a
    reader still on the first screen keeps them held until the first scroll), and released (window.rtRelease, frames
    within 12 of the reader's frame first) when it gives up, meets a shot it has not compiled yet or reports that it
    is struggling (onStruggle: the quality guard at its lowest level and still slow); window.rtHeroFallback redraws
    the 2D canvas. Frames requested while the player is still starting get fetchPriority 'high' (the player fetches
    its rt files with priority 'low'). The page's reduced mode (const REDUCED) becomes `let`, off for ?rt=force or the
    reader's 「改用即時 3D」 (window.rtUnreduce, which also queues the in-between frames again: window.rtRequeue).
  - A module script before </body>: starts when the hero is within one screen of the viewport, loads three.js and
    the addons the player uses from the CDN (a failure there is reported as the CDN's), adds <canvas id="rtCanvas">
    after #seqCanvas, and shows one of the two canvases per frame (the image canvas is hidden only once the real-time
    canvas has faded in). A scene file that stops sending data for 20 s, or a module with no answer in 30 s, ends the
    start with a reason (the downloads are stopped). Opened from disk
    (location.protocol 'file:', and only then) it loads ../shared/rt/file-bundle.js and rt/file-bundle.js with classic
    <script> tags, answers the player's fetch() of the bundled files from them (DecompressionStream; for as long as the
    player runs, which fetches the shots' baked images rt/lm/ whenever it loads them) and imports rt-graph.js,
    rt-player.js and scene.js from blob: URLs (import.meta.url replaced by each file's own file:// URL).
  - A notice by the hero's .stage-note caption (role="status"), always one line: "即時 3D" while the player draws, or
    "主視覺未使用即時 3D：<reason>" when the image sequence draws (shortened to fit, never wrapped), with a "詳細"
    panel (status, reason, detail, what to do, code, protocol, browser, GPU, WebGL2, limits; it opens on the side
    with more room) and "複製診斷資訊" (adds the page, the time and the raw technical detail); reduced motion and
    Save-Data also offer "改用即時 3D", a too-slow device "再試即時 3D". Desktop: under the caption, or above the
    stage when a short window has no room below it; portrait: right above the caption (the frame's empty lower
    band); landscape: under the frame. One console.info('[rt-hero] ...', code, detail) line on a fallback.
Reason codes (window.rtHero.reason = {code, detail, short?, zh?}): file-blocked, file-damaged, no-decompress,
forced-off, reduced-motion, save-data, old-browser, no-webgl2, no-float-buffer, limits, cdn, module, download,
size-mismatch, compile, gl-error, context-lost, slow, init. URL switches: ?rt=off (image sequence), ?rt=force
(ignore reduced motion and Save-Data), ?rt=info (the 詳細 panel open).
Captions, #stepList, SEQ timing, theme, print, nav and citations are untouched.
"""
import importlib.util
import os
import re
import sys

TAG = 'rt-hero'
IMPORTMAP = ('<script type="importmap" data-rt-hero>{"imports":{"three":"https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.min.js",'
             '"three/addons/":"https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/"}}</script>')

MODULE = r'''<!-- rt-hero:start -->
<script type="module">
/* rt-hero patch v7 */
/* 主視覺即時運算（rt-hero）：Three.js 依捲動位置即時畫出製程動畫（任何小數張數都連續），共用程式在 ../shared/rt/，
   本頁的場景（幾何、逐張烘焙的動作與材質數值）在 rt/。讀者捲到主視覺附近才開始下載與編譯；各段場景編譯好之前由原本的
   連續圖（canvas 2D）畫。用不了即時 3D 時（減少動態效果、省流量、瀏覽器太舊、沒有 WebGL2、顯示卡規格、three.js 或場景檔
   載不到或逾時、著色器編譯失敗、繪製太慢……），一樣由連續圖畫，圖說旁說明原因（「詳細」可看診斷資訊）。
   從磁碟直接開啟（file://）時，瀏覽器不准讀本機的模組與檔案：改由 rt/file-bundle.js 與 ../shared/rt/file-bundle.js
   （make_file_bundle.py 產生）供應同樣的檔案。網址加 ?rt=off 一律用連續圖、?rt=force 忽略減少動態與省流量、?rt=info 展開詳細。 */
const FILE = location.protocol === 'file:';
const SW = new Set(new URLSearchParams(location.search).getAll('rt').join(',').toLowerCase().split(',').map((x) => x.trim()).filter(Boolean));
const store = {     // the reader's 「改用即時 3D」 choice (per site, this browser)
  get() { try { return localStorage.getItem('rt-hero'); } catch (e) { return null; } },
  set(v) { try { if (v) localStorage.setItem('rt-hero', v); else localStorage.removeItem('rt-hero'); } catch (e) { /* storage blocked */ } },
};
// the device limits the pages are built for: every page's shader programs fit the WebGL2 minimums (measured: at most
// 132 fragment / 31 vertex uniform vectors, 13 varyings, 5 texture units); a device below them cannot run them
const NEED = { MAX_VERTEX_UNIFORM_VECTORS: 256, MAX_FRAGMENT_UNIFORM_VECTORS: 224, MAX_VARYING_VECTORS: 15, MAX_TEXTURE_IMAGE_UNITS: 16 };
// downloads that stop: no data for STALL ms on a scene file, or a module with no answer in IMPORT_LIMIT ms
const STALL = 20000, IMPORT_LIMIT = 30000;
// code: [reason (the notice line), full reason (詳細), what the reader can do, short reason (a narrow notice)]
const WHY = {
  'file-blocked': ['找不到本機用的場景包', '以本機檔案開啟（file://），但找不到本機用的場景包（file-bundle.js）', '用完整解壓的網站資料夾開啟，或改用網址開啟。', '找不到場景包'],
  'file-damaged': ['本機場景包不完整或損壞', '以本機檔案開啟，但本機用的場景包（file-bundle.js）不完整或損壞，可能是解壓或複製沒有完成', '重新完整解壓整個網站資料夾後再開啟，或改用網址開啟。', '場景包損壞'],
  'no-decompress': ['瀏覽器無法解開本機場景包', '以本機檔案開啟，但瀏覽器沒有 DecompressionStream，解不開本機用的場景包', '更新瀏覽器，或改用網址開啟。', '無法解開場景包'],
  'forced-off': ['網址指定了 ?rt=off', '網址加了 ?rt=off，指定使用連續圖', '拿掉網址裡的 ?rt=off。', '網址指定 ?rt=off'],
  'reduced-motion': ['系統設定了減少動態效果', '作業系統或瀏覽器設定了減少動態效果（prefers-reduced-motion）', '想看即時 3D，可按「改用即時 3D」。', '減少動態效果'],
  'save-data': ['瀏覽器開啟了省流量模式', '瀏覽器開啟了省流量模式（Save-Data），不下載 3D 場景檔', '想看即時 3D，可按「改用即時 3D」。', '省流量模式'],
  'old-browser': ['瀏覽器版本太舊', '瀏覽器版本太舊，不支援 import map（載入 three.js 需要）', '更新瀏覽器（Chrome、Edge 89、Safari 16.4、Firefox 108 以上）。', '瀏覽器太舊'],
  'no-webgl2': ['瀏覽器沒有 WebGL2', '瀏覽器沒有 WebGL2：可能關閉了硬體加速，或顯示卡在瀏覽器的封鎖清單上', '打開瀏覽器設定裡的硬體加速，或更新瀏覽器與顯示卡驅動程式。', '沒有 WebGL2'],
  'no-float-buffer': ['顯示卡不支援浮點顏色緩衝', '顯示卡不支援浮點顏色緩衝（EXT_color_buffer_float／half_float）', '更新瀏覽器與顯示卡驅動程式，或換一台裝置。', '不支援浮點緩衝'],
  limits: ['顯示卡規格不足', '顯示卡規格不足，低於 WebGL2 的最低規格', '換一台裝置，或更新瀏覽器。', '顯示卡規格不足'],
  cdn: ['連不上 three.js 的 CDN', '連不上 three.js 的 CDN（cdn.jsdelivr.net），或下載中斷', '檢查網路與廣告／內容封鎖設定，稍後重新整理。', '連不上 CDN'],
  module: ['即時運算程式載入失敗', '即時運算程式（本站的 rt-player.js 等）載入失敗或逾時', '重新整理；仍失敗時，網站檔案可能不完整。', '程式載入失敗'],
  download: ['3D 場景檔下載失敗', '3D 場景檔下載失敗或中斷', '檢查網路後重新整理；仍失敗時，網站檔案可能不完整。', '場景檔下載失敗'],
  'size-mismatch': ['3D 場景檔不完整', '3D 場景檔不完整或損壞（大小或內容和場景描述不符）', '清除快取後重新整理；仍失敗時，網站檔案可能不完整。', '場景檔不完整'],
  compile: ['顯示卡無法編譯著色器', '顯示卡無法編譯著色器', '更新瀏覽器與顯示卡驅動程式。', '著色器編譯失敗'],
  'gl-error': ['顯示卡繪圖出錯', '顯示卡繪圖時回報 WebGL 錯誤', '重新整理；更新瀏覽器與顯示卡驅動程式。', '繪圖出錯'],
  'context-lost': ['顯示卡中斷了 WebGL', '顯示卡中斷了 WebGL（可能是顯示記憶體不足，或驅動程式重新啟動）', '關掉其他分頁後重新整理。', 'WebGL 中斷'],
  slow: ['裝置繪製太慢', '裝置繪製太慢：即時 3D 降低畫質後仍跟不上捲動，改播預先算好的連續圖（同一段製程動畫）', '關掉其他分頁或程式後，按「再試即時 3D」。', '繪製太慢'],
  init: ['即時 3D 初始化失敗', '即時 3D 初始化失敗（原因不在上列各項）', '重新整理；仍失敗時，請把「複製診斷資訊」的內容交給網站維護者。', '初始化失敗'],
};
const STAGE = { webgl2: 'no-webgl2', float: 'no-float-buffer', file: 'file-blocked', 'file-damaged': 'file-damaged', download: 'download', size: 'size-mismatch', module: 'module',
  compile: 'compile', limits: 'limits', 'gl-error': 'gl-error', slow: 'slow', context: 'context-lost', init: 'init' };
const LIMIT_ZH = { MAX_VERTEX_UNIFORM_VECTORS: '頂點著色器 uniform 向量', MAX_FRAGMENT_UNIFORM_VECTORS: '片段著色器 uniform 向量', MAX_VARYING_VECTORS: 'varying 向量', MAX_TEXTURE_IMAGE_UNITS: '材質單元' };
const hero = window.rtHero = {
  ok: false, pending: true, live: false, t0: 0, needFrames: false, player: null, lastQuality: null,
  state: 'idle', reason: null, file: FILE,
  // the player's adaptive quality step (tests, debugging; after a give-up: the last one seen)
  get quality() { return this.player ? this.player.quality : this.lastQuality; },
  // the page's in-between frames wait while the player runs, and for at most 2 s while it starts
  hold() { return (this.ok && !this.needFrames) || (this.pending && (!this.t0 || performance.now() - this.t0 < 2000)); },
  draw() { return false; },
};
const seqCanvas = document.getElementById('seqCanvas');
const fileName = (u) => { try { return decodeURIComponent(String(u).replace(/[?#].*$/, '').replace(/^.*\//, '')); } catch (e) { return String(u); } };
let canvas = null, xfade = 0;
// the image canvas is hidden only once the real-time canvas has really faded in (its opacity transition ended, or it
// reads fully opaque): a long first real-time frame must not leave both canvases see-through
const seqOff = () => {
  if (!hero.live || !seqCanvas || !canvas) return true;
  if (parseFloat(getComputedStyle(canvas).opacity) < 0.99) return false;
  seqCanvas.style.visibility = 'hidden';
  return true;
};
const show = (live) => {
  if (hero.live === live || !canvas) return;
  hero.live = live; clearTimeout(xfade); canvas.style.visibility = live ? '' : 'hidden';
  if (!live) { if (seqCanvas) seqCanvas.style.visibility = ''; return; }
  const c = canvas;
  if (!hero.faded) {
    // the first real-time frame fades in over the image it replaces (the page's .4 s canvas fade), not a hard swap
    hero.faded = true;
    c.style.transition = 'none'; c.style.opacity = '0'; void c.offsetWidth;
    c.style.transition = ''; c.style.opacity = '';
    const end = (e) => { if (e.propertyName !== 'opacity') return; c.removeEventListener('transitionend', end); seqOff(); };
    c.addEventListener('transitionend', end);
  }
  // and checked again after the fade's own time, counted from the next painted frames (not from this task, which may
  // be a long first draw)
  const arm = () => requestAnimationFrame(() => requestAnimationFrame(() => { xfade = setTimeout(() => { if (hero.live && canvas === c && !seqOff()) arm(); }, 450); }));
  if (!seqOff()) arm();
};

// ---- the device (WebGL2 context probe; before any download, and for the 詳細 panel)
let dev = null;
function probe() {
  if (dev) return dev;
  dev = { webgl2: !!window.WebGL2RenderingContext, ctx: false, gpu: '', float: false, limits: {}, samples: null };
  if (!dev.webgl2) return dev;
  let gl = null;
  try { gl = document.createElement('canvas').getContext('webgl2'); } catch (e) { gl = null; }
  if (!gl) return dev;
  dev.ctx = true;
  try {
    dev.gpu = String(gl.getParameter(gl.RENDERER) || '');
    // Chrome / Safari: the real name behind the debug extension (Firefox gives it in RENDERER and warns on the extension)
    if (!/Firefox\//.test(navigator.userAgent || '')) { const x = gl.getExtension('WEBGL_debug_renderer_info'); if (x) dev.gpu = String(gl.getParameter(x.UNMASKED_RENDERER_WEBGL) || dev.gpu); }
  } catch (e) { /* no name */ }
  dev.float = !!(gl.getExtension('EXT_color_buffer_half_float') || gl.getExtension('EXT_color_buffer_float'));
  for (const k of [...Object.keys(NEED), 'MAX_SAMPLES']) { try { dev.limits[k] = gl.getParameter(gl[k]); } catch (e) { dev.limits[k] = null; } }
  if (dev.float) { try { const a = gl.getInternalformatParameter(gl.RENDERBUFFER, gl.RGBA16F, gl.SAMPLES); dev.samples = a && a.length ? Math.max(...a) : 0; } catch (e) { dev.samples = null; } }
  const lose = gl.getExtension('WEBGL_lose_context'); if (lose) lose.loseContext();
  return dev;
}
// what this device lacks for the player: [code, detail, short, zh] or null
function lacks() {
  // three.js is loaded through the page's import map (Chrome 89, Safari 16.4, Firefox 108)
  if (typeof HTMLScriptElement !== 'undefined' && HTMLScriptElement.supports && !HTMLScriptElement.supports('importmap')) return ['old-browser', "HTMLScriptElement.supports('importmap') is false", '', '不支援 import map'];
  const d = probe();
  if (!d.webgl2) return ['no-webgl2', 'WebGL2RenderingContext missing (the browser has no WebGL2)', '', '瀏覽器沒有 WebGL2 介面'];
  if (!d.ctx) return ['no-webgl2', "getContext('webgl2') returned null (WebGL2 disabled or blocklisted)", '', '有 WebGL2 介面，但建立不了（停用或封鎖）'];
  if (!d.float) return ['no-float-buffer', 'EXT_color_buffer_half_float and EXT_color_buffer_float missing', '', '沒有 EXT_color_buffer_half_float 與 EXT_color_buffer_float'];
  for (const [k, need] of Object.entries(NEED)) {
    if (!(d.limits[k] >= need)) return ['limits', `${k} ${d.limits[k]}: below the WebGL2 minimum ${need} the page's shaders are built for`, `${LIMIT_ZH[k]}只有 ${d.limits[k]}，WebGL2 至少 ${need}`, `${LIMIT_ZH[k]}只有 ${d.limits[k]}，低於 WebGL2 最低規格 ${need}`];
  }
  return null;
}

// ---- the notice by the stage's .stage-note caption (muted small text in the caption's own type), on one line
const cap = document.querySelector('#stage .stage-note') || document.querySelector('.stage-note');
const stageEl = cap && cap.parentElement;
let ui = null, slowNote = 0;
const CSS = `
.rt-note { position: absolute; left: 0; right: 0; top: 100%; padding-top: .15rem; font: inherit; color: var(--muted); line-height: 1.5;
  display: flex; justify-content: center; align-items: baseline; white-space: nowrap; }
.rt-note[hidden], .rt-more[hidden] { display: none; }
.rt-note-t { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.rt-note-m { position: absolute; left: 0; top: 0; visibility: hidden; white-space: nowrap; pointer-events: none; }
.rt-note-b { flex: none; font: inherit; color: inherit; background: none; border: 0; border-bottom: 1px dotted currentColor; border-radius: 0; padding: 0; margin: 0 0 0 .55em; cursor: pointer; line-height: 1.3; }
.rt-note-b:hover, .rt-note-b:focus-visible { color: var(--ink); }
.rt-note-b:focus-visible { outline: 2px solid var(--cyan, currentColor); outline-offset: 2px; }
.rt-note.rt-up { top: auto; bottom: calc(100% + var(--rt-up, 0px)); padding: 0; }   /* a short desktop window: above the stage */
.rt-more { position: absolute; z-index: 6; left: 50%; bottom: calc(100% + .35rem); transform: translateX(-50%); width: min(33rem, calc(100vw - 32px)); max-height: min(24rem, 50vh); overflow: auto;
  white-space: normal; text-align: left; font-size: .76rem; line-height: 1.55; color: var(--ink-2); background: var(--panel); border: 1px solid var(--edge-2); border-radius: 8px; padding: .65rem .8rem .7rem; box-shadow: 0 6px 22px rgb(0 0 0 / .18); }
.rt-more dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: .15rem .7rem; margin: 0; }
.rt-more dt { color: var(--muted); white-space: nowrap; }
.rt-more dd { margin: 0; overflow-wrap: anywhere; }
.rt-more .rt-mono { font-family: var(--mono, ui-monospace, monospace); font-size: .95em; }
.rt-more-row { display: flex; flex-wrap: wrap; gap: .4rem .9rem; align-items: center; margin: 0 0 .55rem; }
.rt-more .rt-note-b { margin: 0; color: var(--ink-2); }
.rt-more textarea { display: block; width: 100%; height: 7.5rem; margin: 0 0 .55rem; font: .72rem/1.45 var(--mono, ui-monospace, monospace); color: var(--ink-2); background: var(--bg-2, transparent); border: 1px solid var(--edge); border-radius: 6px; padding: .4rem; resize: vertical; }
@media screen and (max-aspect-ratio: 7/8), screen and (max-width: 760px) {
  .rt-note, .rt-note.rt-up { top: auto; bottom: 100%; padding: 0 0 .1rem; }      /* portrait: the caption sits inside the frame's empty lower band: the notice right above it */
}
@media screen and (min-aspect-ratio: 1/1) and (max-height: 600px) {
  .rt-note, .rt-note.rt-up { top: calc(100% + .1rem + 2px); bottom: auto; padding: 0; }   /* landscape: the caption is inside the frame; the notice below the frame */
}
@media print { .rt-note { display: none !important; } }
`;
function noteUI() {
  if (ui || !cap) return ui;
  const st = document.createElement('style'); st.setAttribute('data-rt-hero', ''); st.textContent = CSS; document.head.append(st);
  const box = document.createElement('span');
  box.className = 'rt-note'; box.hidden = true;
  box.innerHTML = '<span class="rt-note-t" role="status" aria-live="polite"></span>'
    + '<button type="button" class="rt-note-b" data-k="more" aria-expanded="false" aria-controls="rtMore">詳細</button>'
    + '<button type="button" class="rt-note-b" data-k="go" hidden>改用即時 3D</button>'
    + '<span class="rt-note-m" aria-hidden="true"></span>'
    + '<span class="rt-more" id="rtMore" role="group" aria-label="即時 3D 診斷資訊" hidden></span>';
  cap.append(box);
  ui = { box, t: box.querySelector('.rt-note-t'), m: box.querySelector('.rt-note-m'), more: box.querySelector('[data-k="more"]'), go: box.querySelector('[data-k="go"]'), panel: box.querySelector('.rt-more'), lines: [] };
  ui.more.addEventListener('click', () => panel(ui.panel.hidden));
  ui.go.addEventListener('click', retry);
  box.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !ui.panel.hidden) { panel(false); ui.more.focus(); } });
  // the line is fitted again whenever the stage's size changes (rotation, a resized window)
  if ('ResizeObserver' in window) {
    const ro = new ResizeObserver(() => { fit(); place(); });
    ro.observe(stageEl || cap);
    const pin = cap.closest('.seq-sticky'); if (pin) ro.observe(pin);      // a window only taller or shorter: the stage keeps its size
  }
  return ui;
}
// one line: the longest of ui.lines that fits beside the buttons (the specifics in brackets, then the reason alone,
// then a short form); the shortest is cut with an ellipsis (the full reason is in 詳細)
function fit() {
  if (!ui || ui.box.hidden || !ui.lines.length) return;
  const room = ui.box.clientWidth - [ui.more, ui.go].reduce((a, b) => a + (b.hidden ? 0 : b.offsetWidth + 9), 0) - 2;
  let pick = ui.lines[ui.lines.length - 1];
  for (const t of ui.lines) { ui.m.textContent = t; if (ui.m.offsetWidth <= room) { pick = t; break; } }
  ui.m.textContent = '';
  if (ui.t.textContent !== pick) ui.t.textContent = pick;
  spot();
}
// where the notice goes on a desktop layout (the caption below the stage): under the caption when it fits above the
// window's lower edge and the 「跳過動畫」 link, else in the band above the stage (outside the frame)
function spot() {
  if (!ui || ui.box.hidden || !stageEl) return;
  const box = ui.box;
  box.classList.remove('rt-up');
  const st = stageEl.getBoundingClientRect(), cr = cap.getBoundingClientRect();
  if (cr.top < st.bottom - 1) return;                 // portrait / landscape layouts: their CSS places it
  const pin = cap.closest('.seq-sticky'), pr = pin ? pin.getBoundingClientRect() : { top: 0, bottom: innerHeight };
  const sk = document.querySelector('.seq-skip'), kr = sk && sk.offsetWidth > 2 ? sk.getBoundingClientRect() : null;
  const h = box.offsetHeight || 18;
  let floor = pr.bottom - 2;
  // (the link under the stage: the notice must not share its row)
  if (kr && kr.left < st.right && kr.right > st.left && kr.bottom > cr.top) floor = Math.min(floor, kr.top - 4);
  if (cr.bottom + h <= floor) return;
  // above the stage: its lower edge 3 px above the frame, never under the header (then into the frame's faded top edge)
  const edge = Math.max(st.top - 3, pr.top + 2 + h);
  box.classList.add('rt-up');
  box.style.setProperty('--rt-up', `${Math.round(cr.top - edge)}px`);
}
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
function facts() {
  const d = probe(), r = hero.reason, q = hero.quality, w = r && WHY[r.code];
  const L = d.limits, lim = Object.keys(L).filter((k) => L[k] !== null && L[k] !== undefined).map((k) => `${k} ${L[k]}`).join(' · ');
  const P = hero.player || hero.lastPlayer;
  return [
    ['狀態', hero.state === 'running' ? '即時 3D 繪製中' : hero.state === 'fallback' ? '未使用即時 3D（連續圖）' : hero.state === 'starting' ? '即時 3D 載入中' : '尚未開始'],
    ...(r ? [['原因', w ? w[1] : r.code], ...(r.zh || r.short ? [['細節', r.zh || r.short]] : []), ...(w ? [['可以怎麼做', w[2]]] : []), ['代碼', r.code, 1]] : []),
    ...(q && hero.state === 'running' ? [['畫質', `${P && P.tier === 'low' ? '手機' : '桌機'}檔，${q.step === 0 ? '起始畫質' : q.step < 0 ? `降低 ${-q.step} 級` : `提高 ${q.step} 級`} · 密度 ${q.density} · MSAA ${q.samples}`]] : []),
    ['開啟方式', location.protocol + (FILE ? '（本機檔案，用場景包）' : ''), 1],
    ['瀏覽器', navigator.userAgent, 1],
    ['顯示卡', d.gpu || '（瀏覽器未提供）', 1],
    ['WebGL2', !d.webgl2 ? '沒有' : d.ctx ? '有' : '有介面，但無法建立'],
    ['浮點顏色緩衝', d.ctx ? (d.float ? '有' : '沒有') : '—'],
    ['主要限制', (lim || '—') + (d.samples !== null ? ` · RGBA16F MSAA ${d.samples}` : '') + (P && P.device ? ` · 使用 MSAA ${P.device.maxSamples}` : ''), 1],
  ];
}
// the copied diagnostics: the panel's rows, the raw technical detail, which page (a local path only from the site's
// own folders on) and when
const pageOf = () => (FILE ? '…/' + location.pathname.split('/').filter(Boolean).slice(-3).map(fileName).join('/') : location.origin + location.pathname);
const factsText = () => ['rt-hero v6', `頁面：${pageOf()}`, `時間：${new Date().toISOString()}`, ...facts().map(([k, v]) => `${k}：${v}`),
  ...(hero.reason && hero.reason.detail ? [`技術細節：${hero.reason.detail}`] : [])].join('\n');
function panel(open) {
  if (!ui) return;
  ui.panel.hidden = !open; ui.more.setAttribute('aria-expanded', String(open));
  removeEventListener('resize', place); removeEventListener('scroll', place);
  if (!open) return;
  addEventListener('resize', place, { passive: true }); addEventListener('scroll', place, { passive: true });
  const forced = store.get() === 'force';
  // the actions first (on a small phone the panel is scrolled; 複製診斷資訊 stays in reach)
  ui.panel.innerHTML = '<span class="rt-more-row"><button type="button" class="rt-note-b" data-k="copy">複製診斷資訊</button>'
    + (forced ? '<button type="button" class="rt-note-b" data-k="unforce">恢復依系統設定</button>' : '') + '<span class="rt-copied" aria-live="polite"></span></span>'
    + '<dl>' + facts().map(([k, v, mono]) => `<dt>${esc(k)}</dt><dd${mono ? ' class="rt-mono"' : ''}>${esc(v)}</dd>`).join('') + '</dl>';
  const said = ui.panel.querySelector('.rt-copied');
  ui.panel.querySelector('[data-k="copy"]').addEventListener('click', async () => {
    const text = factsText();
    try { await navigator.clipboard.writeText(text); said.textContent = '已複製'; return; } catch (e) { /* no clipboard access: select the text instead */ }
    let ta = ui.panel.querySelector('textarea');
    if (!ta) { ta = document.createElement('textarea'); ta.readOnly = true; ta.setAttribute('aria-label', '診斷資訊'); ui.panel.querySelector('.rt-more-row').after(ta); }
    ta.value = text; ta.focus(); ta.select();
    said.textContent = '請按 Ctrl+C（⌘C）複製選取的文字';
  });
  place();
  const un = ui.panel.querySelector('[data-k="unforce"]');
  if (un) un.addEventListener('click', () => { store.set(null); said.textContent = '已恢復；下次開啟頁面時依系統設定'; un.remove(); });
}
// the panel opens on the side of the notice with more room (above unless that is cramped), at most as tall as that
// room (between the sticky header, or the 「跳過動畫」 link above it, and the window's edge), and is moved sideways to
// stay 16 px inside the window
function place() {
  if (!ui || ui.panel.hidden) return;
  const P = ui.panel;
  P.style.transform = ''; P.style.top = ''; P.style.bottom = ''; P.style.maxHeight = '';
  let r = P.getBoundingClientRect();
  const W = document.documentElement.clientWidth;
  const dx = r.right > W - 16 ? W - 16 - r.right : r.left < 16 ? 16 - r.left : 0;
  if (dx) { P.style.transform = `translateX(calc(-50% + ${Math.round(dx)}px))`; r = P.getBoundingClientRect(); }
  const n = ui.box.getBoundingClientRect(), hd = document.querySelector('.header');
  let ceil = (hd ? Math.max(0, hd.getBoundingClientRect().bottom) : 0) + 8;
  const sk = document.querySelector('.seq-skip'), kr = sk && sk.offsetWidth > 2 ? sk.getBoundingClientRect() : null;
  if (kr && kr.bottom <= n.top && kr.right > r.left && kr.left < r.right) ceil = Math.max(ceil, kr.bottom + 4);
  const above = n.top - 6 - ceil, below = innerHeight - 8 - (n.bottom + 6);
  const want = Math.min(384, P.scrollHeight + 2);
  const down = above < want && below > above;
  if (down) { P.style.bottom = 'auto'; P.style.top = 'calc(100% + 6px)'; }
  P.style.maxHeight = `${Math.max(96, Math.floor(Math.min(384, down ? below : above)))}px`;
}
function note() {
  if (!noteUI()) return;
  const s = hero.state, r = hero.reason;
  clearTimeout(slowNote);
  if (s === 'idle') { ui.box.hidden = true; return; }
  if (s === 'starting') {
    // nothing for a quick start; one quiet line when it takes longer (no blinking)
    if (!ui.box.hidden && ui.lines[0] === '即時 3D 載入中') return;
    ui.box.hidden = true;
    slowNote = setTimeout(() => { if (hero.state === 'starting') { ui.lines = ['即時 3D 載入中']; ui.go.hidden = true; ui.box.hidden = false; fit(); if (SW.has('info')) panel(true); } }, 1200);
    return;
  }
  const w = r && WHY[r.code], base = s === 'running' ? '即時 3D' : `主視覺未使用即時 3D：${w ? w[0] : r.code}`;
  ui.lines = s === 'running' ? [base] : [...(r.short ? [`${base}（${r.short}）`] : []), base, `未使用即時 3D：${w ? w[3] : r.code}`];
  ui.go.hidden = !(s === 'fallback' && r && r.offer);
  ui.go.textContent = r && r.code === 'slow' ? '再試即時 3D' : '改用即時 3D';
  ui.box.hidden = false;
  fit();
  if (SW.has('info') && !hero.infoShown) { hero.infoShown = true; panel(true); } else if (!ui.panel.hidden) panel(true);
}

// ---- giving up: the image sequence draws, the notice says why (the first reason stands)
const giveUp = (code, detail = '', opt = {}) => {
  if (hero.state === 'fallback') return;
  hero.ok = false; hero.pending = false; hero.live = false; hero.state = 'fallback';
  hero.reason = { code, detail: String(detail).slice(0, 400), ...(opt.short ? { short: String(opt.short).slice(0, 40) } : {}), ...(opt.zh ? { zh: String(opt.zh).slice(0, 120) } : {}), ...(opt.offer ? { offer: true } : {}) };
  if (hero.abort) { try { hero.abort.abort(); } catch (e) { /* done */ } }      // stop the scene downloads
  try { if (hero.player) { hero.lastQuality = hero.player.quality; hero.lastPlayer = { tier: hero.player.tier, device: hero.player.device }; hero.player.dispose(); } } catch (e) { /* already gone */ }
  hero.player = null; hero.draw = () => false; canvas = null;     // nothing keeps the disposed player alive
  const c = document.getElementById('rtCanvas'); if (c) c.remove();
  if (seqCanvas) seqCanvas.style.visibility = '';
  if (window.rtHeroFallback) window.rtHeroFallback();
  console.info('[rt-hero] 主視覺改用連續圖：', code, hero.reason.detail);
  note();
};
// an error from the player (error.rtInfo = { stage, detail, ... }) or anything else
const fail = (e) => {
  const i = (e && e.rtInfo) || { stage: 'init', detail: String((e && e.message) || e || 'unknown') };
  const code = STAGE[i.stage] || 'init';
  const short = code === 'download' ? (i.status ? `${i.file} HTTP ${i.status}` : i.file) : code === 'size-mismatch' || code === 'module' || code === 'file-damaged' || code === 'file-blocked' ? i.file
    : code === 'limits' && i.name ? LIMIT_ZH[i.name] : code === 'gl-error' ? (i.detail.match(/INVALID_\w+|OUT_OF_MEMORY/) || [])[0]
    : code === 'slow' && i.msPerFrame ? `每張約 ${Math.round(i.msPerFrame)} 毫秒` : '';
  const zh = code === 'slow' && i.msPerFrame ? `降低畫質後每張仍約 ${Math.round(i.msPerFrame)} 毫秒（${i.measure === 'main thread' ? '主執行緒' : '畫面間隔'}），跟不上捲動`
    : code === 'compile' ? `著色器：${String(i.program || '').slice(0, 60) || '—'}` : code === 'gl-error' && short ? `WebGL 錯誤 ${short}` : '';
  giveUp(code, i.detail, { short, zh, offer: code === 'slow' });
};
const needFrames = () => { if (!hero.needFrames) { hero.needFrames = true; if (window.rtRelease) window.rtRelease(); } };
// the page's canvas edge fade, as its draw() computes it (SEQ.wideFade), at the float frame
const fade = (f) => {
  const w = typeof SEQ !== 'undefined' && SEQ.wideFade;
  const near = w ? Math.max(0, 1 - Math.min(...w.map((c) => Math.abs(f - c))) / 6) : 0;
  return [0.06 + 0.12 * near, 0.12 + 0.1 * near];
};

// ---- downloads that stop: every scene file the player fetches over the network (progress: each chunk) and every
// module the page imports (three.js from the CDN, the player), until the player is ready
const pend = new Set();
const track = (name, kind, cdn = false) => { const o = { name, kind, cdn, t0: performance.now(), t: performance.now() }; pend.add(o); return o; };
let dog = 0;
function watchdog() {
  clearInterval(dog);
  dog = setInterval(() => {
    if (hero.state !== 'starting') { clearInterval(dog); pend.clear(); return; }
    const now = performance.now();
    for (const o of pend) {
      if (document.hidden) { o.t = o.t0 = now; continue; }        // a hidden tab: the clock starts again when it is back
      if (o.kind === 'fetch' && now - o.t > STALL) {
        giveUp(o.cdn ? 'cdn' : 'download', `${o.name}: no data for ${STALL / 1000} s`, { short: `${o.name} ${STALL / 1000} 秒沒有收到資料`, zh: `${o.name} 下載到一半停住，${STALL / 1000} 秒沒有收到資料` });
        return;
      }
      if (o.kind === 'import' && now - o.t0 > IMPORT_LIMIT) {
        giveUp(o.cdn ? 'cdn' : 'module', `${o.name}: no answer in ${IMPORT_LIMIT / 1000} s`, { short: `${o.name} ${IMPORT_LIMIT / 1000} 秒沒有回應`, zh: `${o.name} ${IMPORT_LIMIT / 1000} 秒內沒有載入完成` });
        return;
      }
    }
  }, 1000);
}
// fetch() of the page's own rt/ files (and ../shared/rt/) seen chunk by chunk; stopped when the page gives up
function watchFetch() {
  const real = window.fetch;
  const ac = typeof AbortController === 'function' ? new AbortController() : null;
  hero.abort = ac;
  const wrap = function (input, init) {
    let u = null;
    try { u = new URL(typeof input === 'string' ? input : (input && input.url) || String(input), document.baseURI); } catch (e) { u = null; }
    if (!u || u.origin !== location.origin || !/\/rt\/[^/]+$/.test(u.pathname) || hero.state !== 'starting') return real.apply(window, arguments);
    const o = track(fileName(u.href), 'fetch');
    return real.call(window, input, ac && !(init && init.signal) ? { ...(init || {}), signal: ac.signal } : init).then((r) => {
      o.t = performance.now();
      if (!r.ok || !r.body || typeof ReadableStream !== 'function') { pend.delete(o); return r; }
      const rd = r.body.getReader();
      const body = new ReadableStream({
        async pull(c) {
          let x;
          try { x = await rd.read(); } catch (e) { pend.delete(o); c.error(e); return; }
          o.t = performance.now();
          if (x.done) { pend.delete(o); c.close(); } else c.enqueue(x.value);
        },
        cancel(why) { pend.delete(o); return rd.cancel(why); },
      });
      return new Response(body, { status: r.status, statusText: r.statusText, headers: r.headers });
    }, (e) => { pend.delete(o); throw e; });
  };
  window.fetch = wrap;
  return () => { if (window.fetch === wrap) window.fetch = real; hero.abort = null; };
}
const imp = async (spec, name, cdn) => { const o = track(name, 'import', cdn); try { return await import(spec); } finally { pend.delete(o); } };
// an import that failed because the browser cannot resolve the bare 'three' (no import maps)
const noMap = (e) => /resolve module specifier|bare specifier|Relative references must start|does not start with|does not resolve to a valid URL/i.test(String((e && e.message) || e));

// ---- opened from disk: the bundled files through a fetch() that answers only their URLs, the modules from blob: URLs;
// the shim stays while the player runs (it fetches the shots' baked images, rt/lm/, whenever it loads or reloads them)
let fileReal = null;        // the fetch the shim replaced (a retry puts it back before loading the bundles again)
async function fileMode() {
  if (typeof DecompressionStream !== 'function') { giveUp('no-decompress', 'DecompressionStream missing', { zh: '瀏覽器沒有 DecompressionStream' }); return null; }
  const miss = [], got = [];
  await Promise.all(['../shared/rt/file-bundle.js', 'rt/file-bundle.js'].map((src) => new Promise((res) => {
    const s = document.createElement('script');
    s.src = src;
    s.onload = () => { s.remove(); got.push(src); res(); };
    s.onerror = () => { s.remove(); miss.push(src); res(); };
    document.head.append(s);
  })));
  const bundles = window.RT_FILE_BUNDLES || [];
  try { delete window.RT_FILE_BUNDLES; } catch (e) { window.RT_FILE_BUNDLES = undefined; }
  if (miss.length) { giveUp('file-blocked', `not found: ${miss.join(', ')}`, { short: miss.map((x) => x.replace(/^\.\.\//, '')).join('、'), zh: `找不到 ${miss.join('、')}` }); return null; }
  // the same URL however it is spelt (percent-encoding of spaces and CJK characters), without query or hash
  const norm = (h) => { const u = new URL(h, document.baseURI); let p = u.pathname; try { p = decodeURI(p); } catch (e) { /* keep */ } return u.protocol + '//' + u.host + p; };
  // a bundle that loaded but did not register: cut short (a partial unzip or copy) or damaged
  const reg = new Set(bundles.map((b) => norm(b.base || '')));
  const bad = got.filter((src) => !reg.has(norm(new URL(src, document.baseURI).href)));
  if (bad.length) {
    const n = bad.map((x) => x.replace(/^\.\.\//, '')).join('、');
    giveUp('file-damaged', `${bad.join(', ')}: loaded but did not register its files (cut short or damaged)`, { short: n, zh: `${n} 讀得到，但內容不完整（解壓或複製沒有完成）` });
    return null;
  }
  const files = new Map();
  for (const b of bundles) for (const k of Object.keys(b.files || {})) files.set(norm(new URL(k, b.base || document.baseURI).href), b.files[k]);
  const fileErr = (stage, detail, file) => { const e = new Error(detail); e.rtInfo = { stage, detail, file }; return e; };
  const blobOf = (ent, name) => ent.blob || (ent.blob = (async () => {
    await new Promise((r) => setTimeout(r));    // each file in its own task (the player asks for three at once)
    const s = ent.data;
    ent.data = null;           // the base64 string is released once decoded
    let z;
    try {
      if (Uint8Array.fromBase64) z = Uint8Array.fromBase64(s);
      else { const t = atob(s); z = new Uint8Array(t.length); for (let i = 0; i < t.length; i++) z[i] = t.charCodeAt(i); }
    } catch (e) { throw fileErr('file-damaged', `${name}: the bundle copy is not valid base64 (${e.message || e})`, name); }
    let out;
    try { out = await new Response(new Blob([z]).stream().pipeThrough(new DecompressionStream('gzip'))).blob(); } catch (e) { throw fileErr('file-damaged', `${name}: the bundle copy does not unpack (${e.message || e})`, name); }
    if (out.size !== ent.size) throw fileErr('file-damaged', `${name}: ${out.size} bytes in the bundle, ${ent.size} expected`, name);
    return out;
  })());
  if (fileReal) window.fetch = fileReal;
  const real = fileReal = window.fetch;
  const shim = function (input, init) {
    let u = null;
    try { u = new URL(typeof input === 'string' ? input : (input && input.url) || String(input), document.baseURI); } catch (e) { u = null; }
    const key = u && (u.protocol === 'file:' ? norm(u.href) : null);
    const ent = key && files.get(key);
    if (ent) {
      const name = fileName(u.href);
      const head = String((init && init.method) || (input && input.method) || 'GET').toUpperCase() === 'HEAD';
      return blobOf(ent, name).then((b) => new Response(head ? null : b, { status: 200, statusText: 'OK', headers: { 'content-type': ent.type || 'application/octet-stream', 'content-length': String(ent.size) } }));
    }
    // another local file: the browser would block it (no answer); the bundles are older than the site's files
    if (key) { const name = fileName(u.href); return Promise.reject(fileErr('file-damaged', `${name} is not in the local bundles (older than the site's files: run make_file_bundle.py again)`, name)); }
    return real.apply(window, arguments);
  };
  // after a failure the player may still ask for files (a chain of fetches): local ones are refused quietly here
  // (the browser's own fetch would print an error about a file that is fine); everything else goes through
  const closed = function (input) {
    let u = null;
    try { u = new URL(typeof input === 'string' ? input : (input && input.url) || String(input), document.baseURI); } catch (e) { u = null; }
    if (u && u.protocol === 'file:') return Promise.reject(fileErr('file-damaged', `${fileName(u.href)}: not read (the real-time hero gave up)`, fileName(u.href)));
    return real.apply(window, arguments);
  };
  window.fetch = shim;
  const made = [], mods = new Map();
  // a bundled module as a blob: URL; its relative imports of bundled modules as their blob: URLs; import.meta.url = its
  // own file:// URL (relative URLs it builds, e.g. LUTs and data files, resolve to bundled files); bare 'three' imports
  // resolve through the page's importmap
  const blobModule = (url) => {
    if (!mods.has(url)) {
      mods.set(url, (async () => {
        let src = await (await fetch(url)).text();
        for (const d of new Set([...src.matchAll(/\b(?:from|import)\s*\(?\s*(['"])(\.\.?\/[^'"\n]+)\1/g)].map((m) => m[2]))) {
          const abs = new URL(d, url).href;
          if (!files.has(norm(abs))) continue;
          const b = await blobModule(abs);
          src = src.split(`'${d}'`).join(JSON.stringify(b)).split(`"${d}"`).join(JSON.stringify(b));
        }
        src = src.split('import.meta.url').join(JSON.stringify(url));
        const b = URL.createObjectURL(new Blob([src], { type: 'text/javascript' }));
        made.push(b);
        return b;
      })());
    }
    return mods.get(url);
  };
  const done = (ok) => {
    mods.clear(); for (const b of made) URL.revokeObjectURL(b); made.length = 0;
    if (!ok) { if (window.fetch === shim) window.fetch = closed; files.clear(); return; }
    // the player runs: the shim keeps answering the baked images (fetched again when a shot reloads them) and the files
    // not read yet; the files read once at start (scene, bake, LUT, modules: the large ones) are released
    for (const [k, e] of files) if (e.blob && !/^image\//.test(e.type || '')) files.delete(k);
  };
  try {
    const player = await blobModule(new URL('../shared/rt/rt-player.js', document.baseURI).href);
    const scene = await blobModule(new URL('rt/scene.js', document.baseURI).href);
    return { player, scene, done };
  } catch (e) { done(false); fail(e); return null; }
}

async function start() {
  if (hero.started) return;
  hero.started = true; hero.state = 'starting'; hero.pending = true; hero.t0 = performance.now();
  note();
  watchdog();
  // not ready in 2 s: a reader who has already scrolled gets the in-between frames now; one still on the first screen
  // gets them on the first scroll (the page's own scroll listener), so a reader who never scrolls never downloads them
  setTimeout(() => { if (hero.pending && scrollY > 0 && window.rtRelease) window.rtRelease(); }, 2100);
  let fm = null, unwatch = null;
  try {
    const threeUrl = import.meta.resolve ? import.meta.resolve('three') : 'https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.min.js';
    const host = new URL(threeUrl).host;
    const ac = typeof AbortController === 'function' ? new AbortController() : null;
    const hang = ac && setTimeout(() => ac.abort(), 5000);     // a CDN that does not answer in 5 s counts as blocked
    let head;
    try { head = await fetch(threeUrl, ac ? { method: 'HEAD', signal: ac.signal } : { method: 'HEAD' }); } catch (e) {
      return giveUp('cdn', ac && ac.signal.aborted ? `HEAD ${host}: no answer in 5 s` : `HEAD ${host}: ${e.message || e}`, { short: ac && ac.signal.aborted ? '5 秒沒有回應' : '連線失敗', zh: ac && ac.signal.aborted ? `${host} 5 秒沒有回應` : `${host} 連線失敗` });
    } finally { clearTimeout(hang); }
    const ct = head.headers.get('content-type') || '';
    if (!head.ok) return giveUp('cdn', `HEAD ${threeUrl}: HTTP ${head.status}`, { short: `HTTP ${head.status}`, zh: `${host} 回應 HTTP ${head.status}` });
    if (!/javascript/.test(ct)) return giveUp('cdn', `HEAD ${threeUrl}: content-type '${ct}', not JavaScript`, { short: `內容類型 ${ct.split(';')[0] || '空白'}`, zh: `${host} 回傳的不是程式（${ct.split(';')[0] || '空白'}），可能被網路或封鎖設定攔下` });
    if (hero.state !== 'starting') return;
    // three.js and the addons the player uses, from the CDN (an error here is the CDN's, not the site's)
    const cdn = Promise.allSettled([['three', 'three.module.min.js'], ['three/addons/loaders/GLTFLoader.js', 'GLTFLoader.js'],
      ['three/addons/lights/RectAreaLightUniformsLib.js', 'RectAreaLightUniformsLib.js']].map(([s, n]) => imp(s, n, true).catch((e) => { e.rtFile = n; throw e; })));
    if (FILE && !(fm = await fileMode())) return;
    if (!FILE) unwatch = watchFetch();
    const playerP = imp(fm ? fm.player : '../shared/rt/rt-player.js', 'rt-player.js', false);
    playerP.catch(() => {});
    if (!FILE) imp('rt/scene.js', 'scene.js', false).catch(() => {});     // in parallel (the player imports the same module)
    const bad = (await cdn).find((x) => x.status === 'rejected');
    if (hero.state !== 'starting') return;
    if (bad) {
      const e = bad.reason;
      if (noMap(e)) return giveUp('old-browser', `${e.rtFile}: ${e.message || e}`, { zh: '瀏覽器解析不了 three.js 的模組名稱（不支援 import map）' });
      return giveUp('cdn', `${e.rtFile}: ${e.message || e}`, { short: e.rtFile, zh: `${e.rtFile} 從 cdn.jsdelivr.net 載入失敗` });
    }
    canvas = document.createElement('canvas');
    canvas.id = 'rtCanvas'; canvas.setAttribute('aria-hidden', 'true'); canvas.style.visibility = 'hidden';
    seqCanvas.after(canvas);
    canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); giveUp('context-lost', 'webglcontextlost' + (e.statusMessage ? ': ' + e.statusMessage : '')); });
    let mod;
    try { mod = await playerP; } catch (e) {
      if (noMap(e)) return giveUp('old-browser', `rt-player.js: ${e.message || e}`, { zh: '瀏覽器解析不了 three.js 的模組名稱（不支援 import map）' });
      return giveUp('module', `rt-player.js: ${e.message || e}`, { short: 'rt-player.js', zh: '本站的 rt-player.js 載入失敗' });
    }
    if (hero.state === 'fallback') return;
    const player = await mod.createPlayer({ canvas, base: 'rt/', sceneModule: fm ? fm.scene : 'rt/scene.js', sceneModuleName: 'rt/scene.js',
      onError: (info, e) => fail(e || { rtInfo: info }), frameHint: () => (typeof shown === 'number' ? shown : 0),
      onStruggle: () => needFrames() });     // the quality guard is at its lowest level and still slow: the image frames now
    if (fm) { fm.done(true); fm = null; }
    if (unwatch) { unwatch(); unwatch = null; }
    if (!hero.pending) { player.dispose(); return; }      // gave up meanwhile
    hero.player = player;
    hero.draw = (f) => {
      if (!hero.ok) return false;
      // the page's damped `shown` creeps toward its target for seconds after a scroll; quantised to 1/512 frame
      // (invisible), render()'s unchanged-frame early-out stops the redraws ~0.8 s after the scroll instead of ~4 s
      f = Math.round(f * 512) / 512;
      try {
        if (!player.canRender(f)) { needFrames(); show(false); return false; }   // shot still compiling: images draw it
        player.render(f, false, fade(f));
        show(true);
        return true;
      } catch (e) { fail(e); return false; }
    };
    hero.ok = true; hero.pending = false; hero.state = 'running';
    note();
  } catch (e) { fail(e); } finally { if (fm) fm.done(false); if (unwatch) unwatch(); }
}
// 「改用即時 3D」 (reduced motion, Save-Data: remembered for this site in this browser) or 「再試即時 3D」 (too slow): now
function retry() {
  const code = hero.reason && hero.reason.code;
  if (code === 'reduced-motion' || code === 'save-data') {
    store.set('force');
    if (window.rtUnreduce) window.rtUnreduce();      // the page's own reduced mode (one key frame per step) off too
  }
  if (ui) { panel(false); ui.go.hidden = true; }
  const why = lacks();
  hero.state = 'idle'; hero.reason = null; hero.started = false; hero.faded = false; hero.needFrames = false;
  if (why) return giveUp(why[0], why[1], { short: why[2], zh: why[3] });
  start();
}
(() => {
  noteUI();
  if (!seqCanvas) return giveUp('init', '#seqCanvas missing');
  if (SW.has('off')) return giveUp('forced-off', '?rt=off');
  const force = SW.has('force') || store.get() === 'force';
  if (!force && matchMedia('(prefers-reduced-motion: reduce)').matches) return giveUp('reduced-motion', 'prefers-reduced-motion: reduce', { offer: true });
  if (!force && navigator.connection && navigator.connection.saveData) return giveUp('save-data', 'navigator.connection.saveData', { offer: true });
  // import maps, WebGL2, float colour buffers and the shader limits before anything is downloaded (an old browser, a
  // blocklisted GPU, disabled hardware acceleration, an old GPU)
  const why = lacks();
  if (why) return giveUp(why[0], why[1], { short: why[2], zh: why[3] });
  // start when the hero is within a screen of the viewport: a reader who never reaches it (deep link) pays nothing
  const top = document.getElementById('top');
  if (!top || !('IntersectionObserver' in window)) return void start();
  const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { io.disconnect(); start(); } }, { rootMargin: '100% 0px' });
  io.observe(top);
})();
</script>
<!-- rt-hero:end -->'''

# (pattern, replacement) pairs on the page's hero script; each must match exactly once
LINE_PATCHES = [
    ('tick',
     re.compile(r'^(?P<i>[ \t]*)draw\(Math\.round\(clamp\(shown, 0, SEQ\.count - 1\)\)\);[^\n]*$', re.M),
     r'\g<i>if (!(window.rtHero && window.rtHero.draw(clamp(shown, 0, SEQ.count - 1)))) draw(Math.round(clamp(shown, 0, SEQ.count - 1)));   /* rt-hero: real-time player (float frame) for the shots it has ready */'),
    ('release-guard',
     re.compile(r'^(?P<i>[ \t]*)const release = \(\) => \{(?P<rest>[^\n]*)$', re.M),
     r'\g<i>const release = () => {\g<rest>\n\g<i>  if (window.rtHero && window.rtHero.hold && window.rtHero.hold()) return;   /* rt-hero: the real-time player draws; these frames are only its fallback */'),
    ('release-export',
     re.compile(r"^(?P<i>[ \t]*)addEventListener\('scroll', release, \{ passive: true \}\);[^\n]*$", re.M),
     r"\g<0>\n\g<i>window.rtRelease = () => { if (!held.length) return; const c = typeof shown === 'number' ? shown : 0, d = (i) => Math.abs(i - c); held = held.filter((i) => d(i) <= 12).sort((a, b) => d(a) - d(b)).concat(held.filter((i) => d(i) > 12)); release(); };   /* rt-hero: the real-time player gave up or needs frames (the reader's nearest frames first) */"
     r"\n\g<i>window.rtRequeue = () => { const have = new Set([...queue, ...held]); held.push(...loadOrder().filter((i) => !frames[i] && !have.has(i))); };   /* rt-hero: reduced mode turned off (「改用即時 3D」): the in-between frames are queued again, held until the player needs them */"),
    ('frame-priority',
     re.compile(r"^(?P<i>[ \t]*)img\.decoding = 'async';[^\n]*$", re.M),
     r"\g<0>\n\g<i>if (window.rtHero && window.rtHero.pending) img.fetchPriority = 'high';   /* rt-hero: the player is still starting: the frames the reader sees go before its downloads */"),
    ('reduced-switch',
     re.compile(r'^(?P<i>[ \t]*)const REDUCED = (?P<e>[^;\n]+);(?P<rest>[^\n]*)$', re.M),
     r"\g<i>const rtForced = () => { try { return new URLSearchParams(location.search).getAll('rt').join(',').toLowerCase().split(',').some((x) => x.trim() === 'force') || localStorage.getItem('rt-hero') === 'force'; } catch (e) { return false; } };   /* rt-hero: ?rt=force or the reader's 「改用即時 3D」: the full sequence */\n"
     r"\g<i>let REDUCED = (\g<e>) && !rtForced();\g<rest>\n"
     r"\g<i>window.rtUnreduce = () => { REDUCED = false; if (window.rtRequeue) window.rtRequeue(); };   /* rt-hero: 「改用即時 3D」 */"),
    ('fallback-hook',
     re.compile(r"^(?P<i>[ \t]*)document\.querySelector\('\.seq-intro'\)\.addEventListener\('focusin'[^\n]*$", re.M),
     r"\g<i>window.rtHeroFallback = () => { drawn = -1; if (window.rtRelease) window.rtRelease(); };   /* rt-hero: back to the image sequence */\n\g<0>"),
]


def remove(html):
    html = re.sub(r'\n?<!-- rt-hero:start -->.*?<!-- rt-hero:end -->', '', html, flags=re.S)
    html = re.sub(r'\n?<script type="importmap" data-rt-hero>.*?</script>', '', html, flags=re.S)
    # undo the line patches
    html = re.sub(r'if \(window\.rtHero && window\.rtHero\.ok\) window\.rtHero\.draw\(clamp\(shown, 0, SEQ\.count - 1\)\); else (draw\(Math\.round\(clamp\(shown, 0, SEQ\.count - 1\)\)\);)   /\* rt-hero[^\n]*', r'\1', html)
    html = re.sub(r'if \(!\(window\.rtHero && window\.rtHero\.draw\(clamp\(shown, 0, SEQ\.count - 1\)\)\)\) (draw\(Math\.round\(clamp\(shown, 0, SEQ\.count - 1\)\)\);)   /\* rt-hero[^\n]*', r'\1', html)
    html = re.sub(r'\n[ \t]*if \(window\.rtHero && [^\n]*\) return;   /\* rt-hero[^\n]*', '', html)
    html = re.sub(r'\n[ \t]*window\.rtRelease = [^\n]*/\* rt-hero[^\n]*', '', html)
    html = re.sub(r'\n[ \t]*window\.rtRequeue = [^\n]*/\* rt-hero[^\n]*', '', html)
    html = re.sub(r"\n[ \t]*if \(window\.rtHero && window\.rtHero\.pending\) img\.fetchPriority = [^\n]*/\* rt-hero[^\n]*", '', html)
    html = re.sub(r'\n?[ \t]*window\.rtHeroFallback = [^\n]*/\* rt-hero[^\n]*', '', html)
    html = re.sub(r'\n[ \t]*const rtForced = [^\n]*/\* rt-hero[^\n]*', '', html)
    html = re.sub(r'let REDUCED = \((.*)\) && !rtForced\(\);', r'const REDUCED = \1;', html)
    html = re.sub(r'\n[ \t]*window\.rtUnreduce = [^\n]*/\* rt-hero[^\n]*', '', html)
    return html


def check(html):
    out = {'importmap': 'data-rt-hero' in html or 'type="importmap"' in html, 'module': '<!-- rt-hero:start -->' in html}
    base = remove(html)
    for name, rx, _ in LINE_PATCHES:
        out[name + ' (anchor)'] = len(rx.findall(base)) == 1
    out['tick (patched)'] = 'window.rtHero.draw(' in html
    out['patch version'] = ('v7' if 'rt-hero patch v7' in html else
                            'v6' if 'rt-hero patch v6' in html else
                            'v5' if 'rt-hero patch v5' in html else
                            'v4' if 'rt-hero patch v4' in html else
                            'v3' if 'rt-hero patch v3' in html else
                            'v2.1 (1/512 frame)' if 'Math.round(f * 512)' in html else
                            'v2 (lazy start, per-shot ready)' if 'hold()' in html else
                            'v1' if 'rt-hero:start' in html else '-')
    # the page carries exactly this tool's current patch (re-applying would change nothing); NO = re-apply
    try:
        out['up to date'] = apply(html) == html
    except SystemExit:
        out['up to date'] = False
    return out


def bundle_check(page):
    """file:// bundles of the page's rt/ and of shared/rt/ (make_file_bundle.py --check): {label: 'fresh' | problems}"""
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'make_file_bundle.py')
    if not os.path.isfile(tool):
        return {'file:// bundles': 'make_file_bundle.py not found next to apply_rt.py'}
    sys.dont_write_bytecode = True           # no __pycache__ next to the tools
    spec = importlib.util.spec_from_file_location('make_file_bundle', tool)
    mfb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mfb)
    co = os.path.dirname(os.path.abspath(page))
    out = {}
    for label, d in (('bundle rt/', co), ('bundle ../shared/rt/', os.path.join(os.path.dirname(co), 'shared'))):
        if not os.path.isdir(os.path.join(d, 'rt')):
            out[label] = 'no rt/ folder at ' + d
            continue
        probs = mfb.check(d)
        out[label] = 'fresh' if not probs else '; '.join(probs)
    return out


def apply(html):
    html = remove(html)
    for name, rx, rep in LINE_PATCHES:
        n = len(rx.findall(html))
        if n != 1:
            raise SystemExit('apply_rt: patch point "%s" found %d times (expected 1); page left unchanged' % (name, n))
        html = rx.sub(rep, html, count=1)
    if 'type="importmap"' not in html:
        if '</head>' not in html:
            raise SystemExit('apply_rt: no </head>')
        html = html.replace('</head>', IMPORTMAP + '\n</head>', 1)
    if '</body>' not in html:
        raise SystemExit('apply_rt: no </body>')
    i = html.rindex('</body>')
    html = html[:i] + MODULE + '\n' + html[i:]
    return html


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    path = argv[0]
    html = open(path, encoding='utf-8').read()
    if '--check' in argv:
        res = check(html)
        res.update(bundle_check(path))
        bad = 0
        for k, v in res.items():
            print('%-24s %s' % (k, v if isinstance(v, str) else ('yes' if v else 'NO')))
            if v is False or (k.startswith('bundle ') and v != 'fresh'):
                bad += 1
        return 1 if bad else 0
    new = remove(html) if '--remove' in argv else apply(html)
    if new != html:
        open(path, 'w', encoding='utf-8').write(new)
        print('apply_rt: %s %s' % ('removed from' if '--remove' in argv else 'patched', path))
    else:
        print('apply_rt: no change')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
