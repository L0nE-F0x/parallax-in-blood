"""Parallax offline web target. Packages only trusted SDK code and declared data."""
import base64
import hashlib
import html
import json
import math
import os
from pathlib import Path
import posixpath
import re
import secrets
import shutil
import struct
import subprocess
import tempfile

if __package__:
    from . import project_mcp as pm, sounds
else:
    import project_mcp as pm
    import sounds

check = pm.check
MODEL_BYTES = 32 << 20
TOTAL_BYTES = 48 << 20
ROOM = 4 << 20          # Sounds in a single file leave at least this for the models.
MP3_SECONDS = 240
MODULE = re.compile(r"""\bfrom\s*['"](\.\.?/[A-Za-z0-9_./-]+\.js)['"]""")
MUSIC = 'browser.mp3'


def encode(mime, raw):
    return 'data:' + mime + ';base64,' + base64.b64encode(raw).decode('ascii')


def modules(base, start, files=False):
    """Walk relative ESM imports in the SDK only. Project scripts are never read."""
    imports = {}
    pending = [start]
    while pending:
        name = pending.pop()
        key = 'px/' + name
        if key in imports:
            continue
        check(re.fullmatch(r'(?:engine|arcade|crew|railway|runner|gallery|host|gpu|skin|guest|vale|play|regions)/[a-zA-Z0-9_-]+\.js', name),
              'Unknown browser module '+name)
        source = (base/name).read_text(encoding='utf8')
        # It is loaded by its address. Without it, as in a single file, the page decodes models itself.
        if files and name == 'regions/source.js':
            pending.append('regions/worker.js')

        def link(match):
            dep = posixpath.normpath(posixpath.join(posixpath.dirname(name), match[1]))
            pending.append(dep)
            return 'from "px/' + dep + '"'

        linked = MODULE.sub(link, source)
        imports[key] = source.encode() if files else encode('text/javascript', linked.encode())
    if files:
        return {k[3:]: v for k, v in imports.items()}
    return json.dumps({'imports': imports}, separators=(',', ':'))


def configure(project, settings):
    """Replace only the top-level browser field, preserving unknown JSON bytes."""
    text = project.meta.decode('utf8')
    value = json.dumps(settings, separators=(',', ':'))
    if 'browser' not in project.doc:
        text = text.rstrip()[:-1] + ', "browser":' + value + '}\n'
    else:
        text = pm.game_module().replace_field(project.meta, 'browser', settings).decode('utf8')
    (project.root/'parallax.json').write_bytes(text.encode('utf8'))


def score(source, settings):
    """Only an explicit content pin permits the adjacent MP3 to enter the build."""
    pm.validate(settings, pm.WEB_SETTINGS)
    if settings.get('mode') not in ('runner', 'vale', 'guest'):
        return None
    pin = settings.get('music')
    if pin is None:
        return None
    check(isinstance(pin, str) and re.fullmatch('[0-9a-f]{64}', pin), 'Invalid music SHA-256')
    raw = pm.read(source.root/MUSIC, 12 << 20)
    check(hashlib.sha256(raw).hexdigest() == pin, 'browser.mp3 changed. Update the music digest before exporting.')
    check(raw.startswith(b'ID3') or raw[:2] in (b'\xff\xfb', b'\xff\xf3', b'\xff\xf2'), 'Expected an MP3')
    return raw


def character(source, settings):
    """A browser skin can replace a static editor proxy without changing the native loader."""
    if 'character' not in settings:
        return None
    pm.validate(settings, pm.WEB_SETTINGS)
    check(settings.get('mode') == 'guest', 'Only guest projects accept a character override.')
    pin = settings['character']['sha256']
    path = pm.resource(source.root, 'imports/'+pin+'.glb', '.glb')
    data = pm.read(path, 8 << 20)
    check(hashlib.sha256(data).hexdigest() == pin, 'Character digest mismatch.')
    return data


def trusted_guest(base, pin):
    """Selection by digest only. Trust is conferred outside the project by the operator."""
    check(isinstance(pin, str) and re.fullmatch('[a-f0-9]{64}', pin), 'Guest mode requires a module SHA-256.')
    for name in ('relay','keeper'):
        bundled = pm.read(base/'guest'/(name+'.wasm'), 4 << 20)
        if hashlib.sha256(bundled).hexdigest() == pin:
            return bundled
    library = os.environ.get('PARALLAX_GUEST_LIBRARY')
    check(library and Path(library).is_absolute(), 'Module not approved. Configure a trusted guest library.')
    raw = pm.read(pm.directory(Path(library))/(pin+'.wasm'), 4 << 20)
    check(hashlib.sha256(raw).hexdigest() == pin, 'Approved guest digest mismatch.')
    return raw


