"""Build docs/InsureWise-Study-Guide.pdf: every study chapter, the architecture documents,
every README, and the full source code, in one navigable PDF.

Run it through scripts/build-study-pdf.ps1, which prepares the tools (a venv with the
packages in scripts/study_pdf/requirements.txt, and mermaid via npm).

How it works:
    1. Collect the documents (Markdown) and the source files (``git ls-files``).
    2. Convert Markdown to HTML (Python-Markdown + Pygments). Mermaid blocks become
       <pre class="mermaid"> elements; links between files become links inside the PDF.
    3. Open the HTML in headless Edge or Chrome through the Chrome DevTools Protocol and let
       mermaid.js draw the diagrams (failures are reported, not hidden).
    4. Print to PDF with page-number footers and bookmarks. Read the bookmarks with pypdf to
       learn the page of every section, write those numbers into the contents, print again.
"""

import argparse
import base64
import contextlib
import html
import json
import re
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import markdown
import websocket
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_by_name, get_lexer_for_filename
from pygments.util import ClassNotFound
from pypdf import PdfReader

REPO = Path(__file__).resolve().parent.parent
TOOLS = REPO / "scripts" / "study_pdf"
BUILD_DIR = TOOLS / "build"
DEFAULT_OUTPUT = REPO / "docs" / "InsureWise-Study-Guide.pdf"
MERMAID_JS = TOOLS / "node_modules" / "mermaid" / "dist" / "mermaid.min.js"

BROWSER_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
)

