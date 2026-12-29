"""Build the Split Sun campaign. No dependency on a running engine or the network."""
from functools import cache
import hashlib
import html
import json
import re
import shutil
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT/'campaign'
OUT = ROOT/'dist'
KIT = ROOT/'archive/site'
DIGEST = '5aa24493043db82f7a367ce616e76934e59e326fff98f73981a6608fe5a7f12e'
DOCS = {'editor':'Studio controls', 'agents':'Agent tools', 'browser':'Browser exports',
        'characters':'Character animation', 'levels':'Level loading'}
ORIGIN = 'https://parallaxinblood.com'
CARDS = json.loads((SRC/'cards.json').read_text())
METADATA = (SRC/'metadata.html').read_text().rstrip()
LAYOUT = (SRC/'layout.html').read_text()
ICONS = {name: f'<svg class="icon" aria-hidden="true"><use href="#{name}"/></svg>'
         for name in re.findall(r'<symbol id="([a-z]+)"', LAYOUT)}
PAGES = []


@cache
def kit_toolchain(archive):
    """Use the compiler specified by the archive visitors actually download."""
    with tarfile.open(archive, 'r:gz') as kit:
        workspace = kit.extractfile('parallax/workspace.blood')
        if workspace is None:
            raise ValueError('Missing workspace in the Parallax source kit')
        pins = re.findall(r'^\s*toolchain:\s*"(\d+\.\d+\.\d+)"\s*$', workspace.read(65536).decode(), re.M)
    if len(pins) != 1:
        raise ValueError('Expected a single Blood version in the source kit')
    return pins[0]


def write(url, text):
    dest = OUT / url.lstrip('/')
    if url.endswith('/'):
        dest = dest/'index.html'
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text)


def metadata(url, key):
    if key is None:
        return ('  <title>Page missing · Parallax</title>\n'
                '  <meta name="robots" content="noindex">')
    card = CARDS[key]
    asset = 'assets/share.jpg' if key == 'home' else f'assets/cards/{key}.jpg'
    # Keep the base URL stable for earlier shares. A changed JPEG gets a new cache key.
    version = hashlib.sha256((SRC/asset).read_bytes()).hexdigest()[:12]
    alt = (f"Parallax. {' '.join(card['lines'])}. {card['caption']}. "
           "A red-cloaked explorer faces a split red sun.")
    values = dict(title=card['title'], description=card['description'], alt=alt,
                  canonical=ORIGIN+url, image=f'{ORIGIN}/{asset}?v={version}')
    return re.sub(r'{{([a-z]+)}}', lambda m:html.escape(values[m[1]]), METADATA)


def build_page(url, key, content):
    links = ''.join(f'<a href="/reference/{key}/"'
                    + (' aria-current="page"' if url == f'/reference/{key}/' else '')
                    + f'>{label}</a>' for key,label in DOCS.items())
    guides = '<nav aria-label="Reference"><strong>Public kit reference</strong>'+links+'</nav>'
    logo = (ROOT/'brand/vectors/lockup-ink.svg').read_text().replace('#f5f5f3','currentColor')
    values = dict(ICONS, metadata=metadata(url, key),
                  guides=guides, logo=logo, digest=DIGEST, blood=kit_toolchain(KIT/'Parallax.tar.gz'),
                  commands=html.escape((SRC/'commands.txt').read_text().strip()),
                  proposal=html.escape((SRC/'proposal.json').read_text().strip()))
    shell = LAYOUT.replace('{{content}}',content)
    page = re.sub(r'{{([a-z]+)}}', lambda match:values[match[1]], shell)
    write(url,page)
    if url.endswith('/'):
        PAGES.append(url)


