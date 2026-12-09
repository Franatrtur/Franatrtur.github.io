# Editing & Customization Guide

Everything on the site is plain HTML, CSS, vanilla JS, and a zero-dependency Python Markdown compiler ([`sync_vault.py`](./sync_vault.py)). Anytime you edit a Markdown post or the homepage shell, run:

```bash
python3 sync_vault.py
```

When building for your live domain (so `<link rel="canonical">`, `og:url`, and `rss.xml` use the real domain), set `PORTFOLIO_URL`:

```bash
PORTFOLIO_URL="https://yourdomain.tld" python3 sync_vault.py
```

---

## 1. Writing, Editing, or Deleting Blog Posts

All posts live as Markdown files in [`vault/`](./vault/). The filename becomes the URL slug (`vault/my-note.md` → `/posts/my-note/` and raw twin `/posts/my-note.md`).

### Frontmatter options
```yaml
---
title: Notes on HTTP/2 parser differentials
date: 2026-12
date_long: December 2026
tags: [security, ai]
collage: vault/assets/my-hero.png   # optional hero image at top of post
read: 4m                            # optional (auto-calculated from word count if omitted)
read_long: 4 minutes read           # optional (auto-calculated if omitted)
unlisted: false                     # set true to hide from [posts], Home, recommendations & RSS
---
```

- **Markdown elements cheat-sheet**: Keep [`vault/showcase.md`](./vault/showcase.md) (`unlisted: true`) and its compiled page [`posts/showcase/index.html`](./posts/showcase/index.html) handy — it demonstrates highlights (`==...==`), `<kbd>`, endnotes (`^[...]`), `[[slug|wikilinks]]`, `##` / `###` headings, blockquotes with `-- citation`, `[!NOTE]` / `[!WARNING]` callouts, titled code blocks (`title="..."`), diff markers (`// [!code ++]`, `// [!code --]`, `// [!code highlight]`), `#invert` dark-mode-safe SVG diagrams, GFM tables, checklists, KaTeX `$inline$` / `$$display$$` math, and `<details>` blocks.
- **Images & diagrams**: Put post assets inside `vault/assets/` and reference them as `![Caption](vault/assets/diagram.svg)` (append `#invert` like `vault/assets/diagram.svg#invert` for black-on-white line diagrams that should automatically invert in dark mode).
- **Deleting or renaming a post**: Delete or rename `vault/<slug>.md` and run `python3 sync_vault.py`. Stale generated `posts/<old-slug>/` folders and `posts/<old-slug>.md` files are cleaned up automatically.
- **Zero-posts state**: If you remove all listed notes in `vault/` (leaving only `showcase.md` with `unlisted: true`), the homepage automatically hides the *"most recently I wrote about…"* clause and `[posts]` displays `no posts yet.`.

---

## 2. Editing the Homepage, `[contact]`, Tags, or Collage

[`index.html`](./index.html) is the **single source of truth** for the shell (`#home-shell`, `.corner-meta`, and `#main-collage`). After editing [`index.html`](./index.html), run `python3 sync_vault.py` once so every generated `posts/<slug>/index.html` inherits your changes:

