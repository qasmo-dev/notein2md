import json
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path

import pymupdf

import notein2md as n


def make_archive(folder, name="a.in", title="Heart: valves"):
    """Build a small synthetic archive, so no real notes live in the repo."""
    db_path = folder / "note_db"
    db_path.unlink(missing_ok=True)
    with closing(sqlite3.connect(db_path)) as db:
        db.executescript("""
            create table NoteContentEntity(page_list);
            create table PageEntity(id, paper_spec);
            create table PageLayerEntity(id, visible);
            create table StrokeEntity(record_json, layer_id, page_id);
            create table QuoteEntity(text, page_id);
            create table CommentEntity(title, page_id);
            create table TextBoxEntity(text, page_id);
        """)
        spec = json.dumps({"width": 1000, "height": 1000})
        db.execute("insert into NoteContentEntity values (?)", (json.dumps(["p1", "p2"]),))
        db.executemany("insert into PageEntity values (?,?)", [("p1", spec), ("p2", spec)])
        db.executemany("insert into PageLayerEntity values (?,?)", [("on", 1), ("off", 0)])
        line = json.dumps({"color": -65536, "width": 4, "points": [{"x": 100, "y": 100}, {"x": 500, "y": 500}]})
        dot = json.dumps({"points": [{"x": 5, "y": 5}]})
        db.executemany("insert into StrokeEntity values (?,?,?)",
                       [(line, "on", "p1"), (dot, "on", "p2"), (line, "off", "p1")])
        db.executemany("insert into QuoteEntity values (?,?)", [("الصمام  التاجي", "p2"), ("mitral", "p1")])
        db.execute("insert into CommentEntity values ('mitral', 'p1')")
        db.commit()
    archive = folder / name
    with zipfile.ZipFile(archive, "w") as z:
        z.write(db_path, "note_db")
        z.writestr("note_meta.json", json.dumps({"title": title}))
    return archive


class Notein2mdTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.out = self.dir / "out"

    def test_convert(self):
        info = n.convert(make_archive(self.dir), self.out)
        self.assertEqual((info["pages"], info["strokes"], info["notes"]), (2, 2, 2))
        with pymupdf.open(info["pdf"]) as doc:
            drawing = doc[0].get_drawings()[0]
            self.assertEqual(drawing["color"], (1, 0, 0))
            self.assertAlmostEqual(drawing["items"][0][1].x, 60, places=1)
        text = Path(info["markdown"]).read_text(encoding="utf-8")
        self.assertIn("## Page 1\n\n- **highlight:** mitral\n", text)
        self.assertIn("## Page 2\n\n- **highlight:** الصمام التاجي\n", text)

    def test_batch_keeps_same_titles_and_skips_other_zips(self):
        notes = self.dir / "notes"
        notes.mkdir()
        make_archive(notes, "a.in")
        make_archive(notes, "b.in")
        self.assertEqual(n.main([str(notes), "-o", str(self.out)]), 0)
        self.assertEqual(len(list(self.out.glob("*.pdf"))), 2)
        with zipfile.ZipFile(notes / "c.in", "w") as z:
            z.writestr("x", "y")
        self.assertEqual(n.main([str(notes), "-o", str(self.out)]), 0)
        self.assertEqual(n.main([str(notes / "c.in"), "-o", str(self.out)]), 1)

    def test_one_broken_note_does_not_stop_the_batch(self):
        notes = self.dir / "notes"
        notes.mkdir()
        with zipfile.ZipFile(notes / "a.in", "w") as z:
            z.writestr("note_meta.json", "{broken")
            z.writestr("x_db", "")
        make_archive(notes, "b.in")
        self.assertEqual(n.main([str(notes), "-o", str(self.out)]), 1)
        self.assertEqual(len(list(self.out.glob("*.pdf"))), 1)

    def test_safe_name(self):
        self.assertEqual(n.safe_name("a/b: c?"), "ab c")
        self.assertEqual(n.safe_name("..."), "untitled")


if __name__ == "__main__":
    unittest.main()