def bindings(rows, settings):
    # Stable IDs separate asset appearance and human-readable names from play.
    pm.validate(settings, pm.WEB_SETTINGS)
    guest = settings.get('mode') == 'guest'
    check(guest or not {'module','models','goal','dash','hint','instructions','character','stage','camera'} & settings.keys(),
          'Guest module and presentation require guest mode.')
    by_id = {row['id']: row for row in rows}
    if settings.get('mode') == 'vale':
        check(not {'title','markers','companion','tints'} & settings.keys(), 'Use actors for Vale.')
        for actor in settings.get('actors', []):
            row = by_id.get(actor['id'])
            check(row is not None and 'kind' not in row, 'Missing or repeated actor ID')
            row['kind'] = actor['kind']
        check(all('kind' in r for r in rows), 'Give every placement a Vale role.')
        return
    check('actors' not in settings, 'Only Vale accepts actors.')
    runner = settings.get('mode') == 'runner'
    for style in settings.get('tints', []):
        row = by_id.get(style['id'])
        check(row is not None and 'tint' not in row, 'Missing or repeated tint ID')
        check(not runner or row.get('group', '').startswith('Props/'), 'Only trackside props can be tinted.')
        row['tint'] = style['color']
    if guest:
        check(not {'companion','markers'} & settings.keys(), 'Companion and markers are runner settings.')
        return
    if not runner:
        check(not {'music','markers','companion','title'} & settings.keys(),
              'Title, music, markers and companion are specific to runner mode.')
        return
    anchors = {}
    for binding in settings.get('markers', []):
        row = by_id.get(binding['id'])
        check(row is not None and row.get('group', '').startswith('Track/') and 'kind' not in row,
              'Missing, non-track or repeated marker ID '+str(binding['id']))
        row.update(binding)
        if binding['guide']:
            anchors[row['group'][6:], row['z']] = row['id']
    for row in rows:
        if row.get('group', '').startswith('Props/'):
            key = row['group'][6:], row['z']
            check(key in anchors, 'No matching track row for prop '+str(row['id']))
            row['anchor'] = anchors[key]
        else:
            check('kind' in row, 'Runner needs a typed Track marker or Props group for ID '+str(row['id']))


def preflight(base, document, root=None):
    node = shutil.which('node')
    check(node, 'Browser export requires Node.js 22.7 or newer for offline validation.')
    env = {k: v for k, v in os.environ.items() if not k.startswith('NODE_')}
    try:
        result = subprocess.run([node, '--no-addons', str(base/'checks/preflight.mjs'), *([str(root)] if root else [])],
                                input=document.encode(), cwd=base, env=env, capture_output=True, timeout=35)
    except subprocess.TimeoutExpired as error:
        raise ValueError('Browser validation exceeded 35 seconds') from error
    check(result.returncode == 0, 'Browser preflight failed. '+result.stderr.decode(errors='replace')[:500])
    return json.loads(result.stdout)


def browser_model(base, raw):
    """Drop just the SDK fox's final native-only PXP1 cache, never rewrite imports."""
    if b'"generator":"Parallax Pose 1"' not in raw[:192] or raw != (base/'samples/fox-idle.glb').read_bytes():
        return raw
    # Only the exact SDK fixture follows this layout. Static positions, normals,
    # UVs, indices, texture and fallback material remain byte-for-byte intact.
    length, = struct.unpack_from('<I', raw, 12)
    doc = json.loads(raw[20:20+length])
    index = doc['asset'].pop('extras')['poseView']
    view = doc['bufferViews'].pop()
    offset = view['byteOffset']
    begin = 28 + length
    check(index == len(doc['bufferViews']) and offset % 4 == 0 and
          offset + view['byteLength'] == doc['buffers'][0]['byteLength'] and
          raw[begin+offset:begin+offset+4] == b'PXP1', 'Unexpected SDK pose cache layout')
    doc['asset']['generator'] = 'Parallax fox idle'
    doc['buffers'][0]['byteLength'] = offset
    meta = json.dumps(doc, separators=(',', ':')).encode()
    meta += b' ' * (-len(meta) % 4)
    return (struct.pack('<4sIII4s', b'glTF', 2, 28+len(meta)+offset, len(meta), b'JSON') + meta +
            struct.pack('<I4s', offset, b'BIN\0') + raw[begin:begin+offset])


def store(package):
    """Put a resource into the folder, or inline when there is none."""
    def resource(mime, raw):
        if not package:
            return encode(mime, raw)
        ext = {'model/gltf-binary':'glb','audio/mpeg':'mp3','audio/wav':'wav','application/wasm':'wasm','application/octet-stream':'bin',
               'font/woff2':'woff2','font/ttf':'ttf','font/otf':'otf','font/woff':'woff','image/svg+xml':'svg','image/png':'png','image/jpeg':'jpg'}[mime]
        return package.asset(ext, raw)
    return resource


