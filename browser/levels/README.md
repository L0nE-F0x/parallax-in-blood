# Stream a guest campaign

Package 2–12 distinct saved **Guest ABI v1** or **Vale** projects in play order. Each level can use different Blood rules, art and music. One campaign uses a single page and a single copy of the Parallax browser runtime. Try this from the SDK root with unused names.

```sh
python3 -IB tools/px.py new ../Orbit --template relay
python3 -IB tools/px.py new ../Stars --template keeper
python3 -IB tools/px.py new ../Garden --template vale
python3 -IB tools/web_campaign.py --out ../Tour ../Orbit ../Stars ../Garden
python3 -IB tools/web_serve.py ../Tour --open
```

Use the arrows on the menu or press **←** and **→**. **Enter** starts play or continues after a win. **Esc** cancels a pending switch. During play it pauses the game. Choose **Main menu** to browse again. **F3** shows the active backend, level, elapsed time to swap, source bytes read, staged bytes, largest upload, yields, completed loads, cancellations and failures. Wins and best scores remain local to each project name. Mute carries over while switching levels. Game state starts fresh for each level.

Open `?level=2` on the campaign URL for a direct link to Stars, or `?level=2&backend=webgpu` to request WebGPU. The level number starts at 1. Invalid values start at the first level. The default renderer selection follows each project's settings. A browser may fall back to WebGL 2. Confirm with F3.

## Packaging and serving

The builder takes saved projects through the [regular exporter](../../BROWSER.md), including its module allowlist, preflight and content pins. Only supply trusted projects. To check wins against fixed inputs before packaging, use the regular per-project `web --replay` command and compare each source revision with the campaign's build receipt. Every project must still match its own revision when the campaign is published locally. Use distinct project names and a new folder outside the input projects. Failed builds leave the destination unused.

Serve the whole directory from one origin over HTTPS or localhost. The browser needs Web Crypto for the asset checks. The bundled loopback server verifies and holds the complete folder in memory. The browser requests the small index, shared runtime, stylesheet, font and **only the selected level**. Identical content addresses share files. Keep the entry HTML and manifest fresh and cache content-addressed resources. Serve Wasm as `application/wasm` and JavaScript with the appropriate MIME type. The campaign uses external scripts. A tested Content Security Policy for these samples is

```
default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'
```

## Transition contract and limits

- The guest host accepts a level inventory with content-addressed scene JSON, Wasm, GLB and optional MP3 resources. Each request is same-origin with redirects disabled. The loader checks the decoded body length and SHA-256 before use. A digest detects damaged or stale files. Trust in the catalog and its code depends on the publisher.
- Existing per-project limits still apply. A level inventory is capped at 65 MiB, including up to 48 MiB of models, a 4 MiB module, 12 MiB music and 128 KiB scene JSON. The whole folder is limited to 128 MiB of manifest-listed content. Music is optional and loaded after a play gesture. F3's read count covers verified level payloads at preparation time, including cache hits. It excludes music, transport overhead and initial page resources.
- One active session and one staging session can coexist. A private canvas and guest are prepared while the old menu remains available. New requests abort pending fetches and coalesce while an in-progress decoder drains. The latest selection wins. Completion requires a successful first draw submission before replacement. On failure the previous playable scene stays active. An initial failure shows a retry prompt. A 45-second watchdog requests cancellation.
- Staging slices vertex, index and base texture transfers at **2 MiB per batch**, using aligned buffers or whole rows. The loader also checks elapsed time between work items and yields to animation frames after a 4 ms target. Shader compilation, geometry packing, individual image decodes, mip generation, dynamic draws and driver allocation can exceed that time. F3's stage timings include I/O and yields through draw submission. They do not measure GPU completion, presentation latency or total resident memory.
- Session retirement closes owned bitmaps, releases GPU resources and the Wasm session, stops audio and closes its audio context. A WebGL context is explicitly retired when the browser exposes the lose-context extension. The active renderer still handles device loss.
- This is discrete level streaming. Continuous terrain paging, shared inventory between levels and native-project conversion remain separate work. Runner and gallery projects have different host contracts and cannot join this campaign format.

## Verification

Run `python3 -IB tools/test_web_campaign.py` and `node browser/levels/test.mjs`. With the example campaign served above, local Chrome and the Playwright Node module, run the following in another terminal from the SDK root. Replace PORT with the printed port. Keep each output path fresh. Omit the last argument to skip the optional standalone canvas comparison.

```sh
mkdir ../Solo
python3 -IB tools/px.py web ../Orbit --out ../Solo/relay.html
python3 -IB tools/px.py web ../Stars --out ../Solo/keeper.html
python3 -IB tools/px.py web ../Garden --out ../Solo/vale.html
node browser/levels/check.cjs http://127.0.0.1:PORT/ ../ProofGL webgl2 ../Solo
node browser/levels/check.cjs http://127.0.0.1:PORT/ ../ProofGPU webgpu ../Solo
```

The optional browser test assumes stock examples in the given order and a compatible hardware backend. It exercises delayed I/O, corruption recovery, a keyboard-driven Relay win, mid-upload retargeting, resource release across repeated switches, simulated touch layouts, direct links, initial renderer failure and retry. Canvas checks compare the initial 1280 × 720 scene on the same backend before UI composition. Inspect the captures separately for layout or device issues. The test uses an isolated browser and local server and leaves the user's browser settings untouched.

[Built by ApexForge](https://ame-apexforge.org/)
