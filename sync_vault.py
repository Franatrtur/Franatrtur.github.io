#!/usr/bin/env python3
"""
Zero-dependency Obsidian Vault compiler for Franta Čech's portfolio.

1. Compiles ./vault/*.md -> ./vault/vault-data.js (`window.VAULT_NOTES`)
   with headings, end-of-post footnotes, wikilinks, backlink-prioritized
   "you might also like", hairline code frames with diffs & build-time syntax
   highlighting, callouts, tables, checklists, `#invert` dark-mode-safe
   diagrams, KaTeX math, and `<details>`.
2. Generates static shareable post pages (`posts/<slug>/index.html`),
   raw markdown twins (`posts/<slug>.md`), pre-rendered home list (for zero-JS /
   NoScript readers), and `rss.xml` inside `SITE_DIR` (repo root).
"""
import datetime
import email.utils
import glob
import html
import json
import os
import re
import shutil
import struct

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
VAULT_DIR = os.path.join(ROOT_DIR, "vault")
SITE_DIR = ROOT_DIR
SITE_URL = os.environ.get("PORTFOLIO_URL", "https://franatrtur.github.io").rstrip("/")

KATEX_CSS_URL = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css"
KATEX_CSS_SRI = "sha384-nB0miv6/jRmo5UMMR1wu3Gz6NLsoTkbqJghGIsx//Rlm+ZU03BU6SQNC66uf4l5+"
KATEX_JS_URL = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"
KATEX_JS_SRI = "sha384-7zkQWkzuo3B5mTepMUcHkMB5jZaolc2xDwL6VFqjFALcbeS9Ggm/Yr2r3Dy4lfFg"
KATEX_AUTORENDER_URL = "https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"
KATEX_AUTORENDER_SRI = "sha384-43gviWU0YVjaDtb/GhzOouOXtZMP/7XUzwPTstBeZFe/+rCMvRwr4yROQP43s0Xk"

SAFE_URL_SCHEME_RE = re.compile(r"^(https?://|mailto:|#|/|\./|\.\./|[a-zA-Z0-9_-])")


def slugify(text: str) -> str:
    clean = re.sub(r"`([^`]+)`", r"\1", text)
    return re.sub(r"[^a-z0-9]+", "-", clean.lower()).strip("-") or "section"