def dress(base, folder, page, css, package, resource, notes=''):
    """Bring the style, fonts and their licences into the page."""
    for font in ('anton-400-normal', 'barlow-700-normal', 'barlow-900-italic'):
        name = font+'.woff2'
        if name not in css:
            continue
        css = css.replace(name, resource('font/woff2', (base/'arcade'/name).read_bytes()))
    if package:
        css = css.replace('url(assets/', 'url(')
        style = '<link rel="stylesheet" href="'+package.asset('css',css.encode())+'">'
    else:
        style = '<style>'+css+'</style>'
    page = page.replace('<link rel="stylesheet" href="./style.css">', style)
    if './mark.svg' in page:
        page = page.replace('./mark.svg', resource('image/svg+xml', (folder/'mark.svg').read_bytes()))
    licenses = '\n'.join((base/'arcade'/(font+'-LICENSE.txt')).read_text(encoding='utf8') for font in ('anton','barlow'))
    return page.replace('</body>', '<pre hidden>'+html.escape(licenses)+'</pre>'+notes+'</body>')


def seal(base, entry, page, document, package, destination):
    """Write the finished page, as a folder or as one self-contained file."""
    script = '<script type="module" src="./main.js"></script>'
    check(page.count(script) == 1, 'Missing browser template entry')
    if package:
        entrypoint = entry+'/main.js'
        return package.finish(page, script, document, modules(base, entrypoint, True), entrypoint)
    # JSON.parse preserves literal data keys. Escaping '<' prevents script termination.
    payload = document.replace('<', r'\u003c')
    bootstrap = ('<script type="application/json" id="px-data">'+payload+'</script>'
                 '<script>window.parallax=JSON.parse(document.getElementById("px-data").textContent)</script>'
                 '<script type="importmap">'+modules(base, entry+'/main.js')+'</script>'
                 '<script type="module">import "px/'+entry+'/main.js"</script>')
    data = page.replace(script, bootstrap).encode('utf8')
    with destination.open('xb') as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def packing():
    if __package__:
        from . import web_pack
    else:
        import web_pack
    return web_pack


def plain(raw):
    return packing().unpack(raw) if raw[:4] == packing().MAGIC else raw


def model_file(resource, raw):
    return resource('model/gltf-binary' if plain(raw) is raw else 'application/octet-stream', raw)


def sharp(resource, later):
    """The real pictures of a model that comes with small ones, for browser/play/packed.js."""
    rows = []
    for image, raw in later:
        width, height = packing().web_fit.pictures_size(raw)
        rows.append(dict(image=image, bytes=len(raw), width=width, height=height, uri=resource('image/png' if raw[:4] == b'\x89PNG' else 'image/jpeg', raw)))
    return dict(sharp=rows) if rows else {}


def play_check(base, project, folder=None, proof=None):
    """Load models, payload and module in the browser's own code, then replay the proof."""
    node = shutil.which('node')
    check(node, 'Browser games need Node.js 22.7 or newer for offline validation.')
    env = {k: v for k, v in os.environ.items() if not k.startswith('NODE_')}
    try:
        result = subprocess.run([node, '--no-addons', str(Path(__file__).with_name('play_check.mjs')), str(base),
                                 *([str(folder)] if folder else [])], input=json.dumps(dict(project=project, proof=proof)).encode(),
                                cwd=base, env=env, capture_output=True, timeout=90)
    except subprocess.TimeoutExpired as error:
        raise ValueError('Browser validation exceeded 90 seconds') from error
    check(result.returncode == 0, 'Browser check failed. '+result.stderr.decode(errors='replace')[:500])
    return json.loads(result.stdout)


ACTIONS = ('idle', 'move', 'dash', 'hurt', 'cheer')


def skinned(sdk, path, raw):
    """The clip of each action, for a model with a skeleton. The page animates only slots that carry this."""
    if b'"skins"' not in raw[20:20+int.from_bytes(raw[12:16], 'little')]:
        return {}
    if __package__:
        from . import game_tools
    else:
        import game_tools
    states = game_tools.inspect_model(sdk, path)['states']
    return dict(skin=dict(clips={a: states[a]['clip'] for a in ACTIONS if states[a]['clip']}))


