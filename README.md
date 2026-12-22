# notein2md

[![test](https://github.com/qasmo-dev/notein2md/actions/workflows/test.yml/badge.svg)](https://github.com/qasmo-dev/notein2md/actions/workflows/test.yml)

Turn Notein (an Android note-taking app) handwriting archives into files you can study from anywhere: a PDF with your ink drawn on the original pages, and a Markdown file with your highlights, comments and text boxes grouped by page.

I am a medical student. I annotate lectures on a tablet and review in Obsidian on a PC, so I needed a whole synced folder converted at once, not one export at a time.

![A lecture page before annotation, the PDF with ink on it, and the Markdown notes](docs/example.png)

## Install

```
git clone https://github.com/qasmo-dev/notein2md
pip install ./notein2md
```

Needs Python 3.10 or newer.

## Use

```
notein2md lecture.in -o out
notein2md "G:/My Drive/NoteInDataSync" -o out
```

A folder is searched recursively and files that are not notes are skipped. A note that cannot be read is reported and the rest still convert. Running again overwrites the previous output; your Notein archives are only read, never changed.

Example Markdown output:

```markdown
# Heart valves

## Page 1

- **highlight:** mitral
```

## Privacy

Everything runs on your computer. The tool makes no network requests and sends no data anywhere.

## Limits

- Handwriting is drawn, not recognised: there is no OCR.
- Strokes use one width each. Pressure and calligraphy effects are not reproduced.
- Only pen and highlighter strokes are drawn on the PDF. Selected-text highlights, comments and text boxes appear only in the Markdown.
- Images and audio added inside Notein are not exported.
- The archive format is undocumented and was worked out from the author's own notes, so a Notein update can break this. Please open an issue if it does, without attaching private notes.

If you want a visual viewer with better ink rendering, see [davidnoronha1/notein-export](https://github.com/davidnoronha1/notein-export).

## Test

```
python -m unittest discover -s tests
```

## License

AGPL-3.0, the same license as [PyMuPDF](https://github.com/pymupdf/PyMuPDF), which this tool depends on. Not affiliated with Notein.
