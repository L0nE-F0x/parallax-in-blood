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
VERSION = '0.1.0-beta.3'
PLATFORM = 'linux-x86_64'
RELEASE = Path('releases')/VERSION/PLATFORM
# Pin the reviewed installer, its messages and the externally signed manifest
# together. The manifest carries the standalone archive's size and SHA-256.
# Earlier versions stay at their own address, so that copied commands keep working.
RELEASES = {
    '0.1.0-beta.1': {
        'release.json': '1958ee938d91cd6f34f7ed0e9906526ddc3b50913513b8308ad340b896dde07d',
        'release.sig': '1a2e4f2071176f806d3d862385fc8e24757fd84599e9c85d654b58ee1e54d3d2',
        'install.py': '28c05a8f04636043c71e8536816396ccd1f939dc08bc0d314cc0e7de1a9396e4',
        'agent.txt': 'a329f0eb1a982daea9206cd6b98b1d6d84bc7786268a1cba91289b2e37976e8c',
        'command.txt': '609ca883c7d782ac9707e65ac38423755c5a129c2cd0c9c4de197dee4819c2a8',
    },
    '0.1.0-beta.2': {
        'release.json': '75fd8fe9053ad163d832649adb2474b8c01fc3c283d802d822662389bb6deb5c',
        'release.sig': 'f80677a0b5162be3f98fdce8fc8ae5f17a3ae0b59eda81b2e56147f6da809383',
        'install.py': '433e22d21d2da433640e7f66cbca6015de99b215fd0cf26504defeb151389229',
        'agent.txt': 'ee05faa72b5ac9979a6e132ca2dcc0c486884db98af2729eabf7839960370092',
        'command.txt': '0919f7b7700954dc134a270f9f34153a67805c3154cc9445f6dfa5fd9a2877f8',
    },
    '0.1.0-beta.3': {
        'release.json': 'd1cda7e7b658be7da9f7a210b85c1b084698da90d9f2846b6a238532866d2d1f',
        'release.sig': '08be0e78df8c3b7676fa1d01521d787d37c8138d3a490c7b085969de0801a402',
        'install.py': 'fc8b76f33d7a13c26094d13f03561825b0fdfadc6432f6ee7d8fe0ac36e960d3',
        'agent.txt': '98f5910cff2b8bf5c59c32738303cc65d5e0c713989f067c14138dffb36626c6',
        'command.txt': '2ba8259bf6de1abcc8ed7f52ea18a9aed8798353baf53ec149c1bfae772e1a49',
    },
    '0.1.0-beta.4': {
        'release.json': '3cb6b46f203e370e0f45c9362ee9fc7aa99d2dcdc8d7eecc49ebbc34f524e438',
        'release.sig': 'ffa3d0c4974969608312cf962f6a18442b211e6b8a38a329243a6e08a1affdf9',
        'install.py': '331465e0f75d1cdeb3ff88411cc18c4535d5ac1efe94d8a8da0c7b39945a51c0',
        'agent.txt': '733d019f321e464163ab691d91e6112f5fb4ed5bace8d98ae4a7f2a7eaa228a4',
        'command.txt': 'bfe61c9796c71acc86b4f5eb6a4f069a3051e49fec23cc102dae2e9749b97974',
    },
}
RELEASE_HASHES = RELEASES[VERSION]
RELEASE_FILES = (*RELEASE_HASHES, 'Parallax.tar.gz')
CARDS = json.loads((SRC/'cards.json').read_text())
METADATA = (SRC/'metadata.html').read_text().rstrip()
LAYOUT = (SRC/'layout.html').read_text()
ICONS = {name: f'<svg class="icon" aria-hidden="true"><use href="#{name}"/></svg>'
         for name in re.findall(r'<symbol id="([a-z]+)"', LAYOUT)}
PAGES = []


def release_info(folder, version=VERSION):
    """Validate the six files before including executable instructions in HTML."""
    if folder.is_symlink() or {p.name for p in folder.iterdir()} != set(RELEASE_FILES):
        raise ValueError(f'Unexpected release inventory in {folder}')
    for name in RELEASE_FILES:
        path = folder/name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'Expected a regular file for {name}')
    for name, digest in RELEASES[version].items():
        with (folder/name).open('rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != digest:
                raise ValueError(f'Check the release pin for {name}')
    info = json.loads((folder/'release.json').read_bytes())
    archive = folder/'Parallax.tar.gz'
    with archive.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    if info != dict(schema=1, version=version, platform=PLATFORM, archive=archive.name,
                    bytes=archive.stat().st_size, sha256=digest):
        raise ValueError('The standalone archive and its signed manifest disagree')
    return info


@cache
def release_values():
    folder = SRC/RELEASE
    info = release_info(folder)
    agent, command = ((folder/name).read_bytes().decode('utf-8').removesuffix('\n')
                      for name in ('agent.txt', 'command.txt'))
    if (any(c in agent + command for c in '\r\n\0') or
            f'{ORIGIN}/{RELEASE.as_posix()}/install.py' not in command or
            RELEASE_HASHES['install.py'] not in command or '--yes' in command or
            command + ' --yes --install-only' not in agent):
        raise ValueError('Check the installation instructions and consent flags')
    return dict(release='/'+RELEASE.as_posix(), version=VERSION,
                betafile=f'Parallax-Studio-{VERSION}-{PLATFORM}.tar.gz',
                betadigest=info['sha256'], betabytes=f"{info['bytes']:,}",
                betasize=f"{info['bytes']/1_000_000:.1f} MB",
                directagent=html.escape(agent), directcommand=html.escape(command))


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
    guides = '<nav aria-label="Reference"><strong>Source kit reference</strong>'+links+'</nav>'
    logo = (ROOT/'brand/vectors/lockup-ink.svg').read_text().replace('#f5f5f3','currentColor')
    values = dict(ICONS, **release_values(), metadata=metadata(url, key),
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
    release_values()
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
    for version in RELEASES:
        folder = Path('releases')/version/PLATFORM
        release_info(SRC/folder, version)
        (OUT/folder).mkdir(parents=True)
        for name in RELEASE_FILES:
            shutil.copyfile(SRC/folder/name, OUT/folder/name)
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