def music_and_voices(project):
    """(row, type, bytes, seconds) of every sound that this game can play, and its cues.

    An effect stays WAV, because MP3 adds a short silence at its start. So does one that
    does not say how much its encoder added. Long music stays WAV, because the page plays that in pieces."""
    rows, cues = sounds.shipped(project.doc, project.raws)
    originals = {row['id']: row.get('original', '') for row in project.sounds}
    found = []
    for row in rows:
        raw = pm.read(pm.resource(project.root, row['file'], '.wav'), sounds.FILE_LIMIT)
        seconds, mime = sounds.verify(row, raw)['seconds'], 'audio/wav'
        original = project.root/originals[row['id']]
        if row['kind'] != 'effect' and seconds <= MP3_SECONDS and original.suffix == '.mp3' and original.is_file():
            packed = pm.read(original, sounds.ORIGINAL_LIMIT)
            if hashlib.sha256(packed).hexdigest()[:16] == original.stem[-16:]:
                packed = sounds.without_tags(packed)
                if packed and sounds.gapless(packed) and len(packed) < len(raw):
                    raw, mime = packed, 'audio/mpeg'
        found.append((row, mime, raw, seconds))
    return found, cues


def around(project, path):
    """The large world beside a scene, checked, with its rows. None for a game that is only a scene."""
    if __package__:
        from . import regions
    else:
        import regions
    world = regions.Regions(project.root, path.relative_to(project.root).as_posix())
    if not (world.folder/regions.INDEX).exists():
        return None
    problems = world.problems()
    check(not problems, problems[0] if problems else '')
    return regions, world, world.index()[1]


def shown_in(land):
    """{slot: centimetres} of the highest thing of each model in a large world. A meadow has no single things."""
    regions, world, rows = land
    slot, height = (list(regions.FIELDS).index(k) for k in ('slot', 'height'))
    most = {int(s): 100 for m in world.meadows for s in m['slots']}
    for row in rows.values():
        most.update({int(s): max(most.get(int(s), 0), 1) for s in row[-1].split(',') if s != '-'})   # A square can hold only heights.
    for key in rows:
        lines = pm.read(world.folder/regions.filename(key), regions.SCENE_LIMIT).split(b'\n')
        # The things come after the heights.
        count, _, heights = map(int, lines[1].split())
        for line in lines[2+heights:2+heights+count]:
            row = line.split(b' ', 9)
            most[int(row[slot])] = max(most[int(row[slot])], int(row[height]))
    return most


def fitted(sdk, project, lands, wanted=None, others=0):
    """The models that this game can show, as small as asked or needed. See tools/web_fit.py.

    Returns {slot: bytes} and the report, and remembers both for the check of the finished files."""
    if __package__:
        from . import web_fit
    else:
        import web_fit
    heights, scene, hero, ground = {}, set(), set(), set()
    for _, _, level in project.levels:
        components = (level.game or pm.game_scene.Game()).components
        for item in level.instances:
            scene.add(item['slot'])
            heights[item['slot']] = max(heights.get(item['slot'], 1), item['height']*100)
            if components.get(item['id'], {}).get('role') == 'player':
                hero.add(item['slot'])
        # A picture of the ground lies right under the camera. Its model has to be there, though nothing stands in the level.
        for row in pm.game_module().soils(level):
            scene.add(row['slot'])
            hero.add(row['slot'])
            ground.add(row['slot'])
            heights[row['slot']] = max(heights.get(row['slot'], 1), row['size'])
    for land in filter(None, lands):
        for slot, height in shown_in(land).items():
            heights[slot] = max(heights.get(slot, 1), height)
    rows = [dict(slot=slot, name=project.slots[slot], raw=browser_model(sdk/'browser', pm.read(path, pm.MODEL_LIMIT)), metres=heights[slot]/100,
                 hero=slot in hero, scene=slot in scene) for slot, path in enumerate(project.models()) if slot in heights]
    models, report = web_fit.fit(sdk, rows, wanted, TOTAL_BYTES-others, web_fit.WIDE if any(lands) else web_fit.ALL)
    if ground and report is None:
        # Pictures of the ground are photographs three at a time. They keep their size and are written again as JPEG.
        light, report = web_fit.fit(sdk, [row for row in rows if row['slot'] in ground], TOTAL_BYTES, TOTAL_BYTES)
        models.update(light)
    for slot, raw in models.items():
        check(len(raw) <= MODEL_BYTES, f"{project.slots[slot]} takes {len(raw)/2**20:.0f} MiB. One model of a browser game can take {MODEL_BYTES >> 20} MiB. Ask for a smaller model_mb.")
    project.web_models = models, scene
    return models, report


