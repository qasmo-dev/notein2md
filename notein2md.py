"""Convert Notein archives into annotated PDFs and Markdown notes.

A Notein archive is a ZIP holding a SQLite database (pen strokes, highlights,
comments), a note_meta.json file and, for imported lectures, the original PDF.
"""
import argparse
import json
import sqlite3
import sys
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

import pymupdf

DEFAULT_PAGE = {"width": 1315, "height": 1754}
BLANK_PAGE_SCALE = 0.6      # Notein units -> PDF points for pages without a PDF
HIGHLIGHTER_TYPES = (2, 3)  # stroke types drawn translucent
TEXT_SOURCES = (
    ("highlight", "select text, page_id from QuoteEntity where text is not null"),
    ("comment", "select title, page_id from CommentEntity where title is not null"),
    ("textbox", "select text, page_id from TextBoxEntity where text is not null"),
)


def argb_to_rgba(color):
    """Split a signed 32-bit ARGB integer into 0-1 floats (r, g, b, a)."""
    color &= 0xFFFFFFFF
    alpha, red, green, blue = ((color >> shift) & 255 for shift in (24, 16, 8, 0))
    # Notein stores some opaque colours with alpha 0.
    return red / 255, green / 255, blue / 255, (alpha / 255) or 1


def safe_name(title):
    """Make a note title usable as a file name on every OS."""
    name = "".join(c for c in title if c not in '\\/:*?"<>|' and ord(c) >= 32)
    return name.strip(" .") or "untitled"


def unique_stem(out_dir, name, taken):
    """Two notes in one run may share a title; never overwrite the first."""
    stem, n = name, 2
    while (out_dir, stem.lower()) in taken:
        stem, n = f"{name} ({n})", n + 1
    taken.add((out_dir, stem.lower()))
    return stem


def draw_strokes(db, doc, page_ids, specs):
    hidden = {row[0] for row in db.execute("select id, visible from PageLayerEntity") if not row[1]}
    drawn = 0
    for page, page_id in zip(doc, page_ids):
        spec = specs.get(page_id, DEFAULT_PAGE)
        sx, sy = page.rect.width / spec["width"], page.rect.height / spec["height"]
        shape = page.new_shape()
        rows = db.execute("select record_json, layer_id from StrokeEntity where page_id=?", (page_id,))
        for record, layer in rows:
            if layer in hidden or not record:
                continue
            stroke = json.loads(record)
            points = [pymupdf.Point(p["x"] * sx, p["y"] * sy) for p in stroke.get("points", [])]
            if not points:
                continue
            if len(points) == 1:  # a dot: a polyline needs two points
                points.append(points[0] + (0.3, 0.3))
            *rgb, alpha = argb_to_rgba(stroke.get("color", -16777216))
            shape.draw_polyline(points)
            shape.finish(
                color=rgb,
                width=max(stroke.get("width", 2) * sx, 0.4),
                closePath=False,
                lineCap=1,
                lineJoin=1,
                stroke_opacity=0.35 if stroke.get("type") in HIGHLIGHTER_TYPES else alpha,
            )
            drawn += 1
        shape.commit()
    return drawn


def read_texts(db, page_ids):
    """Return sorted, de-duplicated (page number, kind, text) tuples."""
    number = {page_id: i for i, page_id in enumerate(page_ids, 1)}
    found = {}
    for kind, query in TEXT_SOURCES:
        for text, page_id in db.execute(query):
            text = " ".join(text.split())
            if text:
                found.setdefault((number.get(page_id, 0), text), kind)
    return sorted((page, kind, text) for (page, text), kind in found.items())


def to_markdown(title, texts):
    lines, current = [f"# {title}"], None
    for page, kind, text in texts:
        if page != current:
            lines += ["", f"## Page {page}" if page else "## Unknown page", ""]
            current = page
        lines.append(f"- **{kind}:** {text}")
    return "\n".join(lines) + "\n"


def convert(archive, out_dir, taken=None):
    """Convert one archive and return a summary dict."""
    out_dir = Path(out_dir)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        meta_file = tmp / "note_meta.json"
        db_file = next(tmp.glob("*_db"), None)
        if not meta_file.exists() or db_file is None:
            raise ValueError("not a Notein archive")
        title = json.loads(meta_file.read_text(encoding="utf-8"))["title"].strip()
        source = next((p for p in tmp.iterdir() if p.suffix.lower() == ".pdf"), None)

        with closing(sqlite3.connect(db_file)) as db, (pymupdf.open(source) if source else pymupdf.open()) as doc:
            page_ids = json.loads(db.execute("select page_list from NoteContentEntity").fetchone()[0])
            specs = {pid: json.loads(s) for pid, s in db.execute("select id, paper_spec from PageEntity")}
            while len(doc) < len(page_ids):
                spec = specs.get(page_ids[len(doc)], DEFAULT_PAGE)
                doc.new_page(width=spec["width"] * BLANK_PAGE_SCALE, height=spec["height"] * BLANK_PAGE_SCALE)
            strokes = draw_strokes(db, doc, page_ids, specs)
            texts = read_texts(db, page_ids)

            out_dir.mkdir(parents=True, exist_ok=True)
            stem = unique_stem(out_dir, safe_name(title), set() if taken is None else taken)
            pdf = out_dir / f"{stem}.pdf"
            doc.save(pdf, garbage=3, deflate=True)
        markdown = None
        if texts:
            markdown = out_dir / f"{stem}.md"
            markdown.write_text(to_markdown(title, texts), encoding="utf-8")
    return {"title": title, "pages": len(page_ids), "strokes": strokes, "notes": len(texts),
            "pdf": str(pdf), "markdown": str(markdown) if markdown else None}


def is_note(path):
    """True for ZIP files that hold a note. Notein also syncs ZIPs that only describe folders."""
    if not zipfile.is_zipfile(path):
        return False
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
    return "note_meta.json" in names and any(n.endswith("_db") and "/" not in n for n in names)


def find_archives(paths):
    """Expand folders into the notes below them; keep named files as they are."""
    for path in map(Path, paths):
        if path.is_dir():
            yield from sorted(p for p in path.rglob("*") if p.is_file() and is_note(p))
        else:
            yield path


def main(argv=None):
    parser = argparse.ArgumentParser(prog="notein2md", description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+", help="Notein archives, or folders to search")
    parser.add_argument("-o", "--out", default="out", help="output folder (default: out)")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    taken, done, failed = set(), 0, 0
    for archive in find_archives(args.paths):
        try:
            info = convert(archive, args.out, taken)
        except Exception as error:  # one bad file must not stop a batch
            failed += 1
            print(f"FAILED {archive}: {error}", file=sys.stderr)
        else:
            done += 1
            print(f"{info['title']}: {info['pages']} pages, {info['strokes']} strokes, {info['notes']} notes")
    print(f"{done} converted, {failed} failed")
    return 0 if done and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