def normalize_asset_path(rel_path: str) -> str:
    """Normalize legacy `../foo` dev paths to site-root-relative `foo`."""
    if not rel_path or rel_path.startswith(("http://", "https://", "mailto:", "data:", "#")):
        return rel_path
    cleaned = rel_path.strip()
    while cleaned.startswith("../"):
        candidate = cleaned[3:]
        if os.path.exists(os.path.join(SITE_DIR, candidate)):
            cleaned = candidate
        else:
            break
    if cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def read_image_dimensions(rel_path: str) -> tuple[int, int] | None:
    """Extract intrinsic (width, height) from local PNG or SVG without external deps."""
    if not rel_path or rel_path.startswith(("http://", "https://", "data:")):
        return None
    abs_path = os.path.join(SITE_DIR, rel_path)
    if not os.path.isfile(abs_path):
        return None
    try:
        ext = os.path.splitext(abs_path)[1].lower()
        if ext == ".png":
            with open(abs_path, "rb") as f:
                hdr = f.read(24)
            if len(hdr) == 24 and hdr[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", hdr[16:24])
                return int(w), int(h)
        elif ext == ".webp":
            with open(abs_path, "rb") as f:
                hdr = f.read(30)
            if len(hdr) >= 30 and hdr[:4] == b"RIFF" and hdr[8:12] == b"WEBP":
                chunk = hdr[12:16]
                if chunk == b"VP8X":
                    w = 1 + int.from_bytes(hdr[24:27], "little")
                    h = 1 + int.from_bytes(hdr[27:30], "little")
                    return w, h
                if chunk == b"VP8L":
                    bits = int.from_bytes(hdr[21:25], "little")
                    return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
                if chunk == b"VP8 ":
                    w = int.from_bytes(hdr[26:28], "little") & 0x3FFF
                    h = int.from_bytes(hdr[28:30], "little") & 0x3FFF
                    return w, h
        elif ext == ".svg":
            with open(abs_path, "r", encoding="utf-8") as f:
                head = f.read(1024)
            vb = re.search(r'viewBox="[\d.\-]+\s+[\d.\-]+\s+([\d.]+)\s+([\d.]+)"', head)
            if vb:
                return int(float(vb.group(1))), int(float(vb.group(2)))
            wm = re.search(r'\bwidth="([\d.]+)"', head)
            hm = re.search(r'\bheight="([\d.]+)"', head)
            if wm and hm:
                return int(float(wm.group(1))), int(float(hm.group(2)))
    except Exception:
        return None
    return None


def format_short_date(date_str: str) -> str:
    """Render `YYYY-MM` or `YYYY-MM-DD` compactly as `YYYY·MM` for the 4.3rem archive column."""
    if not date_str:
        return ""
    parts = date_str.strip().split("-")
    if len(parts) >= 2:
        return f"{parts[0]}·{parts[1]}"
    return date_str.strip()


def estimate_read_time(body: str) -> tuple[str, str]:
    text = re.sub(r"```.*?```", " ", body, flags=re.S)
    words = len(re.findall(r"\S+", text))
    mins = max(1, round(words / 200))
    unit = "minute" if mins == 1 else "minutes"
    return f"{mins}m", f"{mins} {unit} read"


def parse_frontmatter(raw: str):
    meta = {
        "title": "",
        "date": "",
        "date_long": "",
        "tags": [],
        "read": "",
        "read_long": "",
        "collage": "",
        "demo": "",
        "script": "",
        "style": "",
        "showcase": False,
        "unlisted": False,
    }
    if not raw.startswith("---\n"):
        return meta, raw
    parts = raw.split("\n---\n", 1)
    if len(parts) != 2:
        return meta, raw
    header, body = parts[0][4:], parts[1]
    in_tags = False
    for line in header.splitlines():
        if line.startswith("tags:"):
            in_tags = True
            inline = line[5:].strip()
            if inline.startswith("[") and inline.endswith("]"):
                meta["tags"] = [t.strip().lstrip("#") for t in inline[1:-1].split(",") if t.strip()]
                in_tags = False
            continue
        if in_tags:
            if line.strip().startswith("- "):
                meta["tags"].append(line.strip()[2:].strip().lstrip("#"))
                continue
            in_tags = False
        if ":" in line:
            k, v = line.split(":", 1)
            key, val = k.strip(), v.strip()
            if key in ("showcase", "unlisted"):
                meta[key] = val.lower() in ("true", "yes", "1")
            else:
                meta[key] = val
    return meta, body.strip()


def extract_balanced_footnotes(text: str, on_footnote) -> str:
    """Replace `^[...]` with balanced bracket scanning (supports `[links]` and `` `arr[0]` ``)."""
    out = []
    i = 0
    n = len(text)
    in_code = False
    while i < n:
        ch = text[i]
        if ch == "`":
            in_code = not in_code
            out.append(ch)
            i += 1
            continue
        if not in_code and ch == "^" and (i + 1) < n and text[i + 1] == "[":
            depth = 1
            j = i + 2
            fn_in_code = False
            while j < n and depth > 0:
                c = text[j]
                if c == "`":
                    fn_in_code = not fn_in_code
                elif not fn_in_code:
                    if c == "[":
                        depth += 1
                    elif c == "]":
                        depth -= 1
                        if depth == 0:
                            break
                j += 1
            if depth == 0:
                inner = text[i + 2 : j]
                out.append(on_footnote(inner))
                i = j + 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def extract_markdown_links(text: str, on_link) -> str:
    """Parse `[label](url)` supporting balanced parentheses inside URLs (e.g. Wikipedia `_(ELF)`)."""
    out = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "[" and (i == 0 or text[i - 1] != "!"):
            close_bracket = text.find("]", i + 1)
            if close_bracket != -1 and (close_bracket + 1) < n and text[close_bracket + 1] == "(":
                label = text[i + 1 : close_bracket]
                if "[" not in label and "\n" not in label:
                    depth = 1
                    j = close_bracket + 2
                    while j < n and depth > 0:
                        if text[j] == "(":
                            depth += 1
                        elif text[j] == ")":
                            depth -= 1
                            if depth == 0:
                                break
                        j += 1
                    if depth == 0:
                        url = text[close_bracket + 2 : j].strip()
                        out.append(on_link(label.strip(), url))
                        i = j + 1
                        continue
        out.append(text[i])
        i += 1
    return "".join(out)


def render_safe_link(label: str, url: str) -> str:
    if not SAFE_URL_SCHEME_RE.match(url) or url.lower().startswith(("javascript:", "vbscript:", "data:")):
        return html.escape(label)
    if url.startswith(("http://", "https://")):
        return (
            f'<a href="{html.escape(url)}" class="ext-link" target="_blank" rel="noopener noreferrer">'
            f"{html.escape(label)}</a>"
        )
    norm_url = normalize_asset_path(url)
    return f'<a href="{html.escape(norm_url)}">{html.escape(label)}</a>'


def format_footnote_inline(raw_fn: str, links_out: list | None = None) -> str:
    tokens = []

    def stash(fragment: str) -> str:
        idx = len(tokens)
        tokens.append(fragment)
        return f"@@FN{idx}@@"

    s = re.sub(r"`([^`]+)`", lambda m: stash(f"<code>{html.escape(m.group(1))}</code>"), raw_fn)

    def repl_wiki(m):
        inner = m.group(1)
        slug, label = inner.split("|", 1) if "|" in inner else (inner, inner)
        slug = slug.strip()
        if links_out is not None:
            links_out.append(slug)
        return stash(
            f'<a href="posts/{html.escape(slug)}/" class="wikilink" data-open-note="{html.escape(slug)}">'
            f"{html.escape(label.strip())}</a>"
        )

    s = re.sub(r"\[\[([^\]]+)\]\]", repl_wiki, s)
    s = extract_markdown_links(s, lambda lbl, url: stash(render_safe_link(lbl, url)))
    s = html.escape(s)
    s = re.sub(r"\*\*(?=\S)([^*]+?)(?<=\S)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*(?!\s)([^*]+?)(?<!\s)\*(?!\*)", r"<em>\1</em>", s)
    for idx in range(len(tokens) - 1, -1, -1):
        s = s.replace(f"@@FN{idx}@@", tokens[idx])
    return s


def format_inline(raw_text: str, links_out: list, footnotes: list, state: dict, allow_footnotes: bool = True) -> str:
    tokens = []

    def stash(fragment: str) -> str:
        idx = len(tokens)
        tokens.append(fragment)
        return f"@@TK{idx}@@"

    # 1. Balanced footnotes ^[text] first so footnote text sees untouched backticks/links
    if allow_footnotes:
        def on_fn(raw_fn: str) -> str:
            cleaned_fn = raw_fn.strip()
            footnotes.append(cleaned_fn)
            n = len(footnotes)
            return stash(
                f'<sup class="fn-ref" id="fnref-{n}"><a href="#fn-{n}" data-fn-jump="{n}">{n}</a></sup>'
            )

        s = extract_balanced_footnotes(raw_text, on_fn)
    else:
        s = raw_text

    # 2. Inline code
    s = re.sub(
        r"`([^`]+)`",
        lambda m: stash(f"<code>{html.escape(m.group(1))}</code>"),
        s,
    )

    # 3. Inline math $...$
    def repl_math(m):
        state["has_math"] = True
        return stash(f'<span class="math-inline">${html.escape(m.group(1))}$</span>')

    s = re.sub(r"(?<!\$)\$([^\$\s][^$\n]*?[^\$\s]|[^\$\s])\$(?!\$)", repl_math, s)

    # 4. <kbd>...</kbd>
    s = re.sub(
        r"<kbd>([^<]+)</kbd>",
        lambda m: stash(f"<kbd>{html.escape(m.group(1))}</kbd>"),
        s,
    )

    # 5. Internal wikilinks [[slug|label]] or [[slug]]
    def repl_wiki(m):
        inner = m.group(1)
        slug, label = inner.split("|", 1) if "|" in inner else (inner, inner)
        slug = slug.strip()
        links_out.append(slug)
        return stash(
            f'<a href="posts/{html.escape(slug)}/" class="wikilink" data-open-note="{html.escape(slug)}">'
            f"{html.escape(label.strip())}</a>"
        )

    s = re.sub(r"\[\[([^\]]+)\]\]", repl_wiki, s)

    # 6. Standard Markdown links [label](url) with balanced parens & scheme check
    s = extract_markdown_links(s, lambda lbl, url: stash(render_safe_link(lbl, url)))

    # 7. Escape remaining plain text, then apply strict non-whitespace-bounded inline typography
    s = html.escape(s)
    s = re.sub(r"==(?=\S)([^=]+?)(?<=\S)==", r'<mark class="inline-mark">\1</mark>', s)
    s = re.sub(r"~~(?=\S)([^~]+?)(?<=\S)~~", r"<del>\1</del>", s)
    s = re.sub(r"\*\*\*(?=\S)([^*]+?)(?<=\S)\*\*\*", r"<strong><em>\1</em></strong>", s)
    s = re.sub(r"\*\*(?=\S)([^*]+?)(?<=\S)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*(?!\s)([^*]+?)(?<!\s)\*(?!\*)", r"<em>\1</em>", s)

    # 8. Restore stashed fragments in reverse order
    for idx in range(len(tokens) - 1, -1, -1):
        s = s.replace(f"@@TK{idx}@@", tokens[idx])
    return s


CODE_MARKER_RE = re.compile(r"\s*(?://|#)\s*\[!code\s+(\+\+|--|highlight)\]\s*$")

PLAIN_CODE_LANGS = {"", "text", "txt", "plain", "raw", "ascii", "hexdump"}
HASH_COMMENT_LANGS = {"py", "python", "sh", "bash", "zsh", "shell", "yaml", "yml", "toml", "ruby", "rb", "perl", "r"}
RUST_LANGS = {"rs", "rust"}
FULL_SINGLE_QUOTE_LANGS = HASH_COMMENT_LANGS | {"js", "javascript", "ts", "typescript", "json", "sql", "lua"}

KEYWORDS_COMMON = (
    r"\b(?:if|else|elif|for|while|do|switch|case|default|break|continue|return|"
    r"sizeof|typedef|static|extern|inline|const|volatile|register|goto|"
    r"def|class|import|from|as|pass|raise|try|except|finally|with|yield|lambda|in|is|not|and|or|"
    r"fn|let|mut|pub|use|mod|impl|trait|match|loop|where|move|unsafe|ref|"
    r"func|package|defer|go|chan|select|fallthrough|var|function|export|async|await|new|typeof)\b"
)

TYPES_COMMON = (
    r"\b(?:void|char|short|int|long|float|double|signed|unsigned|bool|_Bool|"
    r"size_t|ssize_t|uintptr_t|intptr_t|ptrdiff_t|off_t|pid_t|"
    r"u?int(?:8|16|32|64|128)_t|u8|u16|u32|u64|u128|i8|i16|i32|i64|i128|usize|isize|f32|f64|str|String|"
    r"struct|union|enum|NULL|nullptr|true|false|True|False|None|self|Self|"
    r"ENOEXEC|EINVAL|ENOMEM|EACCES|EFAULT|EAGAIN|EOF|"
    r"[A-Z][A-Z0-9]*_[A-Z0-9_]+)\b"
)


def highlight_http_line(raw_line: str) -> str:
    req_m = re.match(r"^(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS|CONNECT|TRACE)(\s+)(\S+)(\s+)(HTTP/[\d.]+)(.*)$", raw_line)
    if req_m:
        method, sp1, path, sp2, ver, rest = req_m.groups()
        return (
            f'<span class="tok-kw">{html.escape(method)}</span>{html.escape(sp1)}'
            f'<span class="tok-str">{html.escape(path)}</span>{html.escape(sp2)}'
            f'<span class="tok-typ">{html.escape(ver)}</span>{html.escape(rest)}'
        )
    res_m = re.match(r"^(HTTP/[\d.]+)(\s+)(\d{3})(.*)$", raw_line)
    if res_m:
        ver, sp, code, rest = res_m.groups()
        return (
            f'<span class="tok-typ">{html.escape(ver)}</span>{html.escape(sp)}'
            f'<span class="tok-num">{html.escape(code)}</span>{html.escape(rest)}'
        )
    hdr_m = re.match(r"^([A-Za-z0-9-]+)(:\s*)(.*)$", raw_line)
    if hdr_m:
        name, sep, val = hdr_m.groups()
        return f'<span class="tok-typ">{html.escape(name)}</span>{html.escape(sep)}<span class="tok-str">{html.escape(val)}</span>'
    return html.escape(raw_line)


def highlight_code_block_lines(clean_lines: list[str], lang: str) -> list[str]:
    """Highlight an entire code block (preserving multi-line /* ... */ comments and Rust lifetimes)."""
    lang_l = lang.lower()
    if lang_l in PLAIN_CODE_LANGS:
        return [html.escape(ln) for ln in clean_lines]
    if lang_l in ("http", "https"):
        return [highlight_http_line(ln) for ln in clean_lines]

    full_text = "\n".join(clean_lines)

    if lang_l in HASH_COMMENT_LANGS:
        comment_pat = r"#[^\n]*"
        preproc_pat = r"(?!x)x"
    elif lang_l in ("asm", "nasm", "x86", "arm"):
        comment_pat = r"(?:;|//|#)[^\n]*"
        preproc_pat = r"^\s*\.[a-zA-Z_]\w*"
    else:
        comment_pat = r"//[^\n]*|/\*[\s\S]*?\*/"
        preproc_pat = r"^\s*#\s*[a-zA-Z_]\w*"

    if lang_l in RUST_LANGS:
        str_pat = r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])\''
        lifetime_pat = r"'[a-zA-Z_]\w*\b"
    elif lang_l in FULL_SINGLE_QUOTE_LANGS:
        str_pat = r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\''
        lifetime_pat = r"(?!x)x"
    else:
        str_pat = r'"(?:\\.|[^"\\\n])*"|\'(?:\\[^\'\\\n]+|[^\'\\\n])\''
        lifetime_pat = r"(?!x)x"

    token_re = re.compile(
        f"(?P<com>{comment_pat})"
        f"|(?P<str>{str_pat})"
        f"|(?P<lft>{lifetime_pat})"
        f"|(?P<pre>{preproc_pat})"
        f"|(?P<kw>{KEYWORDS_COMMON})"
        f"|(?P<typ>{TYPES_COMMON})"
        r"|(?P<num>\b0[xX][0-9a-fA-F_]+\b|\b0[bB][01_]+\b|\b\d+(?:\.\d+)?\b)"
        r"|(?P<fn>\b[a-zA-Z_]\w*(?=\s*\())",
        re.MULTILINE,
    )

    cls_map = {
        "com": "tok-com",
        "str": "tok-str",
        "lft": "tok-typ",
        "pre": "tok-kw",
        "kw": "tok-kw",
        "typ": "tok-typ",
        "num": "tok-num",
        "fn": "tok-fn",
    }

    line_out = [[] for _ in range(len(clean_lines))]
    cur_line = 0

    def emit_plain(chunk: str):
        nonlocal cur_line
        parts = chunk.split("\n")
        for idx, part in enumerate(parts):
            if idx > 0:
                cur_line += 1
            if part:
                line_out[cur_line].append(html.escape(part))

    def emit_styled(chunk: str, cls: str):
        nonlocal cur_line
        parts = chunk.split("\n")
        for idx, part in enumerate(parts):
            if idx > 0:
                cur_line += 1
            if part:
                line_out[cur_line].append(f'<span class="{cls}">{html.escape(part)}</span>')

    pos = 0
    for m in token_re.finditer(full_text):
        if m.start() > pos:
            emit_plain(full_text[pos : m.start()])
        emit_styled(m.group(0), cls_map[m.lastgroup])
        pos = m.end()

    if pos < len(full_text):
        emit_plain(full_text[pos:])

    return ["".join(parts) for parts in line_out]