def world_files(sdk, land, count, models, resource, split, shown, scene):
    """The files of a large world, for browser/play/world.js."""
    regions, world, rows = land
    blob = 'application/octet-stream'
    out = dict(index=resource(blob, pm.read(world.folder/regions.INDEX, regions.INDEX_LIMIT)),
               rules=resource('application/wasm', (sdk/'browser/regions/regions.wasm').read_bytes()),
               sectors={k: resource(blob, bytes(v)) for k, v in regions.sectors_of(world, rows).items()}, models=[])
    # The index holds no picture of a model, only its reach, so it stays as it is. The page compares the
    # exported file with this hash. A model that nothing shows stays at home.
    for slot in range(count):
        raw = models.get(slot) if slot in shown else None
        first, later = split.get(slot, (raw, ()))
        out['models'].append(raw and dict(file=model_file(resource, first), sha256=hashlib.sha256(plain(first)).hexdigest(), bytes=len(first), **(dict(shared=True) if slot in scene else {}), **sharp(resource, later)))
    if (world.folder/regions.GROUND).exists():
        out['ground'] = resource('image/png', pm.read(world.folder/regions.GROUND, regions.GROUND_LIMIT))
    return dict(land=out)


def build_game(sdk, project, payload, destination, output_format='html', replay=None, *, backend='webgl2', gpu_effects=False, gpu_contacts=False, gpu_cull=False, gpu_light=True, shadow_lamp=None, weather_transition=None, close_up=None, model_mb=None):
    """Write the project object that browser/play/README.md describes, and the page that reads it."""
    if gpu_cull:
        check(backend == "webgpu" and pm.world_module().in_game(project),
              "GPU scenery culling requires a streamed game and the webgpu backend.")
    pm.game_module().validate_contacts(project, gpu_effects, gpu_contacts)
    check(not gpu_effects or backend == "webgpu", "GPU effects require the webgpu backend.")
    check(backend in ("webgpu", "webgl2"), "Use webgpu or webgl2 for a game player.")
    base = sdk/'browser'
    folder = base/'play'
    check((folder/'index.html').is_file() and (folder/'play.wasm').is_file(),
          'The browser game player is missing from this SDK. Build it with make play-web, or install a current Parallax SDK.')
    package = None
    if output_format == 'folder':
        if __package__:
            from .web_package import Folder
        else:
            from web_package import Folder
        package = Folder(destination.parent)
    resource = store(package)
    if __package__:
        from . import game_tools
        from .starter_games import CONTROL_HELP
    else:
        import game_tools
        from starter_games import CONTROL_HELP

    def level(scene):
        game, rows = scene.game or pm.game_scene.Game(), []
        for item in scene.instances:
            tint = game.components.get(item['id'], {}).get('tint', 'none')
            rows.append(dict(id=item['id'], slot=item['slot'], height=item['height'], **({} if tint == 'none' else {'tint': tint})))
        return dict(placements=rows, texts=[game.texts.get(i, '') for i in range(max(game.texts, default=-1)+1)],
                    settings=game.setting_values(), light=scene.light,
                    **({"soils": sorted({row['slot'] for row in game_tools.soils(scene)})} if game_tools.soils(scene) else {}),
                    **({"ruleIds": game.rule_ids} if game.rule_ids else {}),
                    **({"starterControls": True} if game.texts.get(5) in CONTROL_HELP.values() else {}),
                    **(dict(lamps=[[int(v) for v in row.split()] for row in game.lamp_rows()]) if game.lamps else {}))
    parts, sizes = [level(scene) for _, _, scene in project.levels], []
    lands = [around(project, path) for _, path, _ in project.levels]
    large = any(lands)
    check(not large or package, 'A game in a large world is exported as a folder. Use format=folder.')
    # A replay is for pictures, and its private copy of the project has no sound files.
    heard, cues = music_and_voices(project) if replay is None else ([], {})
    voices = sum(len(raw) for _, _, raw, _ in heard) if package is None else 0
    if voices and voices > TOTAL_BYTES-ROOM:
        weights = sorted([(len(raw), row['name']) for row, _, raw, _ in heard], reverse=True)
        raise ValueError(f"A game in one file can take {TOTAL_BYTES/2**20:.0f} MiB of models and sounds. The largest sounds are "
                         + ', '.join(f"{n} ({b/2**20:.1f} MiB)" for b, n in weights[:4]) + '. Export it as a folder with format=folder.')
    models, fitting = fitted(sdk, project, lands, model_mb and model_mb << 20, voices)
    used, assets = project.web_models[1], []
    inhabitants = [shown_in(land).keys() if land else () for land in lands]
    # A folder brings the title early. A replay is for pictures, so it has everything at once.
    split = packing().pack_all(sdk, models) if package and replay is None else {}
    for slot, path in enumerate(project.models()):
        if slot in models:
            sizes.append((slot, project.slots[slot], len(models[slot])))
        if slot in used:
            first, later = split.get(slot, (models[slot], ()))
            assets.append(dict(slot=slot, bytes=len(first), uri=model_file(resource, first), **sharp(resource, later),
                               **project.scene.materials[slot], glow=0, **skinned(sdk, path, models[slot])))
    for part, land, found in zip(parts, lands, inhabitants):
        if land:
            part.update(world_files(sdk, land, len(project.slots), models, resource, split, found, used))
    audio = dict(sounds=[dict(id=row['id'], uri=resource(mime, raw), type=mime, name=row['file'].rsplit('/', 1)[-1], kind=row['kind'], volume=row['volume'],
                              seconds=round(seconds, 3), **{k: row[k] for k in ('near', 'far') if k in row}) for row, mime, raw, seconds in heard]) if heard else {}
    own = pm.code_module().module(sdk, project)
    data = dict(mode='play', world='grid', name=project.doc['project'], **audio, **(dict(cues=cues) if cues else {}),
                **(dict(look='cinematic') if project.doc.get('look') == 'cinematic' else {}),
                wasm=resource('application/wasm', own or (folder/'play.wasm').read_bytes()),
                payload=resource('application/octet-stream', pm.read(payload, 65536 if len(parts) == 1 else 786492)), assets=assets,
                **(parts[0] if len(parts) == 1 else
                   dict(levels=[dict(name=name, **part) for (name, _, _), part in zip(project.levels, parts)])), backend=backend)
    if gpu_effects:
        data['gpu_effects'] = True
    if gpu_contacts:
        data['gpu_contacts'] = True
    if gpu_cull:
        data['gpu_cull'] = True
    if not gpu_light:
        data['gpu_light'] = False
    if shadow_lamp is not None:
        game_tools.validate_shadow_lamp(project, shadow_lamp)
        data['shadow_lamp'] = shadow_lamp
    if close_up is not None:
        data['close_up'] = game_tools.close_row(project, close_up)
    if weather_transition is not None:
        game_tools.weather_row(project, weather_transition)
        data['weather_transition'] = weather_transition
    if replay is not None:
        data['replay'] = replay
    title = html.escape(''.join(parts[0]['texts'][:1]) or project.doc['project'])
    page = (folder/'index.html').read_text(encoding='utf8').replace('<title>Parallax Play</title>', '<title>'+title+'</title>')
    letters, notes = pm.font_module().web(project.root, project.doc, pm.read, resource)
    page = dress(base, folder, page, letters((folder/'style.css').read_text(encoding='utf8')), package, resource, notes)
    document = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
    weights = [(row, mime, len(raw), len(raw) if package else len(entry['uri']),
                entry['uri'] if package else row['id'])
               for (row, mime, raw, _), entry in zip(heard, audio.get('sounds', []), strict=True)]
    return dict(target='browser', mode='game', **seal(base, 'play', page, document, package, destination),
                **(dict(note='Large worlds are not meant for phones yet.') if large else {}), **game_tools.weigh(sizes),
                **game_tools.asset_use(project, sizes, weights),
                **(dict(fitted=fitting) if fitting else {}))


