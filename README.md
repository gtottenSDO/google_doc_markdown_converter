# Google Doc Markdown Converter

A Python script that converts Gemini Deep Research exports into clean, properly linked markdown. When you export a Gemini Deep Research report to Google Docs and then to Markdown, citations are left as inconsistent inline artifacts — bare numbers, double-parenthesis URL blobs, and a plain-text "Works Cited" section at the bottom with no linking. This tool cleans that up.

## What it does

Takes this (raw Gemini export):

```
...Colorado experienced 98 distinct lost corporate opportunities
([Colorado Chamber Foundation](https://cochamber.com/...)).1

...correlates directly with legislative interventions
(([https://coloradosun.com/2026/04/11/...](https://coloradosun.com/2026/04/11/))).2
```

And produces either:

**Markdown with footnotes** (`--format markdown`):
```
...98 distinct lost corporate opportunities [^1]

...correlates directly with legislative interventions [^2]

---

[^1]: 2025-Relocations-Tracker.pdf (no URL available)
[^2]: What's Working: "Enough is enough!"... <https://coloradosun.com/...> Accessed April 21, 2026.
```

**Quarto document + BibTeX** (`--format quarto`):
```
...98 distinct lost corporate opportunities [@ref1]

...correlates directly with legislative interventions [@ref2]
```
With a companion `output.bib` containing proper `@misc` entries for all 100 citations.

## Usage

No dependencies beyond Python's standard library.

```bash
# Markdown with Pandoc-style footnotes (renders in GitHub, Obsidian, VS Code, Quarto)
python convert_citations.py your_report.md --format markdown

# Quarto document + BibTeX bibliography
python convert_citations.py your_report.md --format quarto

# Specify output filename stem (default: same as input)
python convert_citations.py your_report.md --format quarto --output clean_report

# Read from stdin (pipe or clipboard)
cat your_report.md | python convert_citations.py --format markdown --output clean_report

# Windows: paste from clipboard directly
powershell -command "Get-Clipboard" | python convert_citations.py --format markdown --output clean_report

# Mac: paste from clipboard directly
pbpaste | python convert_citations.py --format markdown --output clean_report
```

You can also pass `-` explicitly as the source to signal stdin:
```bash
python convert_citations.py - --format markdown --output clean_report < your_report.md
```

> **Note on `--output` with stdin:** When reading from stdin there is no filename to derive a default stem from, so `--output` is required (or the script will write to `output-linked.md`).

### Output files

| Format | Files produced |
|--------|---------------|
| `markdown` | `{stem}-linked.md` |
| `quarto` | `{stem}.qmd` + `{stem}.bib` |

### Rendering Quarto output

```bash
quarto render your_report.qmd
```

## How to get your Gemini Deep Research report into this script

**Option A — Download as Markdown (most reliable)**
1. In Gemini, open your Deep Research report and click **Export to Docs**
2. In Google Docs, go to **File -> Download -> Markdown (.md)**
3. Run the script on the downloaded file

**Option B — Copy-paste via clipboard**
1. Select and copy the text from the Gemini Deep Research report
2. Pipe it directly: `pbpaste | python convert_citations.py --format markdown --output my_report` (Mac) or `powershell -command "Get-Clipboard" | python convert_citations.py --format markdown --output my_report` (Windows)

> The script handles citation artifacts from both the Google Docs export and direct copy-paste. If you see unresolved patterns in the output, the `WARNING` line will tell you how many remain.

## Input format

The script expects a markdown document with:
- Inline citations in any of several formats Gemini produces (see `CLAUDE.md` for the full pattern inventory)
- A `#### Works cited` section at the end with numbered entries in the format:
  ```
  N. Title, accessed DATE, [URL](URL)
  ```

## Example

`locations.md` is an included example — a 100-citation Gemini Deep Research report on corporate relocations from Colorado. The corresponding outputs (`locations-linked.md`, `locations.qmd`, `locations.bib`) show what the script produces.

## Google Drive integration

A direct Google Drive fetch option (`_gdrive_integration.py`) is implemented but set aside — it requires network access to `docs.google.com` that may be blocked on some corporate networks. To use it, download the `.md` file manually from Google Docs for now.