# Files that are not source code (binary, generated, or rendered elsewhere in the PDF).
SKIP_SUFFIXES = {".md", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg", ".db", ".eml"}
SKIP_NAMES = {"package-lock.json"}
SKIP_PREFIXES = ("docs/", ".claude/")

MD_EXTENSIONS = ["extra", "sane_lists", "toc", "codehilite"]
MD_CONFIG = {"codehilite": {"css_class": "hl", "guess_lang": False}}

PAPER = {"paperWidth": 8.27, "paperHeight": 11.69}  # A4 in inches
MARGINS = {"marginTop": 0.55, "marginBottom": 0.65, "marginLeft": 0.6, "marginRight": 0.6}
FOOTER_TEMPLATE = (
    '<div style="font-size:7.5px;width:100%;padding:0 0.6in;color:#6b7280;'
    'font-family:Segoe UI,Arial,sans-serif;display:flex;justify-content:space-between">'
    "<span>{title}</span>"
    '<span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>'
)
FOOTER = FOOTER_TEMPLATE.format(title="InsureWise Study Guide")


# --------------------------------------------------------------------------- collecting
@dataclass
class Doc:
    path: Path
    doc_id: str
    part: int
    title: str = ""
    html: str = ""


@dataclass
class SourceFile:
    rel: str  # repo-relative POSIX path
    group: str
    order: tuple
    anchor: str


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def registered_services() -> list[str]:
    """Service names in registry order, read from scripts/_common.ps1 (the single list)."""
    text = (REPO / "scripts" / "_common.ps1").read_text(encoding="utf-8")
    return re.findall(r"Name = '([a-z-]+)'", text)


def collect_documents() -> list[Doc]:
    services = registered_services()
    parts: list[tuple[int, list[Path]]] = [
        (1, sorted((REPO / "docs" / "study").glob("*.md"))),
        (
            2,
            [
                REPO / "docs" / "architecture.md",
                REPO / "docs" / "smart-search" / "architecture.md",
                REPO / "docs" / "smart-search" / "plan.md",
                *sorted((REPO / "docs" / "adr").glob("[0-9]*.md")),
                REPO / "CLAUDE.md",
                REPO / "SKILLS.md",
                *sorted((REPO / ".claude" / "skills").glob("*/SKILL.md")),
            ],
        ),
        (
            3,
            [
                REPO / "README.md",
                REPO / "libs" / "insurewise-common" / "README.md",
                *[REPO / "services" / name / "README.md" for name in services],
                REPO / "frontend" / "README.md",
                REPO / "docs" / "api" / "README.md",
            ],
        ),
    ]
    docs = []
    for part, paths in parts:
        for path in paths:
            if path.exists():
                rel = path.relative_to(REPO).as_posix()
                docs.append(Doc(path=path, doc_id="doc-" + slug(rel), part=part))
    return docs


def collect_sources() -> list[SourceFile]:
    """Every tracked or committable file (git decides, so .gitignore is respected)."""
    git = shutil.which("git")
    if git is None:
        raise SystemExit("git is required (it decides which files belong to the project)")
    listed = subprocess.run(  # noqa: S603 - fixed arguments, git resolved to a full path
        [git, "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    services = registered_services()
    files = []
    for rel in sorted(set(listed)):
        path = REPO / rel
        name = path.name
        if (
            not path.is_file()
            or rel.startswith(SKIP_PREFIXES)
            or path.suffix.lower() in SKIP_SUFFIXES
            or name in SKIP_NAMES
        ):
            continue
        group, order = _group_of(rel, services)
        files.append(SourceFile(rel=rel, group=group, order=order, anchor="src-" + slug(rel)))
    return sorted(files, key=lambda f: f.order)


def _group_of(rel: str, services: list[str]) -> tuple[str, tuple]:
    """Book order: root config, scripts, shared library, services (registry order), frontend."""
    parts = rel.split("/")
    if len(parts) == 1 or parts[0] in ("docker", ".github"):
        return "Repository root, Docker and CI", (0, 0, rel)
    if parts[0] == "scripts":
        return "Scripts", (1, 0, rel)
    if parts[0] == "libs":
        return "Shared library: insurewise-common", (2, _rank(parts[2:]), rel)
    if parts[0] == "services" and parts[1] in services:
        index = services.index(parts[1])
        return f"Service: {parts[1]}", (3 + index, _rank(parts[2:]), rel)
    if parts[0] == "frontend":
        rank = 0 if len(parts) == 2 else 2 if (".test." in rel or "/test/" in rel) else 1
        return "Frontend", (100, rank, rel)
    return "Data and other files", (200, 0, rel)


def _rank(inner: list[str]) -> int:
    """Inside a component: top-level files, then app/src code, then migrations, then tests."""
    if len(inner) <= 1:
        return 0
    return {"app": 1, "src": 1, "alembic": 2, "tests": 3}.get(inner[0], 1)


# --------------------------------------------------------------------------- markdown
def strip_front_matter(text: str) -> str:
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            return text[end + 5 :]
    return text


def expand_details(text: str) -> str:
    """<details> hides content on screen; on paper, show it (the check-yourself answers)."""
    text = re.sub(r"<details>\s*<summary>(.*?)</summary>", r"\n\n**\1**\n\n", text, flags=re.S)
    return text.replace("</details>", "\n")


def demote_headings(body: str) -> str:
    """Parts are <h1>, so a document's own headings move one level down (h1 -> h2...)."""
    return re.sub(r"<(/?)h([1-5])\b", lambda m: f"<{m.group(1)}h{int(m.group(2)) + 1}", body)


def convert_markdown(doc: Doc, doc_ids: dict[str, str], source_anchors: dict[str, str]) -> None:
    text = expand_details(strip_front_matter(doc.path.read_text(encoding="utf-8")))
    match = re.search(r"^#\s+(.+)$", text, flags=re.M)
    doc.title = match.group(1).strip() if match else doc.path.name

    # Mermaid blocks are set aside (placeholders) so Markdown never touches them.
    diagrams: list[str] = []

    def stash(m: re.Match) -> str:
        diagrams.append(m.group(1))
        return f"\n\nMERMAIDBLOCK{len(diagrams) - 1}\n\n"

    text = re.sub(r"^```mermaid[ \t]*\n(.*?)^```[ \t]*$", stash, text, flags=re.M | re.S)
    body = markdown.markdown(text, extensions=MD_EXTENSIONS, extension_configs=MD_CONFIG)
    for i, code in enumerate(diagrams):
        source = html.escape(doc.path.relative_to(REPO).as_posix())
        body = body.replace(
            f"<p>MERMAIDBLOCK{i}</p>",
            f'<pre class="mermaid" data-source="{source}">{html.escape(code)}</pre>',
        )

    body = demote_headings(body)
    # Heading ids repeat across documents ("check-yourself"): prefix them per document.
    body = re.sub(r'id="([^"]+)"', lambda m: f'id="{doc.doc_id}--{m.group(1)}"', body)
    body = re.sub(r'href="#([^"]+)"', lambda m: f'href="#{doc.doc_id}--{m.group(1)}"', body)
    body = _rewrite_links(body, doc, doc_ids, source_anchors)
    doc.html = body


def _rewrite_links(
    body: str, doc: Doc, doc_ids: dict[str, str], source_anchors: dict[str, str]
) -> str:
    """Relative links to other files become links INSIDE the PDF (or plain text)."""

    def fix(m: re.Match) -> str:
        href, attrs, label = m.group(1), m.group(2), m.group(3)
        if href.startswith(("http:", "https:", "mailto:", "#")):
            return m.group(0)
        target, _, fragment = href.partition("#")
        target = re.sub(r":\d+(-\d+)?$", "", target)  # "file.py:42" -> "file.py"
        try:
            rel = (doc.path.parent / target).resolve().relative_to(REPO).as_posix()
        except ValueError:
            return f"<span>{label}</span>"
        if rel in doc_ids:
            anchor = doc_ids[rel] + (f"--{fragment}" if fragment else "")
            return f'<a href="#{anchor}"{attrs}>{label}</a>'
        if rel in source_anchors:
            return f'<a href="#{source_anchors[rel]}"{attrs}>{label}</a>'
        return f"<span>{label}</span>"

    return re.sub(r'<a href="([^"]+)"([^>]*)>(.*?)</a>', fix, body, flags=re.S)


# --------------------------------------------------------------------------- source code
def lexer_for(path: Path, code: str):
    name = path.name
    special = {
        "Dockerfile": "docker",
        ".gitignore": "text",
        ".dockerignore": "text",
        ".gitattributes": "text",
        ".editorconfig": "ini",
        ".env.example": "bash",
        ".prettierrc.json": "json",
        ".prettierignore": "text",
    }
    if name in special:
        return get_lexer_by_name(special[name])
    if name.endswith(".template"):
        return get_lexer_by_name("nginx")
    try:
        return get_lexer_for_filename(name, code)
    except ClassNotFound:
        return TextLexer()


def render_sources(files: list[SourceFile]) -> tuple[str, list[tuple[str, str]], int]:
    """HTML for Part IV, the (group title, anchor) list for the contents, and total lines."""
    formatter = HtmlFormatter(cssclass="hl", linenos="inline")
    chunks, groups, total = [], [], 0
    current = None
    for f in files:
        if f.group != current:
            current = f.group
            anchor = "grp-" + slug(f.group)
            groups.append((f.group, anchor))
            chunks.append(f'<h2 class="group" id="{anchor}">{html.escape(f.group)}</h2>')
        code = (REPO / f.rel).read_text(encoding="utf-8", errors="replace")
        lines = code.count("\n") + (0 if code.endswith("\n") or not code else 1)
        total += lines
        chunks.append(
            f'<h3 class="file" id="{f.anchor}">{html.escape(f.rel)}</h3>'
            f'<div class="listing">{highlight(code, lexer_for(REPO / f.rel, code), formatter)}'
            f'<p class="file-meta">{lines} lines</p></div>'
        )
    return "\n".join(chunks), groups, total


# --------------------------------------------------------------------------- the book
PART_TITLES = {
    1: ("Part I — Study guide", "One chapter per build phase: what each file does, and why."),
    2: ("Part II — Architecture and decisions", "The architecture, every ADR, and the rules."),
    3: ("Part III — Component READMEs", "How to run and use each component on its own."),
    4: ("Part IV — Source code", "Every source, config, migration and test file, in order."),
}


def toc_entries(docs: list[Doc], groups: list[tuple[str, str]]) -> list[tuple[str, str, str]]:
    """(css class, title, anchor) in reading order. Titles must match the PDF bookmarks."""
    entries = []
    for part in (1, 2, 3):
        entries.append(("toc-part", PART_TITLES[part][0], f"part-{part}"))
        entries += [("toc-doc", d.title, d.doc_id) for d in docs if d.part == part]
    if groups:
        entries.append(("toc-part", PART_TITLES[4][0], "part-4"))
        entries += [("toc-group", title, anchor) for title, anchor in groups]
    return entries


def inline_text(title: str) -> str:
    """A Markdown heading as display text: `code` -> code, **bold** -> bold."""
    return re.sub(r"[`*_]", "", title)


def build_html(docs, sources_html, groups, stats, page_numbers=None) -> str:
    entries = toc_entries(docs, groups)
    toc_items = []
    for i, (css, title, anchor) in enumerate(entries):
        page = str(page_numbers[i]) if page_numbers and page_numbers[i] else "…"
        toc_items.append(
            f'<li class="{css}"><a href="#{anchor}">{html.escape(inline_text(title))}</a>'
            f'<span class="pg">{page}</span></li>'
        )

    body = [
        '<section class="cover">',
        '<p class="logo">✓ InsureWise</p>',
        '<h1 class="title">Study Guide</h1>',
        '<p class="subtitle">A microservices insurance platform for the Indian market, '
        "explained file by file: what every part does, why it is built that way, and the "
        "concepts behind it.</p>",
        f'<p class="stats">Generated {stats["date"]} · {stats["chapters"]} chapters · '
        f"{stats['adrs']} decision records · {stats['files']} source files · "
        f"{stats['lines']:,} lines of code</p>",
        '<p class="stats">A learning project. All insurers, products, vehicles and people are '
        "fictional; payments are simulated.</p>",
        "</section>",
        '<nav class="toc"><h1>Contents</h1><ol>',
        *toc_items,
        "</ol></nav>",
    ]
    for part in (1, 2, 3):
        title, intro = PART_TITLES[part]
        body.append(f'<h1 class="part" id="part-{part}">{html.escape(title)}</h1>')
        body.append(f'<p class="part-intro">{html.escape(intro)}</p>')
        for d in (d for d in docs if d.part == part):
            rel = html.escape(d.path.relative_to(REPO).as_posix())
            # The path line goes after the document's first heading (its title).
            with_path = re.sub(r"(</h2>)", rf'\1<p class="doc-path">{rel}</p>', d.html, count=1)
            body.append(f'<section class="doc" id="{d.doc_id}">{with_path}</section>')
    if sources_html:
        title, intro = PART_TITLES[4]
        body.append(f'<h1 class="part" id="part-4">{html.escape(title)}</h1>')
        body.append(f'<p class="part-intro">{html.escape(intro)}</p>')
        body.append(sources_html)

    css = HtmlFormatter(cssclass="hl").get_style_defs(".hl") + "\n"
    css += (TOOLS / "style.css").read_text(encoding="utf-8")
    script = """
window.mermaidErrors = [];
mermaid.initialize({ startOnLoad: false, theme: 'neutral', securityLevel: 'strict',
                     fontFamily: 'Segoe UI, Arial, sans-serif' });
window.mermaidDone = (async () => {
  const nodes = [...document.querySelectorAll('pre.mermaid')];
  for (const node of nodes) {
    const code = node.textContent;
    try {
      await mermaid.run({ nodes: [node] });
    } catch (error) {
      // One bad diagram must not stop the others: show its source instead, and report it.
      window.mermaidErrors.push(node.dataset.source + ': ' + (error.message || error));
      node.className = 'mermaid-failed';
      node.textContent = code;
    }
  }
  return nodes.length;
})();
"""
    return (
        '<!doctype html><html lang="en-IN"><head><meta charset="utf-8">'
        "<title>InsureWise Study Guide</title>"
        f"<style>{css}</style>"
        f'<script src="{MERMAID_JS.as_uri()}"></script>'
        "</head><body>" + "\n".join(body) + f"<script>{script}</script></body></html>"
    )


# --------------------------------------------------------------------------- browser
class HeadlessBrowser:
    """A tiny Chrome DevTools Protocol client: enough to load a page and print it."""

    def __init__(self, executable: str) -> None:
        self.profile = Path(tempfile.mkdtemp(prefix="insurewise-pdf-"))
        with socket.socket() as s:  # ask the OS for a free port
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        # The executable comes from BROWSER_CANDIDATES or the owner's own --browser argument.
        self.process = subprocess.Popen(  # noqa: S603
            [
                executable,
                "--headless=new",
                f"--remote-debugging-port={port}",
                f"--user-data-dir={self.profile}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-gpu",
                "--disable-extensions",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        page_ws = self._page_websocket(port)
        # suppress_origin: the browser rejects DevTools websockets that send a web Origin.
        self.ws = websocket.create_connection(page_ws, timeout=600, suppress_origin=True)
        self._next_id = 0

    @staticmethod
    def _page_websocket(port: int) -> str:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            url = f"http://127.0.0.1:{port}/json/list"
            with (
                contextlib.suppress(OSError, ValueError),
                urllib.request.urlopen(url, timeout=2) as r,
            ):
                for target in json.load(r):
                    if target.get("type") == "page":
                        return target["webSocketDebuggerUrl"]
            time.sleep(0.25)
        raise RuntimeError("the headless browser did not start within 30 s")

    def call(self, method: str, **params):
        self._next_id += 1
        msg_id = self._next_id
        self.ws.send(json.dumps({"id": msg_id, "method": method, "params": params}))
        while True:
            message = json.loads(self.ws.recv())
            if message.get("id") == msg_id:  # everything else is an event we don't need
                if "error" in message:
                    raise RuntimeError(f"{method} failed: {message['error']}")
                return message.get("result", {})

    def evaluate(self, expression: str, await_promise: bool = False):
        result = self.call(
            "Runtime.evaluate",
            expression=expression,
            awaitPromise=await_promise,
            returnByValue=True,
        )
        if "exceptionDetails" in result:
            raise RuntimeError(f"page script failed: {result['exceptionDetails']}")
        return result["result"].get("value")

    def open(self, url: str) -> None:
        self.call("Page.navigate", url=url)
        # Poll instead of waiting for the load EVENT: an event can arrive before we listen.
        deadline = time.monotonic() + 300
        while self.evaluate("document.readyState") != "complete":
            if time.monotonic() > deadline:
                raise RuntimeError("the page did not finish loading within 300 s")
            time.sleep(0.5)

    def print_pdf(self, target: Path, footer: str = FOOTER) -> None:
        result = self.call(
            "Page.printToPDF",
            printBackground=True,
            displayHeaderFooter=True,
            headerTemplate="<span></span>",
            footerTemplate=footer,
            generateDocumentOutline=True,  # PDF bookmarks from the headings
            generateTaggedPDF=True,  # structure for screen readers
            transferMode="ReturnAsStream",  # hundreds of pages: read in chunks
            **PAPER,
            **MARGINS,
        )
        handle = result["stream"]
        with target.open("wb") as out:
            while True:
                chunk = self.call("IO.read", handle=handle, size=4 * 1024 * 1024)
                data = chunk.get("data", "")
                if chunk.get("base64Encoded"):
                    out.write(base64.b64decode(data))
                else:
                    out.write(data.encode("latin-1"))
                if chunk.get("eof"):
                    break
        self.call("IO.close", handle=handle)

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.ws.close()
        self.process.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.process.wait(timeout=10)
        for _ in range(10):  # the browser may hold profile files for a moment after exit
            shutil.rmtree(self.profile, ignore_errors=True)
            if not self.profile.exists():
                break
            time.sleep(0.5)


def find_browser(explicit: str | None) -> str:
    for candidate in ([explicit] if explicit else []) + list(BROWSER_CANDIDATES):
        if candidate and Path(candidate).exists():
            return candidate
    raise SystemExit("No Edge or Chrome found. Pass --browser C:\\path\\to\\msedge.exe")


# --------------------------------------------------------------------------- page numbers
def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def outline_pages(pdf: Path) -> list[tuple[str, int]]:
    """(bookmark title, 1-based page) for every bookmark, in document order."""
    reader = PdfReader(pdf)
    flat: list[tuple[str, int]] = []

    def walk(items) -> None:
        for item in items:
            if isinstance(item, list):
                walk(item)
            else:
                flat.append((str(item.title), reader.get_destination_page_number(item) + 1))

    walk(reader.outline)
    return flat


def match_pages(entries, outline) -> list[int | None]:
    """Find each contents entry's bookmark, searching forward (titles may repeat)."""
    pages, cursor = [], 0
    for _, title, _ in entries:
        wanted, found = _norm(inline_text(title)), None
        for i in range(cursor, len(outline)):
            if _norm(outline[i][0]) == wanted:
                found, cursor = outline[i][1], i + 1
                break
        pages.append(found)
    return pages


# --------------------------------------------------------------------------- one document
def build_single(source: Path, output: Path, browser_path: str | None) -> None:
    """Print ONE Markdown file (e.g. docs/getting-started.md) as a standalone PDF, with the
    same styling, highlighting and diagrams as the study guide: a cover page listing the
    document's sections (taken from its headings), then the document."""
    doc = Doc(path=source.resolve(), doc_id="doc-" + slug(source.name), part=1)
    convert_markdown(doc, {}, {})
    body = doc.html
    # The document's own "##" sections are <h3> after demotion: they become the cover's list.
    sections = re.findall(r'<h3 id="([^"]+)">(.*?)</h3>', body)
    items = "".join(
        f'<li class="toc-doc"><a href="#{anchor}">{title}</a></li>' for anchor, title in sections
    )
    title, _, subtitle = doc.title.partition(" — ")
    cover = (
        '<section class="cover"><p class="logo">✓ InsureWise</p>'
        f'<h1 class="title">{html.escape(subtitle or title)}</h1>'
        '<p class="subtitle">From an empty Windows machine to a running, tested system.</p>'
        f'<nav class="toc" style="break-before:auto"><ol>{items}</ol></nav>'
        f'<p class="stats">Generated {date.today().strftime("%d %B %Y").lstrip("0")}</p>'
        "</section>"
    )
    css = HtmlFormatter(cssclass="hl").get_style_defs(".hl") + "\n"
    css += (TOOLS / "style.css").read_text(encoding="utf-8")
    page = BUILD_DIR / f"{source.stem}.html"
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    page.write_text(
        '<!doctype html><html lang="en-IN"><head><meta charset="utf-8">'
        f"<title>{html.escape(doc.title)}</title><style>{css}</style>"
        f'<script src="{MERMAID_JS.as_uri()}"></script></head><body>'
        f'{cover}<section class="doc">{body}</section>'
        "<script>mermaid.initialize({startOnLoad:false, theme:'neutral'});"
        "window.mermaidDone = mermaid.run({querySelector:'pre.mermaid'});</script>"
        "</body></html>",
        encoding="utf-8",
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    browser = HeadlessBrowser(find_browser(browser_path))
    try:
        browser.open(page.as_uri())
        browser.evaluate("window.mermaidDone", await_promise=True)
        browser.print_pdf(output, footer=FOOTER_TEMPLATE.format(title=html.escape(doc.title)))
    finally:
        browser.close()
    print(f"wrote {output} ({len(PdfReader(output).pages)} pages)")


# --------------------------------------------------------------------------- main
def main() -> None:
    parser = argparse.ArgumentParser(description="Build the InsureWise study PDF.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--browser", help="path to msedge.exe or chrome.exe")
    parser.add_argument("--no-source", action="store_true", help="skip Part IV (quick preview)")
    parser.add_argument(
        "--document", type=Path, help="print only this Markdown file (standalone PDF)"
    )
    args = parser.parse_args()

    if not MERMAID_JS.exists():
        raise SystemExit("mermaid is missing: run scripts\\build-study-pdf.ps1 (it runs npm ci)")
    if args.document:
        output = args.output if args.output != DEFAULT_OUTPUT else args.document.with_suffix(".pdf")
        build_single(args.document, output, args.browser)
        return

    started = time.monotonic()
    docs = collect_documents()
    sources = [] if args.no_source else collect_sources()
    all_sources = collect_sources()  # links to source files work even without Part IV
    doc_ids = {d.path.relative_to(REPO).as_posix(): d.doc_id for d in docs}
    source_anchors = {f.rel: f.anchor for f in sources}
    for doc in docs:
        convert_markdown(doc, doc_ids, source_anchors)
    sources_html, groups, lines = render_sources(sources)
    stats = {
        "date": date.today().strftime("%d %B %Y").lstrip("0"),
        "chapters": sum(1 for d in docs if d.part == 1 and "glossary" not in d.doc_id),
        "adrs": sum(1 for d in docs if "/adr/" in d.path.as_posix()),
        "files": len(all_sources),
        "lines": lines
        if sources
        else sum(
            (REPO / f.rel).read_text(encoding="utf-8", errors="replace").count("\n")
            for f in all_sources
        ),
    }
    print(f"collected {len(docs)} documents and {len(sources)} source files ({lines:,} lines)")

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    page = BUILD_DIR / "study-guide.html"
    draft = BUILD_DIR / "draft.pdf"
    args.output.parent.mkdir(parents=True, exist_ok=True)

    browser = HeadlessBrowser(find_browser(args.browser))
    try:
        # Pass 1: print with placeholder page numbers, then read where everything landed.
        page.write_text(build_html(docs, sources_html, groups, stats), encoding="utf-8")
        browser.open(page.as_uri())
        diagrams = browser.evaluate("window.mermaidDone", await_promise=True)
        errors = browser.evaluate("window.mermaidErrors") or []
        browser.print_pdf(draft)
        entries = toc_entries(docs, groups)
        numbers = match_pages(entries, outline_pages(draft))
        print(f"pass 1: {diagrams} diagrams, {len(errors)} failed; printed draft")

        # Pass 2: same layout, real page numbers in the contents.
        page.write_text(build_html(docs, sources_html, groups, stats, numbers), encoding="utf-8")
        browser.open(page.as_uri())
        browser.evaluate("window.mermaidDone", await_promise=True)
        browser.print_pdf(args.output)
    finally:
        browser.close()

    final_outline = outline_pages(args.output)
    final_numbers = match_pages(entries, final_outline)
    # Every bookmark, not only the contents entries: catches the "TitleTitle" Chromium quirk.
    doubled = [t for t, _ in final_outline if len(t) % 2 == 0 and t[: len(t) // 2] * 2 == t]
    pages = len(PdfReader(args.output).pages)
    missing = [entries[i][1] for i, n in enumerate(final_numbers) if n is None]
    shifted = sum(1 for a, b in zip(numbers, final_numbers, strict=True) if a != b)
    print(f"wrote {args.output} ({pages} pages, {args.output.stat().st_size / 1e6:.1f} MB)")
    print(f"contents: {len(entries)} entries, {len(missing)} without a page, {shifted} shifted")
    for error in errors:
        print(f"  DIAGRAM FAILED: {error}")
    for title in missing:
        print(f"  NO BOOKMARK FOR: {title}")
    print(f"bookmarks: {len(final_outline)}, {len(doubled)} with doubled text")
    for title in doubled[:10]:
        print(f"  DOUBLED BOOKMARK: {title[: len(title) // 2]}")
    print(f"done in {time.monotonic() - started:.0f} s")
    if errors or missing or shifted or doubled:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
