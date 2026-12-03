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

<canvas id="page3d" class="scene3d" role="img" aria-label="A PDF page in 3D. A beam scans it, and the title, text, picture, list, formula and table lift off the page, each in a colored box with its label."></canvas>

</div>

```bash
docker run -p 3000:3000 ghcr.io/scub-france/docling-studio:latest-local
```

<div class="home-grid" markdown>

[**Check** Every box, on the page.](user-guide.md)

[**Correct** Every edit, reversible.](analysis-editor.md)

[**Connect** Claude reads it, and cites it.](mcp-server.md)

</div>

<div class="home-windows" markdown>

[![An analysis in Docling Studio: the document tree on the left, the page with a figure and a selected paragraph in the center, the extracted text on the right](screenshots/analysis-result.webp){ loading=lazy width="2000" height="1156" } See the app](screenshots/analysis-result.webp){ .home-window }

[![A conversation in Claude: a question about a paper, the sources card with the cited table rows highlighted on page 10, then the answer](screenshots/mcp-answer.webp){ loading=lazy width="1163" height="1264" } See it in Claude](screenshots/mcp-answer.webp){ .home-window }

</div>

<div class="home-split" markdown>

<canvas id="drawer3d" class="scene3d" role="img" aria-label="An archive drawer labeled MCP. Asked about growth, an agent goes through twelve pages, takes out pages 4 and 9 with a passage highlighted, and answers +42%, citing both pages."></canvas>

<div markdown>

## Two pages read, not twelve.

Claude answers over MCP, and shows where.

[Connect Claude](mcp-server.md){ .md-button .md-button--primary }

</div>

</div>

</div>