def render_code_block(info: str, code_lines: list) -> str:
    lang = ""
    title = ""
    info = info.strip()
    if info:
        title_match = re.search(r'title="([^"]+)"', info)
        if title_match:
            title = title_match.group(1).strip()
            info_wo_title = (info[: title_match.start()] + info[title_match.end() :]).strip()
        else:
            info_wo_title = info
        parts = info_wo_title.split()
        if parts:
            lang = parts[0].strip()

    clean_lines = []
    line_classes = []
    for raw_line in code_lines:
        cls = "code-line"
        m = CODE_MARKER_RE.search(raw_line)
        if m:
            kind = m.group(1)
            raw_line = raw_line[: m.start()]
            if kind == "++":
                cls += " is-add"
            elif kind == "--":
                cls += " is-del"
            elif kind == "highlight":
                cls += " is-hl"
        clean_lines.append(raw_line)
        line_classes.append(cls)

    highlighted_lines = highlight_code_block_lines(clean_lines, lang)
    rendered_lines = []
    for raw_line, cls, hl_html in zip(clean_lines, line_classes, highlighted_lines):
        if raw_line == "":
            rendered_lines.append(f'<span class="{cls}" data-empty="1"> </span>')
        else:
            rendered_lines.append(f'<span class="{cls}">{hl_html}</span>')

    bar_label = html.escape(title or lang or "code")
    code_inner = "\n".join(rendered_lines)
    return (
        '<div class="code-frame">'
        f'<div class="code-bar"><span class="code-title">{bar_label}</span>'
        '<button type="button" class="code-copy" data-copy-code>copy</button></div>'
        f"<pre><code>{code_inner}</code></pre>"
        "</div>"
    )


