"""Record the browser QA workflow over local MCP in a NEW disposable library."""
import argparse
import hashlib
import html
import os
from pathlib import Path
import sys

if __package__:
    from .agent_rehearsal import client, require
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from agent_rehearsal import client, require


def step(frames, *keys):
    return dict(frames=frames, keys=list(keys)) if keys else dict(frames=frames)


# Ordinary keyboard controls against the unedited Star Keeper starter.
L, R, U, D, DASH = "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Space"
OPENING = [step(1, "Enter"), step(32, L, DASH), step(5)]
WIN = [step(1, "Enter", L, DASH), step(12, L, U), step(43, R, U), step(31, U),
       step(1, R, D, DASH), step(31, R, D), step(7, R), step(24), step(13, L, U),
       step(1, L, U, DASH), step(6, L, U), step(44, L), step(25, R, D),
       step(1, D, DASH), step(20, R, D), step(56, R, U), step(8, R)]


def report(output, frame):
    (output / "index.html").write_text("""<!doctype html>
<html lang="en"><meta charset="utf-8"><title>Star Keeper · Parallax agent review</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
*{box-sizing:border-box}body{margin:auto;background:#0f1016;color:#faf9fa;font:16px system-ui,sans-serif;
max-width:min(1600px,max(970px,174vh));padding:clamp(16px,2.4vh,44px) clamp(18px,4vw,60px)}header,footer{display:flex;align-items:center;justify-content:space-between;gap:14px}
header{font-weight:800;letter-spacing:.12em}b{color:#ff5669}a{color:inherit;text-decoration:none}header a{font-size:14px;
letter-spacing:0;background:#e44556;padding:11px 16px;border-radius:6px}small,footer{font:13px ui-monospace,monospace;color:#aaaabb}
main{display:grid;grid-template-columns:minmax(220px,23%) 1fr;align-items:center;gap:3vw;margin:3vh auto}
h1{font-size:clamp(32px,3.3vw,52px);line-height:1;letter-spacing:-.055em;margin:.2em 0 .7em}
button{display:block;width:100%;color:#c7c9d4;font:inherit;background:none;border:1px solid transparent;padding:12px;
text-align:left;border-radius:8px;cursor:pointer;margin:4px auto}button:hover{background:#20232f}
button[aria-pressed=true]{border-color:#76414d;color:#fff;background:#341e28}button b{margin-right:12px;font:14px monospace}
figure{margin:0;min-width:0}img{width:100%;aspect-ratio:16/9;display:block;background:#151722;border-radius:10px;border:1px solid #393a48}
figcaption{padding-top:16px;color:#d8dae4;line-height:1.5;min-height:4em}
footer{border-top:1px solid #363640;padding-top:14px;flex-wrap:wrap}footer a:hover{text-decoration:underline}
@media(max-width:850px){main{display:block;margin:26px auto}nav{display:grid;grid-template-columns:1fr 1fr;margin-bottom:18px}
button{padding:6px;font-size:14px}header{font-size:11px;flex-wrap:wrap}header a{font-size:12px}h1{margin-bottom:10px}}
</style>
<header><div>PARALLAX <b> / BUILT IN BLOOD</b></div><a href="StarKeeper.html">Play Star Keeper ↗</a></header>
<main><section><small>MCP &nbsp; / &nbsp; AGENT REVIEW</small><h1>Star Keeper</h1>
<nav aria-label="Review frame"></nav></section>
<figure><img alt="Current game capture"><figcaption aria-live="polite"></figcaption></figure></main>
<footer><span>Captured in Chrome · BACKEND · Blood at 120 Hz</span>
<a href="https://ame-apexforge.org/">Built by ApexForge</a></footer>
<script>
const shots=[
 ['Native layout','native','The native plan view shows the editable objects. The worker checks the saved layout before testing the game.'],
 ['Browser run','saved','The worker starts the saved game in Chrome. At tick 76 the fox has collected one star for 145 points.'],
 ['Private edit','draft','The worker moves the first star two metres toward the centre in a private copy. The same keys earn zero points. The saved project is intact.'],
 ['Verified win','won','Back on the saved level, 17 keyboard steps catch all six stars in 648 ticks. The lead exports the same HTML the worker tested.']
];
let current;
function show(i){
 current=i;
 document.querySelectorAll('button').forEach((b,k)=>b.setAttribute('aria-pressed',k===i));
 const [title,file,text]=shots[i],img=document.querySelector('img');
 img.src=file+'.png';img.alt='Star Keeper — '+title;document.querySelector('figcaption').textContent=text;
}
shots.forEach(([title],i)=>{
 const button=document.createElement('button'),number=document.createElement('b');
 number.textContent='0'+(i+1);button.append(number,title);button.onclick=()=>show(i);
 document.querySelector('nav').append(button);
});
addEventListener('keydown',e=>{
 if(e.altKey||e.metaKey||e.ctrlKey)return;
 if(e.key==='ArrowLeft'||e.key==='ArrowRight')show((current+(e.key==='ArrowRight'?1:3))%4);
 if(/^[1-4]$/.test(e.key))show(Number(e.key)-1);
});
show(1);
</script></html>""".replace("BACKEND", html.escape(frame["backend"].upper())), encoding="utf8")