def reference(key):
    # Keep reference text tied to the matching public kit. Drop the old masthead,
    # links to promotional pages and styles. Only this allowlist is carried across.
    legacy = (KIT/f'reference/{key}/index.html').read_text()
    article = legacy.split('<article id="text">',1)[1].split('</article>',1)[0]
    article = article[article.index('<h1>'):]
    # The public kit leaves the connection dialog modal after Copy. Keep its
    # archived guides intact while showing the missing step in the live guides.
    if key in ('agents', 'editor'):
        article = article.replace('<strong>Connect agents</strong>', '<strong>Connect your agents</strong>')
        close = ' Press <strong>Esc</strong> to close <strong>Connect your agents</strong>.'
        for phrase in ('to copy the MCP settings.', 'copies a proposal-only MCP configuration.',
                       'library and <code>PARALLAX_PROPOSALS_ONLY=1</code>.'):
            article = article.replace(phrase, phrase + close)
    if key == 'browser':
        # The public scene viewer identifies its renderer in the desktop footer.
        # Only games install the F3 counter overlay.
        article = article.replace(
            'Press F3 in the player to check the active renderer.',
            'On desktop, the gallery shows the active renderer beside <strong>Scene Viewer</strong> in the footer.')
        article = article.replace('Open <strong>F3</strong> for counters.',
                                  'In games such as Keeper, press <strong>F3</strong> for renderer counters.')
        article = article.replace('Check the actual backend in the overlay,',
                                  'Check the active renderer in the footer or game overlay,')
    toc = legacy.split('On this page</div>',1)[1].split('<div class="label">More guides',1)[0]
    main = ('<div class="wrap reading"><aside><nav aria-label="On this page">'
            '<a href="/docs/">← First steps</a>'+toc+'</nav>{{guides}}</aside><article id="text">'
            +article+'<a class="text-link back" href="#top">Back to top {{out}}</a></article></div>')
    build_page(f'/reference/{key}/', key, main)


def build():
    if hashlib.sha256((KIT/'Parallax.tar.gz').read_bytes()).hexdigest()!=DIGEST:
        raise ValueError('The public kit changed. Check the commands, tour and docs against it first.')
    if OUT.is_symlink() or (OUT.exists() and not (OUT/'.campaign').exists()):
        raise ValueError('Reserved output directory is occupied')
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    (OUT/'.campaign').touch()
    shutil.copytree(SRC/'assets', OUT/'assets')
    shutil.copytree(ROOT/'brand/fonts', OUT/'fonts')
    write('/main.css',(ROOT/'brand/tokens.css').read_text()+(SRC/'main.css').read_text())
    for name in ('main.js','skin.js'):
        shutil.copyfile(SRC/name,OUT/name)
    shutil.copyfile(ROOT/'brand/vectors/mark.svg',OUT/'mark.svg')
    shutil.copyfile(KIT/'Parallax.tar.gz',OUT/'Parallax.tar.gz')
    (OUT/'reference').mkdir()
    (OUT/'media').mkdir()
    for name in ('MIT.txt','notices.txt'):
        shutil.copyfile(KIT/'reference'/name, OUT/'reference'/name)
    for name in ('blood.svg','blood-LICENSE.txt'):
        shutil.copyfile(ROOT/'src/media'/name, OUT/'media'/name)
    shutil.copyfile(SRC/'favicon.ico',OUT/'favicon.ico')
    for key, url in [('home','/'), ('docs','/docs/'), ('notices','/notices/')]:
        build_page(url, key, (SRC/f'content/{key}.html').read_text())
    for key in DOCS:
        reference(key)
    build_page('/404.html',None,'<div class="wrap section"><h1>Page missing<span>.</span></h1>'
               '<a class="text-link" href="/">Return to Parallax {{arrow}}</a></div>')
    write('/robots.txt',f'User-agent: *\nAllow: /\nSitemap: {ORIGIN}/sitemap.xml\n')
    write('/sitemap.xml','<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join(
        f'<url><loc>{ORIGIN}{url}</loc></url>' for url in PAGES)+'</urlset>\n')
    print(f'{len(PAGES)} pages and a custom 404 in dist/')


if __name__=='__main__':
    build()
