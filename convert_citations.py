"""
convert_citations.py — Clean up Gemini Deep Research / Google Docs citation exports.

Supports two output modes:
  --format quarto    -> .qmd + .bib (Quarto bibliography with [@refN] citations)
  --format markdown  -> .md with Pandoc-style footnotes ([^N] / [^N]: ...)

Usage:
  python convert_citations.py locations.md --format quarto
  python convert_citations.py locations.md --format markdown
  python convert_citations.py report.md --format quarto --output my_report
  python convert_citations.py - --format markdown --output report   # read from stdin
  cat report.md | python convert_citations.py --format markdown --output report
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class CitationEntry:
    number: int
    title: str
    url: Optional[str] = None
    access_date: Optional[str] = None
    year: Optional[str] = None


# ---------------------------------------------------------------------------
# File splitting
# ---------------------------------------------------------------------------

_WORKS_CITED_RE = re.compile(
    r"^#{1,6}\s+\*{0,2}Works\s+cited\*{0,2}\s*$", re.IGNORECASE
)


def split_body_and_works_cited(text: str) -> tuple[str, str]:
    """Split document into (body, works_cited_raw) at the Works Cited heading."""
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if _WORKS_CITED_RE.match(line.strip()):
            return "".join(lines[:i]), "".join(lines[i:])
    return text, ""


# ---------------------------------------------------------------------------
# Works Cited parsing
# ---------------------------------------------------------------------------

def _unescape_gdocs(s: str) -> str:
    r"""Strip Google Docs backslash artifacts: \-, \_, \&, \#, \[, \], etc."""
    return re.sub(r"\\(.)", r"\1", s)


def _extract_year(date_str: str) -> Optional[str]:
    m = re.search(r"\b(19|20)\d{2}\b", date_str)
    return m.group(0) if m else None


def _parse_wc_entry(line: str) -> Optional[CitationEntry]:
    """
    Parse a single Works Cited entry line.

    Handles:
      N. Title, accessed DATE, [URL](URL)   — standard format
      N. Title, accessed DATE, <URL>        — angle-bracket URL
      N. Filename-only                      — no URL (e.g. entries 1, 30)
    """
    m = re.match(r"^(\d+)\.\s+(.*)", line.strip())
    if not m:
        return None

    num = int(m.group(1))
    rest = m.group(2).strip()

    # Split on ", accessed " to cleanly separate title from access info.
    # Titles may contain commas so we split only once on this keyword.
    parts = re.split(r",\s*accessed\s+", rest, maxsplit=1, flags=re.IGNORECASE)

    if len(parts) == 1:
        # No "accessed" keyword → filename-only entry (no URL)
        title = _unescape_gdocs(rest.strip(" \\"))
        return CitationEntry(number=num, title=title)

    title = _unescape_gdocs(parts[0].strip(" \\"))
    after_accessed = parts[1]

    # Find URL at the end of the entry: [text](url) or <url>
    url_m = re.search(
        r"(?:\[[^\]]*\]\(([^)]*)\)|<(https?://[^>]+)>)\s*\\?\s*$",
        after_accessed,
    )
    if url_m:
        raw_url = url_m.group(1) or url_m.group(2)
        url = _unescape_gdocs(raw_url).strip() if raw_url else None
        access_date = after_accessed[: url_m.start()].strip(" ,\\")
    else:
        url = None
        access_date = after_accessed.strip(" ,\\")

    year = _extract_year(access_date) if access_date else None
    return CitationEntry(
        number=num, title=title, url=url,
        access_date=access_date or None, year=year,
    )


def parse_works_cited(raw: str) -> dict[int, CitationEntry]:
    """Parse the Works Cited section into a dict keyed by citation number."""
    entries: dict[int, CitationEntry] = {}
    lines = raw.splitlines()

    # Pre-join multi-line entries: continuation lines don't start with \d+.
    joined: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(r"^\d+\.", stripped):
            joined.append(stripped)
        elif joined:
            joined[-1] = joined[-1].rstrip("\\").rstrip() + " " + stripped

    for line in joined:
        entry = _parse_wc_entry(line)
        if entry:
            entries[entry.number] = entry

    return entries


# ---------------------------------------------------------------------------
# Citation replacement
# ---------------------------------------------------------------------------

