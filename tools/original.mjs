// Run with Node and Chromium. Reuse a local playwright-core installation.
// No server, network, audio, or edits to Pocket Universe are needed.
import { createHash } from 'node:crypto';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = process.env.PARALLAX_REFERENCE_ROOT;
if (!root) throw new Error('Set PARALLAX_REFERENCE_ROOT to the optional reference checkout with dev.html');
const out = fileURLToPath(new URL('../bin/', import.meta.url));
const source = await readFile(join(root, 'dev.html'));
const scratch = await mkdtemp(join(out, '.pocket-universe-'));
const viewport = { width: 1600, height: 900 };
const frames = 120, warmup = 24;
let browser;
try {
  // Playwright itself creates temporary files before Chromium inherits its environment.
  process.env.TMPDIR = scratch;
  const require = createRequire(import.meta.url);
  const paths = [out, ...(process.env.PLAYWRIGHT_FROM ? [process.env.PLAYWRIGHT_FROM] : [])];
  const { chromium } = require(require.resolve('playwright-core', { paths }));
  browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH || '/usr/bin/chromium',
    headless: true, chromiumSandbox: true,
    args: ['--enable-gpu', '--ignore-gpu-blocklist', '--use-angle=gl-egl',
      '--disable-background-networking', '--host-resolver-rules=MAP * ~NOTFOUND', '--mute-audio'],
    env: { ...process.env, HOME: scratch, XDG_CONFIG_HOME: scratch,
      XDG_CACHE_HOME: scratch, XDG_DATA_HOME: scratch, __GL_SHADER_DISK_CACHE: '0' },
  });
  const page = await browser.newPage({ viewport, deviceScaleFactor: 1, serviceWorkers: 'block' });
  const local = 'http://127.0.0.1/dev.html';
  // Intercept the entire document in memory. COOP/COEP enable a higher resolution JS clock.
  await page.route('**/*', route => route.request().url() === local ? route.fulfill({
    contentType: 'text/html; charset=utf-8', body: source,
    headers: { 'Cross-Origin-Opener-Policy': 'same-origin', 'Cross-Origin-Embedder-Policy': 'require-corp' },
  }) : route.abort());
  page.on('pageerror', error => console.error(error.message));
  await page.addInitScript(() => {
    window.requestAnimationFrame = () => 0;  // no camera drift or adaptive quality
    window.AudioContext = window.webkitAudioContext = undefined;
  });
  await page.goto(local);
  const { png, ...report } = await page.evaluate(({ frames, warmup }) => {
    const { gl, cam, camUpdate, render } = window.DBG;
    const seed = 'TIDAL', azimuth = 0.36, elevation = 0.55, distance = 183, verticalFov = 48;
    window.E("landing('TIDAL'); rs = 1; T0 = 0");
    const galaxy = window.E("({ id: UNI.H.g, systemSeed: hs(SEED,'s',UNI.H.g) >>> 0, ...galP(UNI.H.g), stars: NSTAR, systems: NSYS })");
    if (galaxy.id !== 10036 || galaxy.systemSeed !== 2455127194 || galaxy.arms !== 2 ||
        galaxy.wind !== 2.0157594606280327 || galaxy.R !== 100 || galaxy.stars !== 150000) {
      throw Error('Unexpected Pocket Universe scene: ' + JSON.stringify(galaxy));
    }
    cam.ty = cam.y = azimuth;
    cam.tp = cam.p = elevation;
    cam.td = cam.d = distance;
    cam.fov = Math.tan(verticalFov * Math.PI / 360);
    camUpdate(0);

    const info = gl.getExtension('WEBGL_debug_renderer_info');
    const renderer = gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER);
    const pixel = new Uint8Array(4);
    function draw() {
      render();  // includes galaxy and post processing
      gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
    }
    for (let i = 0; i < warmup; ++i) draw();
    const { RT, rs } = window.DBG;
    if (rs !== 1 || RT.w !== 1600 || RT.h !== 900 ||
        gl.drawingBufferWidth !== RT.w || gl.drawingBufferHeight !== RT.h) {
      throw Error('Unexpected render scale or size');
    }
    const ms = [];
    for (let i = 0; i < frames; ++i) {
      const start = performance.now();
      draw();
      ms.push(performance.now() - start);
    }
    if (gl.isContextLost() || gl.getError() !== gl.NO_ERROR) throw Error('WebGL2 rendering failed');
    const sorted = [...ms].sort((a, b) => a - b);
    const round = x => Number(x.toFixed(4));
    return {
      renderer, seed, galaxy, time: 0, renderScale: rs, crossOriginIsolated,
      camera: { azimuth, elevation, distance, verticalFov, eye: cam.e, target: cam.t },
      method: 'Wall time for DBG.render() including post and a blocking 1x1 RGBA8 read at (0,0). No simulation, UI, presentation, vsync or PNG encoding.',
      warmup, frames, medianMs: round((sorted[frames / 2 - 1] + sorted[frames / 2]) / 2),
      p95Ms: round(sorted[Math.ceil(frames * 0.95) - 1]), samplesMs: ms.map(round),
      png: gl.canvas.toDataURL('image/png').split(',')[1],
    };
  }, { frames, warmup });
  const metadata = {
    source: 'dev.html', sourceSha256: createHash('sha256').update(source).digest('hex'),
    chromium: browser.version(), viewport, ...report,
  };
  await writeFile(join(out, 'original.png'), Buffer.from(png, 'base64'));
  await writeFile(join(out, 'original.json'), JSON.stringify(metadata, null, 2) + '\n');
  const { samplesMs, ...summary } = metadata;
  console.log(JSON.stringify(summary, null, 2));
} finally {
  await browser?.close();
  await rm(scratch, { recursive: true });
}