def verify_game(sdk, project, built, payload, plan, run, words):
    """Read the finished export back as a browser would, and play the proof in it."""
    if __package__:
        from . import game_tools, web_serve
    else:
        import game_tools
        import web_serve
    game_tools.private(built, words)
    folder = (built/web_serve.MANIFEST).is_file()
    if folder:
        files = web_serve.snapshot(built.resolve())
        data = json.loads(files[json.loads(files[web_serve.MANIFEST])['scene']])
        shipped = files[data['payload']]
    else:
        page = (built/'index.html').read_text(encoding='utf8')
        raw = re.search('<script type="application/json" id="px-data">(.*?)</script>', page, re.S)
        check(raw, 'The exported page has no game data.')
        data, files = json.loads(raw[1]), [page]
        shipped = base64.b64decode(data['payload'].partition(',')[2], validate=True)
    check(shipped == payload.read_bytes(), 'The exported rules differ from the project.')
    if __package__:
        from . import web_fit
    else:
        import web_fit
    models, sources = project.web_models[0], list(project.models())
    for asset in data['assets']:
        uri = asset['uri']
        raw = files[uri] if folder else base64.b64decode(uri.partition(',')[2], validate=True)
        # Base64 hides a path from the scan of the page. An imported model can name the folder it came from.
        game_tools.clean(f"The model in slot {asset['slot']}", plain(raw), words)
        later = [(row['image'], files[row['uri']]) for row in asset.get('sharp', ())]
        check(packing().whole(plain(raw), later, models[asset['slot']]), f"The exported model in slot {asset['slot']} is damaged.")
    for slot, raw in models.items():
        own = browser_model(sdk/'browser', pm.read(sources[slot], pm.MODEL_LIMIT))
        game_tools.clean(f"The model in slot {slot}", raw, words)
        check(raw == own or web_fit.same_shape(own, raw), f"The exported model in slot {slot} has another shape than in the project.")
    for part in data.get('levels', [data]):
        for slot, row in enumerate(part.get('land', {}).get('models', [])):
            if row:
                raw = plain(files[row['file']])
                check(hashlib.sha256(raw).hexdigest() == row['sha256'] and
                      packing().whole(raw, [(p['image'], files[p['uri']]) for p in row.get('sharp', ())], models[slot]), 'A model of the large world is damaged.')
    for row, sound in zip(music_and_voices(project)[0], data.get('sounds', []), strict=True):
        raw = files[sound['uri']] if folder else base64.b64decode(sound['uri'].partition(',')[2], validate=True)
        game_tools.clean(f"The sound {row[0]['name']}", raw, words)
        check((sound['id'], sound['type']) == (row[0]['id'], row[1]) and raw == row[2], f"The exported sound {row[0]['name']} differs from the project.")
    report = play_check(sdk/'browser', data, built if folder else None, dict(json.loads(plan.read_bytes()), seed=run['seed']))
    played = report.pop('replay')
    check((played['ticks'], played['digest']) == (run['ticks'], run['digest']),
          'The browser module plays differently from this project. Rebuild bin/play and browser/play/play.wasm from one source.')
    game_tools.verify_ending(run, played, 'browser', ('status', 'score', 'health'))
    return dict(report, checked=game_tools.proved(run, len(files)))