def rehearse(output, backend):
    require(output == output.resolve(), "Use a direct new directory without links or parent traversal.")
    output.mkdir(mode=0o700)
    library = output / "library"
    library.mkdir()
    env = dict(os.environ, PARALLAX_PROJECTS=str(library), PARALLAX_WEB_PREVIEW="1",
               SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy")
    for key in ("HOME", "TMPDIR", "PARALLAX_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME",
                "XDG_DATA_HOME", "__GL_SHADER_DISK_CACHE_PATH"):
        env[key] = str(output)
    with ((output / "trace.jsonl").open("x", encoding="utf8") as log,
          client(output, env, log) as lead, client(output, env, log, worker=True) as worker):
        initial = lead("create", template="keeper")
        revision = initial["revision"]
        worker("preview", revision=revision, shot="plan", capture="native.png")

        def play(name, steps, **kwargs):
            data = worker("web_preview", revision=revision, backend=backend, steps=steps,
                          capture=name+".png", **kwargs)
            frame = data["preview"]
            require(hashlib.sha256((output / (name+".png")).read_bytes()).hexdigest() == frame["sha256"],
                    "Browser frame digest mismatch.")
            print(f"        {frame['backend']} • {frame['mode']} at tick {frame['tick']} • {frame['score']} points")
            return data

        saved = play("saved", OPENING)
        draft = play("draft", OPENING, operations=[dict(op="edit", id=2, z=0)])
        require(draft["proposed"] and not saved["proposed"] and saved["preview"]["tick"] == 76
                and draft["preview"]["tick"] == 76 and saved["preview"]["score"] == 145
                and draft["preview"]["score"] == 0, "Unexpected opening. Inspect the captures.")
        won = play("won", WIN)
        final = won["preview"]
        require(final["mode"] == "won" and final["score"] == 1241 and final["tick"] == 648
                and final["health"] == 3 and final["collected"] == 6, "Unexpected final game state.")
        require(lead("inspect") == initial, "The saved starter changed during preview.")
        package = lead("export", revision=revision, target="browser", format="html")
        player = (library / package["player"]).read_bytes()
        require(hashlib.sha256(player).hexdigest() == saved["package"]["sha256"] == won["package"]["sha256"]
                != draft["package"]["sha256"], "Preview and export packages differ. Use a stable SDK throughout the rehearsal.")
        (output / "StarKeeper.html").write_bytes(player)
        report(output, final)
        print("Open", output / "index.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--backend", choices=("webgl2", "webgpu", "auto"), default="webgl2")
    options = parser.parse_args()
    try:
        rehearse(options.output.absolute(), options.backend)
    except (ValueError, OSError) as exc:
        parser.exit(1, str(exc) + "\n")