def split_table_row(line: str) -> list[str]:
    """Split a GFM pipe table row on `|` while ignoring `|` inside `` `code` `` or `$math$`."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith(r"\|"):
        s = s[:-1]
    cells = []
    cur = []
    in_code = False
    in_math = False
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and (i + 1) < len(s) and s[i + 1] == "|":
            cur.append("|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
            cur.append(ch)
        elif ch == "$" and not in_code:
            in_math = not in_math
            cur.append(ch)
        elif ch == "|" and not in_code and not in_math:
            cells.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
        i += 1
    cells.append("".join(cur).strip())
    return cells


def is_table_sep(line: str) -> bool:
    s = line.strip()
    if not (s.startswith("|") and "|" in s[1:]):
        return False
    cells = split_table_row(s)
    return bool(cells) and all(re.match(r"^:?-{3,}:?$", c) for c in cells)


def unique_heading_id(base_slug: str, used_ids: set[str]) -> str:
    hid = "sec-" + base_slug
    if hid not in used_ids:
        used_ids.add(hid)
        return hid
    k = 2
    while f"{hid}-{k}" in used_ids:
        k += 1
    final = f"{hid}-{k}"
    used_ids.add(final)
    return final


def parse_blocks(lines: list, links_out: list, footnotes: list, toc: list, state: dict) -> str:
    blocks = []
    i = 0
    n = len(lines)
    used_ids = state.setdefault("used_ids", set())

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # 1. Fenced code block (or raw HTML embed via ```html raw)
        if stripped.startswith("```"):
            info = stripped[3:]
            code_lines = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            if re.match(r"^\s*html\s+raw\b", info, re.I):
                blocks.append('<div class="post-embed">\n' + "\n".join(code_lines) + "\n</div>")
            else:
                blocks.append(render_code_block(info, code_lines))
            continue

        # 2. Display math $$ ... $$
        if stripped.startswith("$$"):
            state["has_math"] = True
            if stripped.endswith("$$") and len(stripped) > 4:
                expr = stripped[2:-2].strip()
                blocks.append(f'<div class="math-block">$${html.escape(expr)}$$</div>')
                i += 1
                continue
            math_lines = [stripped[2:]] if len(stripped) > 2 else []
            i += 1
            while i < n and not lines[i].strip().endswith("$$"):
                math_lines.append(lines[i])
                i += 1
            if i < n:
                end_line = lines[i].strip()[:-2]
                if end_line:
                    math_lines.append(end_line)
                i += 1
            expr = "\n".join(math_lines).strip()
            blocks.append(f'<div class="math-block">$${html.escape(expr)}$$</div>')
            continue

        # 3. Collapsible <details>
        if stripped == "<details>":
            i += 1
            summary_raw = "details"
            inner_lines = []
            while i < n and lines[i].strip() != "</details>":
                s_match = re.match(r"^<summary>(.*)</summary>$", lines[i].strip())
                if s_match:
                    summary_raw = s_match.group(1).strip()
                else:
                    inner_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            summary_html = format_inline(summary_raw, links_out, footnotes, state, allow_footnotes=False)
            inner_html = parse_blocks(inner_lines, links_out, footnotes, toc, state)
            blocks.append(
                f'<details class="post-details"><summary>{summary_html}</summary>'
                f"{inner_html}</details>"
            )
            continue

        # 4. Headings (#, ##, ###, ####)
        h_match = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if h_match:
            hashes, heading_raw = h_match.group(1), h_match.group(2).strip()
            level = len(hashes)
            hid = unique_heading_id(slugify(heading_raw), used_ids)
            heading_html = format_inline(heading_raw, links_out, footnotes, state, allow_footnotes=False)
            toc_text = re.sub(r"[`*~]", "", heading_raw)
            if level <= 2:
                toc.append({"id": hid, "text": toc_text})
                blocks.append(f'<h2 id="{hid}">{heading_html}</h2>')
            else:
                blocks.append(f'<h3 id="{hid}">{heading_html}</h3>')
            i += 1
            continue

        # 5. Horizontal divider
        if re.match(r"^(?:---|\*\*\*|\*\s+\*\s+\*)$", stripped):
            blocks.append('<hr class="post-hr">')
            i += 1
            continue

        # 6. Standalone image / diagram figure
        img_match = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", stripped)
        if img_match:
            alt_raw, src_raw = img_match.group(1).strip(), img_match.group(2).strip()
            invert = False
            if src_raw.endswith("#invert"):
                invert = True
                src_raw = src_raw[: -len("#invert")]
            norm_src = normalize_asset_path(src_raw)
            dims = read_image_dimensions(norm_src)
            dim_attrs = f' width="{dims[0]}" height="{dims[1]}"' if dims else ""
            cls_attr = ' class="diagram-invert"' if invert else ""
            cap_html = (
                f"<figcaption>{format_inline(alt_raw, links_out, footnotes, state)}</figcaption>"
                if alt_raw
                else ""
            )
            blocks.append(
                f'<figure class="post-figure">'
                f'<img src="{html.escape(norm_src)}" alt="{html.escape(alt_raw)}"{dim_attrs} loading="lazy"{cls_attr}>'
                f"{cap_html}</figure>"
            )
            i += 1
            continue

        # 7. Blockquote or Callout (> ...)
        if stripped.startswith(">"):
            q_lines = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            alert_match = re.match(r"^\[!(NOTE|WARNING|TIP|IMPORTANT|CAUTION)\]\s*(.*)$", q_lines[0], re.I)
            if alert_match:
                kind = alert_match.group(1).lower()
                custom_title = alert_match.group(2).strip() or kind
                body_html = parse_blocks(q_lines[1:], links_out, footnotes, toc, state)
                blocks.append(
                    f'<aside class="callout callout-{kind}">'
                    f'<div class="callout-title">{html.escape(custom_title)}</div>'
                    f'<div class="callout-body">{body_html}</div>'
                    f"</aside>"
                )
            else:
                cite_html = ""
                if len(q_lines) > 1 and re.match(r"^(?:--|—)\s+", q_lines[-1]):
                    cite_text = re.sub(r"^(?:--|—)\s+", "", q_lines.pop()).strip()
                    cite_html = f"<cite>— {format_inline(cite_text, links_out, footnotes, state)}</cite>"
                body_html = parse_blocks(q_lines, links_out, footnotes, toc, state)
                blocks.append(f'<blockquote class="post-quote">{body_html}{cite_html}</blockquote>')
            continue

        # 8. GFM Pipe Table
        if stripped.startswith("|") and (i + 1) < n and is_table_sep(lines[i + 1]):
            headers = split_table_row(lines[i])
            seps = split_table_row(lines[i + 1])
            aligns = []
            for s_cell in seps:
                if s_cell.startswith(":") and s_cell.endswith(":"):
                    aligns.append("center")
                elif s_cell.endswith(":"):
                    aligns.append("right")
                else:
                    aligns.append("left")
            i += 2
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(split_table_row(lines[i]))
                i += 1

            th_html = "".join(
                f'<th style="text-align:{aligns[idx] if idx < len(aligns) else "left"}">'
                f"{format_inline(cell, links_out, footnotes, state)}</th>"
                for idx, cell in enumerate(headers)
            )
            trs_html = []
            for r in rows:
                tds = "".join(
                    f'<td style="text-align:{aligns[idx] if idx < len(aligns) else "left"}">'
                    f"{format_inline(cell, links_out, footnotes, state)}</td>"
                    for idx, cell in enumerate(r)
                )
                trs_html.append(f"<tr>{tds}</tr>")
            blocks.append(
                f'<div class="table-wrap"><table class="post-table">'
                f"<thead><tr>{th_html}</tr></thead>"
                f'<tbody>{"".join(trs_html)}</tbody>'
                f"</table></div>"
            )
            continue

        # 9. Task List / Bullet List
        if re.match(r"^[-*]\s+", stripped):
            items = []
            is_task = False
            while i < n and re.match(r"^[-*]\s+", lines[i].strip()):
                item_body = re.sub(r"^[-*]\s+", "", lines[i].strip())
                t_match = re.match(r"^\[([ xX])\]\s+(.*)$", item_body)
                if t_match:
                    is_task = True
                    done = t_match.group(1).lower() == "x"
                    text_html = format_inline(t_match.group(2), links_out, footnotes, state)
                    cls = "task-item is-done" if done else "task-item"
                    mark = "✓" if done else ""
                    sr_state = "completed: " if done else "pending: "
                    items.append(
                        f'<li class="{cls}"><span class="task-box" aria-hidden="true">{mark}</span>'
                        f'<span class="sr-only">{sr_state}</span>'
                        f'<span class="task-text">{text_html}</span></li>'
                    )
                else:
                    items.append(f"<li>{format_inline(item_body, links_out, footnotes, state)}</li>")
                i += 1
            list_cls = "task-list" if is_task else "post-ul"
            blocks.append(f'<ul class="{list_cls}">{"".join(items)}</ul>')
            continue

        # 10. Ordered List
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                item_body = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                items.append(f"<li>{format_inline(item_body, links_out, footnotes, state)}</li>")
                i += 1
            blocks.append(f'<ol class="post-ol">{"".join(items)}</ol>')
            continue

        # 11. Paragraph
        para_lines = []
        while i < n:
            cur = lines[i].strip()
            if (
                not cur
                or cur.startswith(("```", "$$", ">", "<details>"))
                or re.match(r"^#{1,4}\s+", cur)
                or re.match(r"^(?:---|\*\*\*|\*\s+\*\s+\*)$", cur)
                or re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", cur)
                or re.match(r"^[-*]\s+", cur)
                or re.match(r"^\d+\.\s+", cur)
                or (cur.startswith("|") and (i + 1) < n and is_table_sep(lines[i + 1]))
            ):
                break
            para_lines.append(cur)
            i += 1
        para_text = " ".join(para_lines)
        if para_text:
            blocks.append(f"<p>{format_inline(para_text, links_out, footnotes, state)}</p>")

    return "\n".join(blocks)


def extract_excerpt(raw_body: str) -> str:
    for line in raw_body.splitlines():
        s = line.strip()
        if not s or s.startswith(("#", "```", ">", "!", "|", "-", "<", "$$")):
            continue
        clean = extract_balanced_footnotes(s, lambda _: "")
        clean = re.sub(r"\[\[([^\]|]+\|)?([^\]]+)\]\]", r"\2", clean)
        clean = extract_markdown_links(clean, lambda lbl, _: lbl)
        clean = re.sub(r"==", "", clean)
        clean = re.sub(r"[`*~]", "", clean).strip()
        if clean:
            return clean[:220] + ("…" if len(clean) > 220 else "")
    return "Notes by Franta Čech."


def render_markdown(md: str):
    links_out = []
    footnotes = []
    toc = []
    state = {"has_math": False, "used_ids": set()}

    html_body = parse_blocks(md.splitlines(), links_out, footnotes, toc, state)

    fn_items = []
    for idx, raw_fn in enumerate(footnotes, 1):
        formatted = format_footnote_inline(raw_fn, links_out)
        fn_items.append(
            f'<li id="fn-{idx}">{formatted} '
            f'<a href="#fnref-{idx}" class="fn-back" data-fn-back="{idx}" aria-label="Back to reference {idx}">↩</a></li>'
        )

    return html_body, fn_items, toc, sorted(set(links_out)), state["has_math"]


def prefix_relative_urls(fragment: str, prefix: str) -> str:
    def repl(m):
        attr, val = m.group(1), m.group(2)
        if val.startswith(("http://", "https://", "mailto:", "data:", "#")):
            return m.group(0)
        return f'{attr}="{prefix}{val}"'

    return re.sub(r'\b(src|href)="([^"]+)"', repl, fragment)


def render_hero_static(note: dict, prefix: str) -> str:
    if note.get("collage"):
        dims = note.get("collage_dims")
        dim_attrs = f' width="{dims[0]}" height="{dims[1]}"' if dims else ""
        return f'<figure class="post-hero"><img src="{prefix}{html.escape(note["collage"])}" alt=""{dim_attrs}></figure>'
    if note.get("demo") == "elf":
        return (
            '<figure class="post-demo" aria-label="ELF header diff demo">'
            '<div class="demo-bar"><span>binfmt_elf.c vs readelf</span><span>x86_64</span></div>'
            "<pre><code>00000000: <mark>7f45 4c46</mark> 0201 0100 0000 0000  .ELF........\n"
            "00000020: 4000 0000 0000 0000 <del>ffff ffff</del>  @.......e_shoff\n"
            "$ readelf -h ./sample   →  error: section table out of bounds\n"
            "$ ./sample              →  execve() ok (pid 4182)</code></pre>"
            "</figure>"
        )
    return ""


NOSCRIPT_STYLE = """  <noscript>
    <style>
      .home-shell #view-posts[hidden],
      .home-shell #view-contact[hidden] {
        display: block !important;
        margin-top: 2.25rem;
        padding-top: 1.5rem;
        border-top: 1px solid var(--rule);
      }
      #theme-toggle, .hotspot, .sentence-tag { display: none !important; }
    </style>
  </noscript>"""


def prefix_shell_urls(fragment: str, prefix: str) -> str:
    def repl(m):
        attr, val = m.group(1), m.group(2)
        if val.startswith(("http://", "https://", "mailto:", "data:")):
            return m.group(0)
        if val == "./":
            return f'{attr}="{prefix}"'
        return f'{attr}="{prefix}{val}"'

    return re.sub(r'\b(src|href)="([^"]+)"', repl, fragment)


def extract_root_shell_parts(idx_html: str | None, prefix: str = "../../") -> dict | None:
    if not idx_html:
        return None
    hm = re.search(
        r'(<div class="home-shell" id="home-shell">.*?</div>)\s*(?:<!--[^>]*-->\s*)?<div class="mix-post-shell"',
        idx_html,
        flags=re.S,
    )
    fm = re.search(r'(<footer class="corner-meta">.*?</footer>)', idx_html, flags=re.S)
    cm = re.search(r'(<figure class="collage" id="main-collage">.*?</figure>)', idx_html, flags=re.S)
    if not (hm and fm and cm):
        return None
    home_shell = prefix_shell_urls(hm.group(1), prefix).replace(
        '<div class="home-shell" id="home-shell">',
        '<div class="home-shell" id="home-shell" hidden>',
        1,
    )
    return {
        "home_shell": home_shell,
        "footer": prefix_shell_urls(fm.group(1), prefix),
        "collage": prefix_shell_urls(cm.group(1), prefix),
    }


def build_static_post_page(
    note: dict,
    all_notes: list,
    latest_editorial: dict | None,
    shell_parts: dict | None = None,
) -> str:
    prefix = "../../"
    title_esc = html.escape(note["title"])
    desc_esc = html.escape(note["excerpt"])
    canonical_url = f"{SITE_URL}/posts/{note['slug']}/"

    if note.get("has_math"):
        katex_head = (
            f'\n  <link rel="stylesheet" href="{KATEX_CSS_URL}" integrity="{KATEX_CSS_SRI}" crossorigin="anonymous" data-katex-css="1">'
            f'\n  <script defer src="{KATEX_JS_URL}" integrity="{KATEX_JS_SRI}" crossorigin="anonymous"></script>'
            f'\n  <script defer src="{KATEX_AUTORENDER_URL}" integrity="{KATEX_AUTORENDER_SRI}" crossorigin="anonymous"></script>'
        )
    else:
        katex_head = ""

    custom_style_head = (
        f'\n  <link rel="stylesheet" href="{prefix}{html.escape(note["style"])}" data-post-style="{html.escape(note["slug"])}">'
        if note.get("style")
        else ""
    )
    custom_script_tail = (
        f'\n  <script defer src="{prefix}{html.escape(note["script"])}" data-post-script="{html.escape(note["slug"])}"></script>'
        if note.get("script")
        else ""
    )

    if note["toc"]:
        toc_items = "".join(
            f'<li><a href="#{html.escape(h["id"])}" data-toc-jump="{html.escape(h["id"])}">'
            f'{html.escape(h["text"].lower())}</a></li>'
            for h in note["toc"]
        )
        toc_html = f'<div class="toc-sticky"><div class="toc-label">contents</div><ul>{toc_items}</ul></div>'
    else:
        toc_html = ""

    footnotes_html = (
        f'<section class="end-footnotes" aria-label="Footnotes"><ol>{"".join(note["footnotes"])}</ol></section>'
        if note["footnotes"]
        else ""
    )

    tags_html = "".join(
        f'<button type="button" class="bottom-tag" data-jump-tag="{html.escape(t)}">#{html.escape(t)}</button>'
        for t in note["tags"]
    )

    if note["related"]:
        rel_items = "".join(
            f'<li><span class="post-date">{html.escape(format_short_date(r["date"]))}</span>'
            f'<a href="{prefix}posts/{html.escape(r["slug"])}/" data-open-note="{html.escape(r["slug"])}">'
            f'{html.escape(r["title"])}</a>'
            f'<span class="post-read">{html.escape(r["read"])}</span></li>'
            for r in note["related"]
        )
        related_html = f'<aside class="also-like"><div class="also-title">you might also like</div><ul>{rel_items}</ul></aside>'
    else:
        related_html = ""

    body_html = prefix_relative_urls(note["html"], prefix)
    hero_html = render_hero_static(note, prefix)

    meta_parts = [html.escape(p) for p in (note.get("date_long"), note.get("read_long")) if p]
    meta_html = f'<div class="post-meta">{" &nbsp;·&nbsp; ".join(meta_parts)}</div>' if meta_parts else ""
    bottom_tags_block = f'<div class="bottom-tags">{tags_html}</div>' if tags_html else ""

    if shell_parts:
        home_shell_block = shell_parts["home_shell"]
        footer_block = shell_parts["footer"]
        collage_block = shell_parts["collage"]
    else:
        visible_for_list = [n for n in all_notes if not n.get("unlisted")]
        if visible_for_list:
            list_rows = "".join(
                f'<li><span class="post-date">{html.escape(format_short_date(n["date"]))}</span>'
                f'<a href="{prefix}posts/{html.escape(n["slug"])}/" data-open-note="{html.escape(n["slug"])}">'
                f'{html.escape(n["title"])}</a>'
                f'<span class="post-read">{html.escape(n["read"] or "")}</span></li>'
                for n in visible_for_list
            )
        else:
            list_rows = '<li class="post-empty">no posts yet.</li>'
        if latest_editorial:
            latest_clause_html = (
                f'<span id="latest-note-clause"> — most recently I wrote about '
                f'<a href="../../posts/{html.escape(latest_editorial["slug"])}/" id="latest-note-link" class="inline-latest">'
                f'{html.escape(latest_editorial["title"].lower())}</a></span>'
            )
        else:
            latest_clause_html = '<span id="latest-note-clause" hidden></span>'
        home_shell_block = f"""<div class="home-shell" id="home-shell" hidden>
        <header class="identity">
          <h1 class="name"><a href="../../" id="home-reset" class="brand-morph">Franta Čech</a></h1>
          <nav class="links" aria-label="Primary sections">
            <a href="../../#view-posts" data-tab="posts" data-vt="nav-posts">[posts]</a>
            <a href="../../#view-contact" data-tab="contact" data-vt="nav-contact">[contact]</a>
          </nav>
        </header>
        <section class="stage-area">
          <div class="view" id="view-home"><p class="intro">CS student into offensive security, AI internals, and wandering. I keep technical writeups, half-formed ideas, and notes on art together here{latest_clause_html}.</p></div>
          <div class="view" id="view-posts" hidden><ul class="post-list" id="post-list">{list_rows}</ul></div>
          <div class="view" id="view-contact" hidden></div>
        </section>
      </div>"""
        footer_block = """<footer class="corner-meta">
        <a href="../../rss.xml">[rss]</a>
        <span class="coords">prague · 50.08°n</span>
      </footer>"""
        collage_block = """<figure class="collage" id="main-collage">
      <div class="hearth-glow" aria-hidden="true"></div>
      <img src="../../me-transparent.webp" alt="" width="3020" height="2520" decoding="async" fetchpriority="high">
      <div class="collage-dither" aria-hidden="true"></div>
    </figure>"""

    return f"""<!DOCTYPE html>