def build(sdk, project, destination, override=None, music=None, *, output_format=None, module=None, character_bytes=None, replay=None):
    base = sdk/'browser'
    check(project.doc.get('world') == 'grid' and project.doc.get('play', 'free') == 'free',
          'Browser target currently supports free grid projects. Island missions need the native target.')
    settings = override if override is not None else project.doc.get('browser', {})
    rows = [dict(row) for row in project.scene.instances]
    bindings(rows, settings)
    mode = settings.get('mode', 'gallery')
    if mode == 'guest' and module is None:
        module = trusted_guest(base, settings.get('module'))
    if module is not None and mode != 'vale':
        check(mode in ('guest','gallery'), 'Use a free gallery grid or guest starter with custom rules.')
        mode = 'custom'
        mapping = settings.get('models')
        links = mapping or [dict(slot=i, kind=i+1) for i in range(len(project.slots))]
        table = {o['slot']: o for o in links}
        kinds = [o['kind'] for o in links if o['kind']]
        check(len(table) == len(links) and len(kinds) == len(set(kinds)), 'Repeated guest kind or slot.')
        check(max(table) < len(project.slots), 'Unknown guest model slot.')
        for item in rows:
            check(item['slot'] in table, 'Missing guest binding for slot '+str(item['slot']))
            item['kind'] = table[item['slot']]['kind']
        scenery = [o for o in rows if not o['kind']]
        rows = [o for o in rows if o['kind']]
        follow = settings.get('camera',{}).get('follow')
        check(follow is None or any(o['id'] == follow for o in rows), 'Camera needs a game object ID.')
    if mode in ('vale','custom'):
        for row in rows:
            row['yaw'] = math.radians(row['yaw'])
    package = None
    if (output_format or settings.get('format', 'html')) == 'folder':
        if __package__:
            from .web_package import Folder
        else:
            from web_package import Folder
        package = Folder(destination.parent)

    resource = store(package)
    scene = dict(name=project.doc['project'], mode=mode, world='grid', light=project.scene.light,
                 instances=rows, assets=[])
    if mode != 'runner' or 'backend' in settings:
        scene['backend'] = settings.get('backend','auto' if mode=='vale' else 'webgl2')
    models = list(project.models())
    total = 0
    if music:
        scene['music'] = resource('audio/mpeg', music)
    if mode in ('vale', 'custom'):
        entry = 'vale'
        scene['wasm'] = resource('application/wasm', module if module is not None else (base/'guest/vale.wasm').read_bytes())
        if mode == 'vale':
            scene['hero'] = resource('model/gltf-binary', (base/'skin/fox.glb').read_bytes())
            used = set()
        else:
            used = set(table)
            scene.update(scenery=scenery, stage=settings.get('stage','court'), camera=settings.get('camera',{}))
            if 'character' in settings:
                binding = settings['character']
                check(any(o['id'] == binding['id'] for o in rows), 'Missing guest character ID.')
                check(character_bytes and hashlib.sha256(character_bytes).hexdigest()==binding['sha256'],
                      'Missing pinned guest character.')
                scene['character'] = binding
                scene['hero'] = resource('model/gltf-binary', character_bytes)
                total += len(character_bytes)
            scene['presentation'] = {k:settings[k] for k in ('title','goal','hint','dash','instructions') if k in settings}
    elif mode == 'runner':
        entry = 'arcade'
        used = {item['slot'] for item in rows if 'anchor' in item}
        scene['wasm'] = resource('application/wasm', (base/'runner/runner.wasm').read_bytes())
        if 'companion' in settings:
            check(settings['companion'] < len(models), 'Unknown companion model slot')
            raw = pm.read(models[settings['companion']], MODEL_BYTES)
            scene['companion'] = resource('model/gltf-binary', raw)
            total += len(raw)
    else:
        entry = 'gallery'
        used = {item['slot'] for item in rows}
    for slot, path in enumerate(models):
        if slot not in used and mode != 'gallery':
            continue
        slot_info = dict(slot=slot, **project.scene.materials[slot])
        if mode == 'custom':
            slot_info.update(kind=table[slot]['kind'], textureGlow=table[slot].get('glow',0)/100)
        if slot in used:
            raw = pm.read(path, MODEL_BYTES)
            total += len(raw)
            check(total <= TOTAL_BYTES, 'Browser asset budget exceeded (48 MiB)')
            slot_info['uri'] = resource('model/gltf-binary', browser_model(base, raw))
        scene['assets'].append(slot_info)
    document = json.dumps(scene, ensure_ascii=True, allow_nan=False, separators=(',', ':'))
    probe = document
    if replay is not None:
        check(mode in ('vale','custom'), 'Input replay requires a Vale or guest game.')
        pm.validate(replay, pm.WEB_REPLAY)
        probe = json.dumps(dict(scene, validationReplay=replay), separators=(',',':'), allow_nan=False)
    details = preflight(base, probe, package.root) if package else preflight(base, probe)
    if module is not None:
        details['module'] = hashlib.sha256(module).hexdigest()
    folder = base/entry
    page = (folder/'index.html').read_text(encoding='utf8')
    if mode == 'custom':
        title = html.escape(scene['presentation'].get('title',scene['name']))
        page = page.replace('Lantern Vale · Parallax',title+' · Parallax').replace('Opening the garden…','Opening the arena…')
    if mode in ('runner','vale','custom'):
        css = (folder/'style.css').read_text(encoding='utf8')
        if mode == 'runner' and 'title' in settings:
            title = html.escape(settings['title'])
            first, second = title.upper().split()
            size = 14.65 * min(1, 3.8 / max(len(first), len(second)))
            page = page.replace('Railrift', title).replace('LOADING RAILRIFT', 'LOADING '+title.upper())
            page = page.replace('<span>RAIL</span><span>RIFT</span>',
                                f'<span>{first}</span><span>{second}</span>')
            css += f'\nh1{{font-size:{size:.2f}em}}\n'
        page = dress(base, folder, page, css, package, resource)
    return dict(target='browser', mode=mode, **seal(base, entry, page, document, package, destination), **details)


