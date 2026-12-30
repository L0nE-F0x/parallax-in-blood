"""Check the built navigation, fragments, notices, download and tour sources offline."""
from html.parser import HTMLParser
import html
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlparse
from zipfile import ZipFile
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import build

root = build.OUT
links = []
ids = {}
external = set()
cards = set()


class Document(HTMLParser):
    def __init__(self, route):
        super().__init__()
        self.url = route
        self.meta = {}
        ids[route] = set()

    def handle_starttag(self, name, pairs):
        attrs = dict(pairs)
        if name == 'meta' and 'content' in attrs:
            field = attrs.get('property') or attrs['name']
            assert field not in self.meta, (self.url,field)
            self.meta[field] = attrs['content']
        if name == 'link' and attrs.get('rel') == 'canonical':
            assert 'canonical' not in self.meta
            self.meta['canonical'] = attrs['href']
        key = attrs.get('id')
        if key:
            assert key not in ids[self.url], (self.url,key)
            ids[self.url].add(key)
        for field in ('href','src','srcset','data-copy','aria-controls'):
            if field not in attrs or (name == 'link' and attrs.get('rel') == 'canonical'):
                continue
            for item in attrs[field].split(','):
                ref = item.strip().split()[0]
                if field in ('data-copy','aria-controls'):
                    ref = '#' + ref
                links.append((self.url,ref))

    def check_card(self):
        meta = self.meta
        if self.url == '/404.html':
            assert meta['robots'] == 'noindex' and 'og:image' not in meta
            return
        assert meta['canonical'] == meta['og:url'] == build.ORIGIN + self.url
        assert meta['og:site_name'] and meta['og:type'] == 'website'
        assert meta['twitter:card'] == 'summary_large_image'
        for field in ('title','description','image','image:alt'):
            assert meta['og:'+field] and meta['og:'+field] == meta['twitter:'+field]
        assert meta['description'] == meta['og:description']
        assert meta['og:image:secure_url'] == meta['og:image']
        assert meta['og:image:type'] == 'image/jpeg'
        assert (meta['og:image:width'],meta['og:image:height']) == ('1200','630')
        image = urlparse(meta['og:image'])
        assert meta['og:image'].startswith(build.ORIGIN + '/assets/')
        data = (root/image.path.lstrip('/')).read_bytes()
        assert data.startswith(b'\xff\xd8\xff') and data.endswith(b'\xff\xd9')
        assert image.query == 'v=' + build.hashlib.sha256(data).hexdigest()[:12]
        assert image.path not in cards, image.path
        cards.add(image.path)
        links.append((self.url,image.path))


def check():
    for version in build.RELEASES:
        build.release_info(root/'releases'/version/build.PLATFORM, version)
    beta = build.release_info(root/build.RELEASE)
    for page in (root/'index.html', root/'docs/index.html'):
        markup = page.read_text(encoding='utf-8')
        assert f'href="/{build.RELEASE.as_posix()}/Parallax.tar.gz"' in markup, page
        assert beta['sha256'] in markup, page
    for key in ('agent', 'command'):
        actual = (root/'index.html').read_text(encoding='utf-8').split(f'<code id="direct-{key}">',1)[1].split('</code>',1)[0]
        staged = (root/build.RELEASE/f'{key}.txt').read_bytes().decode('utf-8')
        assert html.unescape(actual) + '\n' == staged, f'Check the {key} clipboard text'
    print('Verified standalone release', beta['version'], beta['platform'], beta['sha256'])
    for page in root.rglob('*.html'):
        route = '/'+page.relative_to(root).as_posix().removesuffix('index.html')
        doc = Document(route)
        doc.feed(page.read_text())
        doc.check_card()
    assert len(cards) == len(build.CARDS)
    for ref in re.findall(r'url\(([^)]+)\)',(root/'main.css').read_text()):
        links.append(('/',ref))
    for origin, link in links:
        to = urlparse(urljoin(origin,link))
        if to.netloc:
            external.add(link)
            continue
        dest = root/to.path.lstrip('/')
        if to.path.endswith('/'):
            dest = dest/'index.html'
        assert dest.is_file(),(origin,link)
        if to.fragment:
            assert to.fragment in ids[to.path],(origin,link)
    assert not (root/'play').exists() and not (root/'session').exists()
    for path in root.rglob('*'):
        if path.suffix in {'.html','.css','.js','.svg','.json','.txt'}:
            assert not re.search(r'/home/|/mnt/|/Users/|/private/|[A-Za-z]:\\Users\\|\{\{[a-z]+\}\}',path.read_text()),path
    for skin in ('ink','proof'):
        for state in ('saved','review','approved','studio'):
            assert (root/f'assets/{state}-{skin}.webp').is_file()
    with ZipFile(root/'assets/Meridian.zip') as z:
        assert z.testzip() is None
        spec=json.loads(z.read('Meridian/parallax.json'))
        models = {f'Meridian/{v}' for v in spec.values() if isinstance(v,str) and v.endswith('.glb')}
        assert set(z.namelist())==models|{'Meridian/parallax.json','Meridian/scene.pxs','LICENSE'}
        assert len(models)==8
        scene=z.read('Meridian/scene.pxs').splitlines()[2:]
        assert len(scene)==20 and scene[0].startswith(b'0 3 4 0 6 1 East~Spire ')
        assert (root/'reference/MIT.txt').read_bytes()==z.read('LICENSE')
    assert build.hashlib.sha256((root/'Parallax.tar.gz').read_bytes()).hexdigest()==build.DIGEST
    blood=build.kit_toolchain(root/'Parallax.tar.gz')
    for page in (root/'index.html',root/'docs/index.html'):
        links_to_blood=re.findall(r'href="https://github.com/anomalyco/blood/releases/tag/v([0-9.]+)">Blood ([0-9.]+)</a>',page.read_text())
        assert (blood,blood) in links_to_blood,(page,blood)
    print('Verified compiler links against the downloaded source kit',blood)
    print(len(ids),'HTML documents,',len(links),'references,',len(cards),'link previews checked')
    print('External links to verify separately',*sorted(external),sep='\n')


if __name__=='__main__':
    check()
