"""
Google Drive integration for convert_citations.py.
Set aside for later — to be wired back in when network access is confirmed.

To re-integrate:
  1. Merge parse_gdrive_source() and fetch_gdrive_markdown() back into convert_citations.py
  2. Add --token arg back to parse_args()
  3. In main(), replace the local-file-only block with the is_drive branch

Known issue (2026-04-21): Google Docs export URL times out on some corporate networks.
The export URL used is:
  https://docs.google.com/document/d/{ID}/export?format=md

Test doc (public): https://docs.google.com/document/d/1AUqtjL1rIDeERU8stlRJiDsxOvZON-nqWS1WjBE0exk/edit?usp=sharing

Also handles Pattern 6 citation format unique to Drive exports:
  ((<https://url/>)).N  — angle-bracket autolink wrapping
"""

from __future__ import annotations

import re
import sys
import urllib.parse
from typing import Optional


def parse_gdrive_source(source: str) -> tuple[bool, str]:
    """Return (is_drive, file_id). Detects Google Docs URLs and raw file IDs."""
    if "docs.google.com/document/d/" in source:
        m = re.search(r"/document/d/([a-zA-Z0-9_-]+)", source)
        if m:
            return True, m.group(1)
    # Raw Drive file ID: 25-50 alphanumeric/dash/underscore chars, no path separators
    if re.fullmatch(r"[a-zA-Z0-9_-]{25,50}", source) and "/" not in source and "\\" not in source:
        return True, source
    return False, ""


def fetch_gdrive_markdown(file_id: str, token: Optional[str] = None) -> tuple[str, str]:
    """
    Download a Google Doc as Markdown via the export API.
    Returns (markdown_text, suggested_filename).
    Uses only stdlib (urllib) — no external dependencies required.
    """
    import urllib.request
    import urllib.error

    export_url = f"https://docs.google.com/document/d/{file_id}/export?format=md"
    req = urllib.request.Request(export_url)
    if token:
        req.add_header("Authorization", f"Bearer {token}")

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw_bytes = resp.read()
            # Try to get filename from Content-Disposition header
            filename = "gdrive_doc"
            cd = resp.headers.get("Content-Disposition", "")
            m = re.search(r'filename\*?=["\']?(?:UTF-8\'\')?([^"\';\r\n]+)', cd)
            if m:
                filename = urllib.parse.unquote(m.group(1).strip())
                filename = re.sub(r'\.(md|txt|docx?)$', '', filename, flags=re.IGNORECASE)
            filename = re.sub(r'[\\/*?:"<>|]', "_", filename).strip() or "gdrive_doc"
            text = raw_bytes.decode("utf-8", errors="replace")
            return text, filename

    except urllib.error.HTTPError as e:
        if e.code == 403:
            sys.exit(
                "ERROR: Access denied (403). The document may be private.\n"
                "Pass an OAuth token with --token, or share the document publicly."
            )
        elif e.code == 404:
            sys.exit(f"ERROR: Document not found (404). Check the file ID: {file_id}")
        else:
            sys.exit(f"ERROR: HTTP {e.code} fetching document: {e.reason}")
    except urllib.error.URLError as e:
        sys.exit(f"ERROR: Network error fetching document: {e.reason}")


# Pattern 6: ((<https://url/>)).N  — angle-bracket autolink (Drive export only)
# Add this to replace_citations() alongside the existing patterns when re-integrating.
_RE_P6 = re.compile(r"\(\(<https?://[^>]+>\)\)\.(\d{1,3})")
