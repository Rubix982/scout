"""The company list as files, and the cleanup that keeps people out of it.
All names here are made up."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from src import companies
from src.db.init import get_con, init_tables

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import import_company_research as imp  # noqa: E402


def test_company_file_round_trip(tmp_path):
    c = companies.CompanyFile(
        name='Acme: "AI" Labs', type="employer", link="https://acme.example", board_url="",
        comments="a: colon", origin="sheet", body="## About\n\nAcme builds things.",
    )
    path = companies.write_company(c, tmp_path)
    assert path.name == "acme-ai-labs.md"
    back = companies.parse(path.read_text(), path)
    assert (back.name, back.type, back.link, back.comments, back.origin) == (c.name, c.type, c.link, c.comments, c.origin)
    assert back.body == c.body
    assert back.sheet_row() == {
        "Company Name": 'Acme: "AI" Labs', "Comments": "a: colon", "Link": "https://acme.example",
        "Type": "employer", "Board URL": "",
    }


def test_duplicate_names_are_refused(tmp_path):
    (tmp_path / "a.md").write_text('---\nname: "Flow"\n---\n')
    (tmp_path / "b.md").write_text('---\nname: "flow"\n---\n')
    with pytest.raises(ValueError, match="unique"):
        companies.load_companies(tmp_path)


def test_sync_reads_the_files(tmp_path):
    init_tables()
    con = get_con()
    con.execute("DELETE FROM companies WHERE source = 'sheet'")
    companies.write_company(companies.CompanyFile(name="Example Works", type="employer"), tmp_path)
    companies.write_company(companies.CompanyFile(name="Example Board", type="board"), tmp_path)
    plan = companies.sync_from_files(tmp_path)
    assert len(plan.to_insert) == 2
    rows = dict(con.execute("SELECT company_name, entity_type FROM companies WHERE source = 'sheet'").fetchall())
    assert rows == {"Example Works": "employer", "Example Board": "board"}
    con.execute("DELETE FROM companies WHERE source = 'sheet'")


def test_cleanup_keeps_shared_inboxes_and_drops_people():
    text = (
        "Founded in 2020 by Ada Example and Bo Sample. Example later sold her stake.\n"
        "Careers: careers@acme.example. Reach Ada at ada.example@acme.example.\n"
        "Phone: +1 (555) 010-2030\n"
        "Office line 555-010-2030.\n"
        "LinkedIn: https://www.linkedin.com/in/ada-example and https://www.linkedin.com/company/acme\n"
    )
    out = imp.clean(text, ["Ada Example", "Bo Sample"])
    assert "Ada Example" not in out and "Bo Sample" not in out
    assert "Example later" not in out          # the surname alone, in the same text
    assert "careers@acme.example" in out       # a shared inbox stays
    assert "ada.example@" not in out           # a personal address goes
    assert "555" not in out and "Phone:" not in out
    assert "linkedin.com/in/" not in out and "linkedin.com/company/acme" in out


def test_people_sections_are_removed_whole():
    text = (
        "Acme makes widgets.\n\nKey People to Contact at Acme (Based on Public LinkedIn Data)\n"
        "Name\tRole\tLocation\nAda Example\tCEO\tParis\n\nAdditional Notes\nHiring in 2026.\n"
    )
    out = imp.drop_people_sections(text)
    assert "Ada Example" not in out and "Key People" not in out
    assert "Acme makes widgets." in out and "Hiring in 2026." in out


def test_website_is_read_from_the_research():
    assert imp.website("Headquarters: Austin\nWebsite: flowai.tech") == "https://flowai.tech"
    assert imp.website("- Website: https://www.example.com/about.") == "https://www.example.com/about"
    assert imp.website("no address here") == ""


def test_a_company_the_feed_found_first_is_claimed_by_your_list(tmp_path):
    init_tables()
    con = get_con()
    con.execute("DELETE FROM companies WHERE company_name = 'Example Lab'")
    con.execute(
        "INSERT INTO companies (company_name, comments, link, entity_type, board_url, source) "
        "VALUES ('Example Lab', '', '', 'employer', '', '80000hours')"
    )
    companies.write_company(companies.CompanyFile(name="Example Lab", type="employer",
                                                  board_url="https://jobs.ashbyhq.com/examplelab"), tmp_path)
    first = companies.sync_from_files(tmp_path)
    assert [r["company_name"] for r in first.to_insert] == ["Example Lab"]
    assert con.execute("SELECT source, board_url FROM companies WHERE company_name = 'Example Lab'").fetchone() == (
        "sheet", "https://jobs.ashbyhq.com/examplelab")
    second = companies.sync_from_files(tmp_path)
    assert not second.to_insert and second.unchanged == 1
    con.execute("DELETE FROM companies WHERE company_name = 'Example Lab'")