def local(sdk, root, output, *, output_format=None, module=None, replay=None):
    root = Path(os.path.abspath(root))
    automatic = output is None
    with pm.lock(root):
        source = pm.Project(root)
        defaults = source.doc.get('browser', {})
        pm.validate(defaults, pm.WEB_SETTINGS)
        output_format = output_format or defaults.get('format','html')
        folder = output_format == 'folder'
        if automatic:
            parent = root/'builds'
            parent.mkdir(exist_ok=True)
            output = pm.directory(parent)/('web-'+secrets.token_hex(8)+('' if folder else '.html'))
    output = Path(os.path.abspath(output))
    check(not os.path.lexists(output), 'Choose an unused output path.')
    check(folder or output.suffix.lower()=='.html', 'Choose an unused .html path.')
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.px-browser-') as work:
        staged, built = Path(work)/'project', Path(work)/'web'
        built.mkdir()
        game = source.doc.get('play') == 'game'
        with pm.lock(root):
            pm.Project(root).expect(source.revision)
            source.stage(staged)
            if not game:
                character_bytes = character(source, defaults)
                music = score(source, defaults)
        if game:
            check(module is None and replay is None, 'Games use the shared rules. Leave out the module and replay.')
            report = pm.game_module().export_browser(sdk, pm.Project(staged), built, output_format, Path(work), root.parent)
        else:
            report = build(sdk, pm.Project(staged), built/'index.html', music=music,
                           output_format=output_format, module=module, character_bytes=character_bytes, replay=replay)
        with pm.lock(root):
            pm.Project(root).expect(source.revision)
            if automatic:
                pm.directory(output.parent)
            pm.publish(built if folder else built/'index.html', output)
    return dict(player=str(output/'index.html' if folder else output), revision=source.revision, **report)
