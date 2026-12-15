"""Assemble the self-contained mockups: base.css + base.js + one *.src.html fragment each.

Run from this folder: python3 build.py ..   (writes the .html files one level up).
The index embeds the screenshots of shots/*.jpg.
"""
import base64
import pathlib
import re
import sys

here = pathlib.Path(__file__).parent
out = pathlib.Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
logo = base64.b64encode((here / "logo64.png").read_bytes()).decode()
base_css = (here / "base.css").read_text()
base_js = (here / "base.js").read_text()

SHELL = """<!DOCTYPE html>
<html lang="fr" class="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<!-- Mockup for the Chat tab (release 0.7.6). Self-contained: no network request.
     Tokens and building blocks are copied from frontend/src/app/App.vue and ui.css. -->
<style>
__BASE_CSS__
__CSS__
</style>
</head>
<body>
<div class="app-layout">
  <header class="topbar">
    <button type="button" class="ui-btn ui-btn--ghost ui-btn--icon" id="burger" aria-label="Réduire la barre latérale" title="Réduire la barre latérale">
      <svg class="ui-icon ui-icon--17 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg>
    </button>
    <span class="topbar-logo"><img src="data:image/png;base64,__LOGO__" alt=""><span>Docling Studio</span></span>
    <div class="topbar-spacer"></div>
    <button type="button" class="ui-btn ui-btn--ghost ui-btn--icon" id="theme" aria-label="Changer de thème" title="Changer de thème">
      <svg class="ui-icon ui-icon--17 ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>
    </button>
  </header>
  <div class="app-body">
    <aside class="sidebar open">
      <nav class="sidebar-nav">
        <span class="nav-item" title="Documents"><svg class="ui-icon ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/></svg><span class="nav-label">Documents</span></span>
        <span class="nav-item active" title="Discuter"><svg class="ui-icon ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 15a2 2 0 0 1-2 2H9l-5 4V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2z"/></svg><span class="nav-label">Discuter</span></span>
        <span class="nav-item" title="Paramètres"><svg class="ui-icon ui-icon--thin" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1"/></svg><span class="nav-label">Paramètres</span></span>
      </nav>
      <div class="sidebar-footer"><span class="ui-mono">v0.7.6</span></div>
    </aside>
    <main class="main">
__MAIN__
    </main>
  </div>
</div>
<div class="demo"><b>Maquette __LETTER__</b><span>États&nbsp;:</span><a href="index.html">← Les propositions</a></div>
<script>
__BASE_JS__
__JS__
</script>
</body>
</html>
"""


def part(text, tag):
    m = re.search(rf"<!--{tag}-->(.*?)<!--/{tag}-->", text, re.S)
    return m.group(1).strip("\n")


for letter, name, title in [
    ("A", "a-table", "A · La table — Discuter"),
    ("B", "b-marges", "B · Les marges — Discuter"),
    ("C", "c-partition", "C · La partition — Discuter"),
    ("D", "d-portee", "D · La portée — Discuter"),
    ("D v1", "d-portee-v1", "D (première version) · La portée — Discuter"),
    ("D v2", "d-portee-v2", "D (deuxième version) · La portée — Discuter"),
]:
    src = here / f"{name}.src.html"
    if not src.exists():
        continue
    text = src.read_text()
    html = (
        SHELL.replace("__TITLE__", title)
        .replace("__LETTER__", letter)
        .replace("__LOGO__", logo)
        .replace("__BASE_CSS__", base_css)
        .replace("__CSS__", part(text, "css"))
        .replace("__MAIN__", part(text, "main"))
        .replace("__BASE_JS__", base_js)
        .replace("__JS__", part(text, "js"))
    )
    (out / f"{name}.html").write_text(html)
    print(name, len(html))

index = here / "index.src.html"
if index.exists():
    page = index.read_text().replace("/*__TOKENS__*/", base_css.split("* { margin")[0])
    for letter, name in [("B", "b-marges"), ("C", "c-partition"), ("D", "d-portee")]:
        shot = here / "shots" / f"{name}.jpg"
        page = page.replace(f"__SHOT_{letter}__", "data:image/jpeg;base64," + base64.b64encode(shot.read_bytes()).decode())
    (out / "index.html").write_text(page)
    print("index")