- **Homepage bio**: Edit `<div class="view" id="view-home">` in [`index.html`](./index.html). Keep `<span id="latest-note-clause">...</span>` at the end of the sentence if you want `sync_vault.py` to keep updating the latest post link automatically (or delete that `<span>` if you ever want static text only).
- **Tag filter sentence in `[posts]`**: Edit `<p class="filter-sentence">` inside `#view-posts` in [`index.html`](./index.html). Any `<button type="button" class="sentence-tag" data-tag="yourtag" aria-pressed="false">#yourtag</button>` automatically filters posts tagged `yourtag` and links up with `#yourtag` pills at the bottom of articles.
- **`[contact]` links & CV**: Replace [`cech-frantisek-cv-en.pdf`](./cech-frantisek-cv-en.pdf) in the root folder (or update the filename/rows inside `<dl class="contact-grid">` in `#view-contact` of [`index.html`](./index.html)).
- **Footer coordinates / RSS**: Edit `<footer class="corner-meta">` in [`index.html`](./index.html) (e.g. changing `prague · 50.08°n`).
- **Right-hand hero collage**: Replace [`me-transparent.webp`](./me-transparent.webp) (update `width`/`height` on `#main-collage img` in [`index.html`](./index.html) if dimensions change; moon/campfire clickable theme hotspots are `.hotspot-moon` and `.hotspot-fire` in [`style.css`](./style.css)).
- **Global colors, fonts, & spacing**: Edit CSS variables at the top of [`style.css`](./style.css).
- **Favicon & 404 page**: Edit [`favicon.svg`](./favicon.svg) or [`404.html`](./404.html) directly (no rebuild needed).

---

## 3. Making a Special Post with JavaScript or Custom Interactive Elements

You have three clean options depending on how custom the post is:

### Option A: Inline HTML / SVG / Canvas / JS inside a Markdown post (` ```html raw `)
Anywhere inside `vault/<slug>.md`, open a fenced block labeled `html raw`. Everything inside is emitted unescaped inside `<div class="post-embed">...</div>`, and any `<script>` tags inside are executed both on direct URL loads (`/posts/<slug>/`) and when navigating smoothly from `[posts]`:

````markdown
```html raw
<div class="toy-box" style="padding:1rem;border:1px solid var(--rule);border-radius:4px">
  <button type="button" id="xor-step" style="font-family:var(--font-mono);cursor:pointer">[step]</button>
  <output id="xor-val" style="font-family:var(--font-mono);margin-left:0.75rem">0x00</output>
</div>
<script>
  (function () {
    var state = 0;
    var btn = document.getElementById('xor-step');
    var out = document.getElementById('xor-val');
    if (btn && out) {
      btn.addEventListener('click', function () {
        state = (state + 0x1f) & 0xff;
        out.textContent = '0x' + state.toString(16).padStart(2, '0');
      });
    }
  })();
</script>
```
````

### Option B: Dedicated external `.js` and `.css` files per post
For larger interactive visualizations (WebGL, Canvas, audio, packet/ELF inspectors), place your files in `vault/assets/` and point frontmatter at them:

```yaml
---
title: Interactive ELF section visualizer
date: 2026-12
date_long: December 2026
tags: [security]
style: vault/assets/elf-vis.css
script: vault/assets/elf-vis.js
---
```

- On direct visits to `/posts/<slug>/`, `sync_vault.py` includes `<link rel="stylesheet">` in `<head>` and `<script defer>` at the bottom of `<body>`.
- During client-side navigation in [`app.js`](./app.js), the stylesheet and script are loaded on entry and removed when leaving the post.
- **Lifecycle events**: [`app.js`](./app.js) dispatches `post:mount` (`e.detail = { slug, container }`) when a post finishes mounting and `post:unmount` (`e.detail = { slug }`) right before leaving it, so animations or timers can clean up cleanly:
  ```js
  (function () {
    var rafId = null;
    function start() {
      var canvas = document.getElementById('sim-canvas');
      if (!canvas) return;
      // ... start animation loop ...
    }
    start();
    document.addEventListener('post:unmount', function onLeave(e) {
      if (e.detail.slug === 'my-post-slug') {
        cancelAnimationFrame(rafId);
        document.removeEventListener('post:unmount', onLeave);
      }
    });
  })();
  ```

### Option C: Completely bespoke standalone HTML page (one-off experiment)
If you ever want a full-bleed custom page that doesn't use the blog layout at all:
- Create any folder at the repo root (e.g. `labs/raymarcher/index.html` → `/labs/raymarcher/`), **or**
- Create `posts/custom-thing/index.html` (as long as its `<html>` tag does **not** carry `data-initial-post="..."`, `sync_vault.py` recognizes it as hand-crafted and never overwrites or deletes it).