# Pattern 1: (([URL](URL))).N  — duplicate-link style (local export artifact)
_RE_P1 = re.compile(r"\(\(\[([^\]]*)\]\(([^)]*)\)\)\)\.(\d{1,3})")
# Pattern 2: ((https://...)).N  — bare URL, dot separator
# Use negative lookahead (?!\)\)) to allow ) inside URLs, stopping only at ))
_RE_P2 = re.compile(r"\(\(https?://(?:(?!\)\)).)+\)\)\.(\d{1,3})")
# Pattern 3: ((https://...)) N  — bare URL, space separator
_RE_P3 = re.compile(r"\(\(https?://(?:(?!\)\)).)+\)\)\s+(\d{1,3})(?=\D|$)")
# Pattern 4: ([Named Text](URL)).N  — named link
_RE_P4 = re.compile(r"\(\[([^\]]+)\]\(https?://[^)]*\)\)\.(\d{1,3})")
# Pattern 5: bare number after letter/bracket + punctuation e.g. "state.1" or "report,1"
# Lookbehind requires a non-digit before the punctuation to avoid matching "2030.1"
_RE_P5 = re.compile(r"(?<=[a-zA-Z)\]\"'])([.,;!?])(\d{1,3})(?=\D|$)")
# Pattern 0 (cleanup): ((URL)) with NO citation number — convert to bare autolink <URL>
_RE_P0 = re.compile(r"\(\((https?://(?:(?!\)\)).)+)\)\)(?![.\s]*\d)")


def _make_token(n: int, fmt: str) -> str:
    return f"[@ref{n}]" if fmt == "quarto" else f"[^{n}]"


def replace_citations(body: str, works_cited: dict[int, CitationEntry], fmt: str) -> str:
    """Apply all citation substitution passes to the body text."""
    lines = body.splitlines(keepends=True)
    result: list[str] = []

    for line in lines:
        is_table_row = line.lstrip().startswith("|")

        # Patterns 1-4: apply to all lines (most specific first)
        # Pattern 0 last among URL patterns: catches bare ((URL)) with no number
        line = _RE_P1.sub(lambda m, f=fmt: _make_token(int(m.group(3)), f), line)
        line = _RE_P2.sub(lambda m, f=fmt: _make_token(int(m.group(1)), f), line)
        line = _RE_P3.sub(lambda m, f=fmt: _make_token(int(m.group(1)), f), line)
        line = _RE_P4.sub(lambda m, f=fmt: _make_token(int(m.group(2)), f), line)
        # Pattern 0: bare ((URL)) no number → <URL>
        line = _RE_P0.sub(lambda m: f"<{m.group(1)}>", line)

        # Pattern 5 (bare numbers): skip table rows to avoid false positives on
        # dates, percentages, and other numbers in data tables
        if not is_table_row:
            def _bare(m: re.Match, wc: dict = works_cited, f: str = fmt) -> str:
                n = int(m.group(2))
                return m.group(1) + _make_token(n, f) if n in wc else m.group(0)
            line = _RE_P5.sub(_bare, line)

        result.append(line)

    return "".join(result)


# ---------------------------------------------------------------------------
# BibTeX helpers (Mode A — Quarto)
# ---------------------------------------------------------------------------

_BIBTEX_ESCAPE = str.maketrans({
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "^": r"\^{}",
    "~": r"\~{}",
})


def _bibtex_title(s: str) -> str:
    """Wrap in double braces and escape special BibTeX chars (preserves case)."""
    return "{{" + s.translate(_BIBTEX_ESCAPE) + "}}"


def generate_bib(works_cited: dict[int, CitationEntry]) -> str:
    parts: list[str] = []
    for n in sorted(works_cited):
        e = works_cited[n]
        fields = [f"@misc{{ref{n},", f"  title  = {_bibtex_title(e.title)},"]
        if e.url:
            fields.append(f"  url    = {{{e.url}}},")
        if e.access_date:
            fields.append(f"  note   = {{Accessed {e.access_date}}},")
        elif not e.url:
            fields.append("  note   = {No URL; filename only},")
        if e.year:
            fields.append(f"  year   = {{{e.year}}},")
        fields[-1] = fields[-1].rstrip(",")  # no trailing comma on last field
        fields.append("}")
        parts.append("\n".join(fields))
    return "\n\n".join(parts) + "\n"


