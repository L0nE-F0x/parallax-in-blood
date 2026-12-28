"""Optional refresh for static reference pages. Requires markdown-it-py and beautifulsoup4."""
from pathlib import Path
import re
from html import escape
from bs4 import BeautifulSoup
from markdown_it import MarkdownIt

docs = {
    'STUDIO.md': ('editor', 'Workbench'),
    'tools/MCP.md': ('agents', 'Agent setup'),
    'LAPTOP.md': ('performance', 'Performance'),
    'ROADMAP.md': ('roadmap', 'Roadmap')
}
md = MarkdownIt("commonmark", {"html": False}).enable("table")
root = Path(__file__).resolve().parents[1]
out = root / 'site' / 'reference'
out.mkdir(exist_ok=True)
(out/'MIT.txt').write_bytes((root/'LICENSE').read_bytes())
for filename, (slug, label) in docs.items():
    page = root / filename
    data = page.read_text()
    # Keep the web edition usable even if the forge is unavailable.
    data = re.sub(r' Discuss proposals and report reproducible problems in \[GitHub Issues\]\([^\n]+\)\.', '', data)
    doc = BeautifulSoup(md.render(data), 'html.parser')
    for link in doc.select('a[href]'):
        path, _, anchor = link['href'].partition('#')
        if path.startswith('https://'):
            continue
        rel = (page.parent/path).resolve().relative_to(root).as_posix()
        if rel in docs:
            link['href'] = '/reference/' + docs[rel][0] + '/' + ('#' + anchor if anchor else '')
        else:
            link.replace_with(link.get_text())
    headings = doc.select('h2')
    for heading in headings:
        heading['id'] = re.sub(r'[^a-z0-9]+', '-', heading.get_text().lower()).strip('-')
    for table in doc.find_all('table'):
        table.wrap(doc.new_tag('div',attrs={'class':'wide','tabindex':'0'}))
    for pre in doc.find_all('pre'):
        pre['tabindex']='0'
    menu = ''.join(f'<a href="/reference/{key}/">' + escape(name) + '</a>' for key, name in docs.values() if key!=slug)
    contents = ''.join(f'<a href="#{h["id"]}">{escape(h.get_text())}</a>' for h in headings)
    path=out/slug
    path.mkdir(exist_ok=True)
    (path/'index.html').write_text(f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(doc.h1.get_text())} · Parallax</title>
<link rel="icon" href="/mark.svg" type="image/svg+xml">
<link rel="stylesheet" href="/main.css">
<link rel="stylesheet" href="/reference/reference.css">
</head>
<body id="top">
<a href="#text" class="skip">Skip to content</a>
<header class="wrap bar"><a class="brand" href="/"><img src="/mark.svg" width="35" height="30" alt="">PARALLAX</a><a class="btn" href="/#start">Get Parallax</a></header>
<main class="wrap">
<aside>
<div class="label">On this page</div>
{contents}
<div class="label">More guides</div>
<a href="/editor/">Your first scene</a>{menu}
</aside>
<article id="text">
<div class="label">Reference &nbsp; / &nbsp; {label}</div>
{str(doc).strip()}
<a href="#top">Back to top ↑</a>
</article>
</main>
<footer class="wrap"><a href="/">← Parallax</a><a class="maker" href="https://ame-apexforge.org/">Built by <strong>ApexForge</strong></a></footer>
</body></html>
""")
