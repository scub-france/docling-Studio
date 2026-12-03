---
title: Docling Studio
hide:
  - navigation
  - toc
---

<div class="home" markdown>

<div class="home-hero" markdown>

<div markdown>

# See what Docling sees.

Your PDF, element by element.

[Get started](getting-started.md){ .md-button .md-button--primary }
[GitHub](https://github.com/scub-france/Docling-Studio){ .md-button }

</div>

<canvas id="page3d" role="img" aria-label="A PDF page in 3D. A beam scans it, and the title, text, picture, list, formula and table lift off the page, each in a colored box with its label."></canvas>

</div>

```bash
docker run -p 3000:3000 ghcr.io/scub-france/docling-studio:latest-local
```

<div class="home-grid" markdown>

[**Check** Every box, on the page.](user-guide.md)

[**Correct** Every edit, reversible.](analysis-editor.md)

[**Connect** Claude reads it, and cites it.](mcp-server.md)

</div>

![An analysis in Docling Studio: the document tree on the left, the page with a table selected in the center, the extracted table on the right](screenshots/analysis-result.webp){ .home-shot loading=lazy width="2200" height="1140" }

</div>