def _extract_doc_title(body: str) -> str:
    """Extract the first H1 heading text, stripping bold markers."""
    m = re.search(r"^#\s+\*{0,2}(.+?)\*{0,2}\s*$", body, re.MULTILINE)
    return m.group(1).strip() if m else "Document"


def generate_qmd(body: str, bib_filename: str) -> str:
    title = _extract_doc_title(body).replace('"', '\\"')
    frontmatter = f'---\ntitle: "{title}"\nbibliography: {bib_filename}\n---\n\n'
    return frontmatter + body.lstrip()


# ---------------------------------------------------------------------------
# Markdown footnotes (Mode B)
# ---------------------------------------------------------------------------

def generate_footnotes(works_cited: dict[int, CitationEntry]) -> str:
    parts: list[str] = []
    for n in sorted(works_cited):
        e = works_cited[n]
        pieces = [e.title] if e.title else []
        pieces.append(f"<{e.url}>" if e.url else "(no URL available)")
        if e.access_date:
            pieces.append(f"Accessed {e.access_date}.")
        parts.append(f"[^{n}]: {' '.join(pieces)}")
    return "\n\n".join(parts) + "\n"


# ---------------------------------------------------------------------------
# Writing outputs
# ---------------------------------------------------------------------------

def write_quarto(converted_body: str, output_stem: str, works_cited: dict[int, CitationEntry]) -> None:
    bib_path = Path(output_stem + ".bib")
    qmd_path = Path(output_stem + ".qmd")
    bib_path.write_text(generate_bib(works_cited), encoding="utf-8")
    qmd_path.write_text(generate_qmd(converted_body, bib_path.name), encoding="utf-8")
    print(f"Wrote: {qmd_path}")
    print(f"Wrote: {bib_path}")
    print(f"  {len(works_cited)} citations -> BibTeX.  Render with: quarto render {qmd_path}")


def write_markdown(converted_body: str, output_path: str, works_cited: dict[int, CitationEntry]) -> None:
    content = converted_body.rstrip() + "\n\n" + generate_footnotes(works_cited)
    Path(output_path).write_text(content, encoding="utf-8")
    print(f"Wrote: {output_path}")
    print(f"  {len(works_cited)} citations -> Pandoc footnotes.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Convert Gemini Deep Research markdown citations to linked format.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "source",
        nargs="?",
        default="-",
        help="Path to input .md file, or '-' / omit to read from stdin.",
    )
    p.add_argument(
        "--format", "-f",
        choices=["quarto", "markdown"],
        default="markdown",
        help="Output format: 'quarto' (.qmd + .bib) or 'markdown' (footnotes). Default: markdown",
    )
    p.add_argument(
        "--output", "-o",
        default=None,
        help="Output file stem (no extension). Defaults to input filename stem.",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)

    if args.source == "-":
        if sys.stdin.isatty():
            sys.exit("ERROR: No input file given and stdin is a terminal. "
                     "Pipe text in or pass a file path.")
        text = sys.stdin.read()
        output_stem = args.output or "output"
    else:
        src_path = Path(args.source)
        if not src_path.exists():
            sys.exit(f"ERROR: File not found: {args.source}")
        text = src_path.read_text(encoding="utf-8")
        output_stem = args.output or src_path.stem

    body, wc_raw = split_body_and_works_cited(text)

    if not wc_raw:
        print("WARNING: No 'Works Cited' section found. Citations may not resolve correctly.")
        works_cited: dict[int, CitationEntry] = {}
    else:
        works_cited = parse_works_cited(wc_raw)
        if not works_cited:
            print("WARNING: Works Cited section found but no entries could be parsed.")

    print(f"Parsed {len(works_cited)} citation entries.")

    converted_body = replace_citations(body, works_cited, args.format)

    remaining = re.findall(r"\(\([^)]{1,200}\)\)", converted_body)
    if remaining:
        print(f"WARNING: {len(remaining)} unresolved citation pattern(s) remain "
              f"(e.g. {remaining[0][:60]!r})")

    if args.format == "quarto":
        write_quarto(converted_body, output_stem, works_cited)
    else:
        out_path = output_stem + "-linked.md" if not args.output else output_stem + ".md"
        write_markdown(converted_body, out_path, works_cited)


if __name__ == "__main__":
    main()
