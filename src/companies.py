"""The company list, as one Markdown file per company in companies/.

Each file starts with a few fields between --- lines (name, type, link,
board_url, comments, origin), the same columns the Google Sheet used, and then
free text: what the company does, how to apply, how to reach it. `scout sync`
reads these files when the folder has any, and the Google Sheet otherwise.

Only company-level information goes in these files. Details about people
(names, personal emails, phone numbers, personal profiles) stay out; see
scripts/import_company_research.py.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
COMPANIES_DIR = ROOT / "companies"

FIELDS = ("name", "type", "link", "board_url", "comments", "origin")


@dataclass
class CompanyFile:
    name: str
    type: str = "unknown"
    link: str = ""
    board_url: str = ""
    comments: str = ""
    origin: str = ""
    body: str = ""
    path: Optional[Path] = None

    def sheet_row(self) -> Dict[str, str]:
        """The row the sheet sync expects."""
        return {
            "Company Name": self.name,
            "Comments": self.comments,
            "Link": self.link,
            "Type": self.type,
            "Board URL": self.board_url,
        }


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "company"


def render(company: CompanyFile) -> str:
    lines = ["---"]
    for field in FIELDS:
        value = getattr(company, field) or ""
        lines.append(f"{field}: {json.dumps(value, ensure_ascii=False)}")
    lines += ["---", ""]
    body = company.body.strip()
    return "\n".join(lines) + (body + "\n" if body else "")


def parse(text: str, path: Optional[Path] = None) -> CompanyFile:
    match = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not match:
        raise ValueError(f"{path or 'company file'}: no --- fields at the top")
    fields: Dict[str, str] = {}
    for line in match.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition(":")
        if not sep:
            raise ValueError(f"{path or 'company file'}: cannot read the line {line!r}")
        value = value.strip()
        if value.startswith('"'):
            value = json.loads(value)
        fields[key.strip()] = value
    if not fields.get("name"):
        raise ValueError(f"{path or 'company file'}: no name")
    known = {k: v for k, v in fields.items() if k in FIELDS}
    return CompanyFile(**known, body=match.group(2).strip(), path=path)


def write_company(company: CompanyFile, folder: Path = COMPANIES_DIR, overwrite: bool = False) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{slug(company.name)}.md"
    if path.exists() and not overwrite:
        return path
    path.write_text(render(company), encoding="utf-8")
    return path


def load_companies(folder: Path = COMPANIES_DIR) -> List[CompanyFile]:
    if not folder.is_dir():
        return []
    companies = [parse(p.read_text(encoding="utf-8"), p) for p in sorted(folder.glob("*.md")) if p.name != "README.md"]
    seen: Dict[str, Path] = {}
    for c in companies:
        key = c.name.strip().lower()
        if key in seen:
            raise ValueError(f"{c.path} and {seen[key]} both name {c.name!r}; names must be unique")
        seen[key] = c.path
    return companies


def sync_from_files(folder: Path = COMPANIES_DIR):
    from src.db.insert import COMPANIES, sync

    return sync(COMPANIES, [c.sheet_row() for c in load_companies(folder)])