<html lang="en" data-site-root="../../" data-initial-post="{html.escape(note['slug'])}">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title_esc} · Franta Čech</title>
  <meta name="description" content="{desc_esc}">
  <link rel="canonical" href="{html.escape(canonical_url)}">
  <meta property="og:title" content="{title_esc} · Franta Čech">
  <meta property="og:description" content="{desc_esc}">
  <meta property="og:url" content="{html.escape(canonical_url)}">
  <meta property="og:type" content="article">
  <link rel="icon" type="image/svg+xml" href="../../favicon.svg">
  <link rel="alternate" type="application/rss+xml" title="Franta Čech" href="../../rss.xml">
  <script>
    (function () {{
      var saved = localStorage.getItem('fc-theme');
      var prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
      document.documentElement.dataset.theme = saved || (prefersDark ? 'dark' : 'light');
    }})();
  </script>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=Newsreader:ital,opsz,wght@0,6..72,400;0,6..72,500;1,6..72,400&display=swap" rel="stylesheet">{katex_head}
  <link rel="stylesheet" href="../../style.css">{custom_style_head}
{NOSCRIPT_STYLE}
</head>
<body>
  <!-- AWCY? -->
  <div class="layout in-post" id="layout">
    <main class="left-pane">
      {home_shell_block}

      <div class="mix-post-shell" id="post-shell">
        <div class="mix-stage">
          <aside class="left-toc" id="article-toc" aria-label="Contents">{toc_html}</aside>

          <div class="mix-center">
            <header class="standalone-bar">
              <a href="../../" class="brand-crumb brand-morph" id="post-home-link">Franta Čech</a>
              <nav class="standalone-nav" aria-label="Article navigation">
                <a href="../../#view-posts" class="nav-btn" id="post-back-posts" data-vt="nav-posts">[← posts]</a>
                <a href="../../#view-contact" class="nav-btn" id="post-go-contact" data-vt="nav-contact">[contact]</a>
              </nav>
            </header>

            <article class="standalone-article" id="standalone-article">
              <header class="article-head">
                <h1>{title_esc}</h1>
                {meta_html}
              </header>
              {hero_html}
              <div class="post-body">{body_html}</div>
              {footnotes_html}
              <div class="bottom-meta-row">
                {bottom_tags_block}
                <a class="raw-link" href="../../posts/{html.escape(note['slug'])}.md" target="_blank" rel="noopener">[raw]</a>
              </div>
              <p class="post-feedback">Questions or feedback? Reach out at <a href="mailto:fr.cech@proton.me">fr.cech@proton.me</a>.</p>
              {related_html}
            </article>
          </div>
        </div>
      </div>

      {footer_block}
    </main>

    {collage_block}
  </div>

  <script src="../../vault/vault-data.js"></script>
  <script src="../../app.js"></script>{custom_script_tail}
