"""Deterministic static web directory. Inputs are trusted runtime files and validated data."""
import hashlib
import json
import os


def digest(data):
    return hashlib.sha256(data).hexdigest()


LOCAL_HINT = ('if(location.protocol==="file:"){document.body.textContent='
              '"This is a web folder. Serve its directory over HTTP or export a standalone HTML."}')


def tags(bootstrap, hint=None):
    notice = f'<script src="./{hint}"></script>' if hint else f'<script>{LOCAL_HINT}</script>'
    return notice + f'<script type="module" src="./{bootstrap}"></script>'


class Folder:
    def __init__(self, root):
        self.root = root
        self.files = {}

    def write(self, name, data):
        if isinstance(data, str):
            data = data.encode('utf8')
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        self.files[name] = dict(size=len(data), sha256=digest(data))
        return name

    def asset(self, extension, data):
        name = 'assets/' + digest(data) + '.' + extension
        if name not in self.files:
            self.write(name, data)
        return name

    def finish(self, page, script, document, scripts, entry, *, external_hint=False):
        # Preserve ESM imports so the browser can fetch and cache each module directly.
        tag = digest(b''.join(k.encode()+b'\0'+hashlib.sha256(v).digest()
                              for k, v in sorted(scripts.items())))[:20]
        prefix = 'runtime/' + tag + '/'
        for name, source in scripts.items():
            self.write(prefix+name, source)
        config = self.asset('json', document.encode('utf8'))
        boot = '''const note=document.getElementById('message')||document.getElementById('load');
try{
  const r=await fetch('./CONFIG');
  if(!r.ok)throw new Error('Scene unavailable ('+r.status+')');
  window.parallax=await r.json();
  await import('../ENTRY');
}catch(e){
  if(note){note.hidden=false;note.textContent='Parallax could not start. '+e.message.slice(0,240);}
  throw e;
}'''.replace('CONFIG', config).replace('ENTRY', prefix+entry)
        bootstrap = self.asset('js', boot.encode())
        start = tags(bootstrap, self.asset("js", LOCAL_HINT.encode()) if external_hint else None)
        # Fetch every module at once. Following the imports file by file costs one round trip per step.
        first = [config, *(v for k in ('wasm', 'payload') if isinstance(v := json.loads(document).get(k), str) and v.startswith('assets/'))]
        start = ''.join(f'<link rel="preload" as="fetch" crossorigin href="./{name}">' for name in first) + ''.join(f'<link rel="modulepreload" href="./{prefix+name}">' for name in sorted(scripts)) + start
        index = self.write('index.html', page.replace(script, start))
        manifest = json.dumps(dict(schema=1, entry=index, scene=config, files=self.files),
                              indent=2, sort_keys=True).encode()+b'\n'
        self.write('parallax-web.json', manifest)
        return dict(format='folder', size=sum(d['size'] for d in self.files.values()), files=len(self.files),
                    sha256=self.files[index]['sha256'], manifest_sha256=digest(manifest))