</body>
</html>
"""


def parse_rfc2822_date(ym: str) -> str:
    try:
        parts = [int(p) for p in ym.split("-")]
        year = parts[0]
        month = parts[1] if len(parts) > 1 else 1
        day = parts[2] if len(parts) > 2 else 1
        dt = datetime.datetime(year, month, day, 12, 0, tzinfo=datetime.timezone.utc)
    except Exception:
        dt = datetime.datetime(2026, 1, 1, 12, 0, tzinfo=datetime.timezone.utc)
    return email.utils.format_datetime(dt)


def build_rss_xml(notes: list) -> str:
    feed_notes = [n for n in notes if not n.get("showcase") and not n.get("unlisted")]
    items = []
    for n in feed_notes:
        url = f"{SITE_URL}/posts/{n['slug']}/"
        pub_date = parse_rfc2822_date(n["date"])
        items.append(
            "    <item>\n"
            f"      <title>{html.escape(n['title'])}</title>\n"
            f"      <link>{html.escape(url)}</link>\n"
            f'      <guid isPermaLink="true">{html.escape(url)}</guid>\n'
            f"      <pubDate>{pub_date}</pubDate>\n"
            f"      <description>{html.escape(n['excerpt'])}</description>\n"
            "    </item>"
        )
    last_build = parse_rfc2822_date(feed_notes[0]["date"]) if feed_notes else parse_rfc2822_date("2026-01-01")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        "    <title>Franta Čech</title>\n"
        f"    <link>{html.escape(SITE_URL)}/</link>\n"
        f'    <atom:link href="{html.escape(SITE_URL)}/rss.xml" rel="self" type="application/rss+xml"/>\n'
        "    <description>Research, cybersecurity writeups, XAI, and other ideas.</description>\n"
        "    <language>en</language>\n"
        f"    <lastBuildDate>{last_build}</lastBuildDate>\n"
        + "\n".join(items)
        + "\n  </channel>\n</rss>\n"
    )


def clean_stale_generated_posts(posts_dir: str, active_slugs: set[str]) -> None:
    if not os.path.isdir(posts_dir):
        return
    for entry in os.listdir(posts_dir):
        full = os.path.join(posts_dir, entry)
        if os.path.isfile(full) and entry.endswith(".md"):
            slug = entry[:-3]
            if slug not in active_slugs:
                os.remove(full)
        elif os.path.isdir(full) and entry not in active_slugs:
            idx_file = os.path.join(full, "index.html")
            if os.path.isfile(idx_file):
                with open(idx_file, "r", encoding="utf-8", errors="ignore") as f:
                    head = f.read(512)
                if 'data-initial-post="' in head:
                    shutil.rmtree(full)


def main():
    notes = []
    raw_files = {}

    for path in sorted(glob.glob(os.path.join(VAULT_DIR, "*.md"))):
        slug = os.path.splitext(os.path.basename(path))[0]
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read()
        raw_files[slug] = path
        meta, body = parse_frontmatter(raw)
        html_body, fn_items, toc, out_links, has_math = render_markdown(body)
        est_short, est_long = estimate_read_time(body)
        read_short = meta["read"] or est_short
        read_long = meta["read_long"] or (meta["read"] if meta["read"] else est_long)
        norm_collage = normalize_asset_path(meta["collage"])
        collage_dims = read_image_dimensions(norm_collage) if norm_collage else None
        norm_script = normalize_asset_path(meta["script"])
        norm_style = normalize_asset_path(meta["style"])

        notes.append({
            "slug": slug,
            "title": meta["title"] or slug,
            "date": meta["date"],
            "date_short": format_short_date(meta["date"]),
            "date_long": meta["date_long"] or meta["date"],
            "tags": meta["tags"],
            "read": read_short,
            "read_long": read_long,
            "collage": norm_collage,
            "collage_dims": list(collage_dims) if collage_dims else None,
            "demo": meta["demo"],
            "script": norm_script,
            "style": norm_style,
            "showcase": meta["showcase"],
            "unlisted": meta["unlisted"],
            "has_math": has_math,
            "excerpt": extract_excerpt(body),
            "toc": toc,
            "footnotes": fn_items,
            "links": out_links,
            "related": [],
            "html": html_body,
        })

    # Deterministic sort: newest date first, alphabetical slug tie-breaker
    notes.sort(key=lambda n: (n["date"], n["slug"]), reverse=True)

    # Score "you might also like":
    # 1. Incoming backlinks / linkers (`n` is linked FROM `other`) get highest priority (+6)
    # 2. Outgoing wikilinks (`n` links TO `other`) get second priority (+4)
    # 3. Shared tags (+2 each)
    for n in notes:
        scored = []
        for other in notes:
            if other["slug"] == n["slug"] or other.get("unlisted"):
                continue
            if not n.get("showcase") and other.get("showcase"):
                continue
            score = 0
            if n["slug"] in other["links"]:
                score += 6
            if other["slug"] in n["links"]:
                score += 4
            shared = set(n["tags"]) & set(other["tags"])
            score += len(shared) * 2
            if score > 0:
                scored.append((score, other["date"], other["slug"], other))
        scored.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
        n["related"] = [
            {
                "slug": item[3]["slug"],
                "title": item[3]["title"],
                "date": item[3]["date"],
                "date_short": item[3]["date_short"],
                "read": item[3]["read"],
            }
            for item in scored[:2]
        ]

    # Include unlisted notes (flagged `"unlisted": true`) in VAULT_NOTES so direct
    # visits + Browser Back hydration work seamlessly while UI lists filter them out.
    out_js_path = os.path.join(VAULT_DIR, "vault-data.js")
    with open(out_js_path, "w", encoding="utf-8") as f:
        f.write("window.VAULT_NOTES = " + json.dumps(notes, ensure_ascii=False, indent=2) + ";\n")

    visible_notes = [n for n in notes if not n.get("unlisted")]

    if os.path.isdir(SITE_DIR):
        latest_editorial = next((n for n in visible_notes if not n.get("showcase")), None)

        # 1. Update root index.html first so it serves as the single source of truth for shell markup
        idx_html = None
        root_index = os.path.join(SITE_DIR, "index.html")
        if os.path.isfile(root_index):
            with open(root_index, "r", encoding="utf-8") as rf:
                idx_html = rf.read()
            if visible_notes:
                static_rows = "".join(
                    f'<li><span class="post-date">{html.escape(format_short_date(n["date"]))}</span>'
                    f'<a href="posts/{html.escape(n["slug"])}/" data-open-note="{html.escape(n["slug"])}">'
                    f'{html.escape(n["title"])}</a>'
                    f'<span class="post-read">{html.escape(n["read"] or "")}</span></li>'
                    for n in visible_notes
                )
            else:
                static_rows = '<li class="post-empty">no posts yet.</li>'
            idx_html = re.sub(
                r'(<ul class="post-list" id="post-list">).*?(</ul>)',
                lambda m: m.group(1) + static_rows + m.group(2),
                idx_html,
                flags=re.S,
            )
            if latest_editorial:
                root_latest_clause = (
                    f'<span id="latest-note-clause"> — most recently I wrote about\n'
                    f'              <a href="posts/{html.escape(latest_editorial["slug"])}/" id="latest-note-link" class="inline-latest">'
                    f'{html.escape(latest_editorial["title"].lower())}</a></span>'
                )
            else:
                root_latest_clause = '<span id="latest-note-clause" hidden></span>'
            idx_html = re.sub(
                r'<span id="latest-note-clause"[^>]*>.*?</span>',
                lambda _: root_latest_clause,
                idx_html,
                flags=re.S,
            )
            with open(root_index, "w", encoding="utf-8") as wf:
                wf.write(idx_html)

        shell_parts = extract_root_shell_parts(idx_html, prefix="../../")

        # 2. Build/update static post pages while preserving any hand-crafted non-vault directories
        posts_dir = os.path.join(SITE_DIR, "posts")
        os.makedirs(posts_dir, exist_ok=True)
        clean_stale_generated_posts(posts_dir, {n["slug"] for n in notes})

        for n in notes:
            slug = n["slug"]
            shutil.copyfile(raw_files[slug], os.path.join(posts_dir, f"{slug}.md"))
            slug_dir = os.path.join(posts_dir, slug)
            os.makedirs(slug_dir, exist_ok=True)
            page_html = build_static_post_page(n, visible_notes, latest_editorial, shell_parts=shell_parts)
            with open(os.path.join(slug_dir, "index.html"), "w", encoding="utf-8") as pf:
                pf.write(page_html)

        rss_path = os.path.join(SITE_DIR, "rss.xml")
        with open(rss_path, "w", encoding="utf-8") as xf:
            xf.write(build_rss_xml(notes))

    print(f"Synced {len(notes)} notes ({len(visible_notes)} listed) -> {out_js_path} + static site in {SITE_DIR}")


if __name__ == "__main__":
    main()
