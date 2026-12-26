"""The rules the company check uses to pick a website. No network."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_companies as cc  # noqa: E402

from src.companies import CompanyFile  # noqa: E402


def test_hosts_named_after_the_company():
    assert cc.host_matches("canopy", "withcanopy.com")
    assert cc.host_matches("crux", "cruxdata.com")
    assert cc.host_matches("socket", "socket.dev")
    assert not cc.host_matches("counsel", "wealthcounsel.com")   # a different company's name
    assert cc.label_of("www.example.co") == "example"


def test_subdomains_are_the_same_site():
    assert cc.site_of("https://ir.bioagelabs.com/") == cc.site_of("https://bioagelabs.com") == "bioagelabs.com"
    assert cc.site_of("https://www.statsig.com/") == cc.site_of("https://statsig.com/")


def test_a_second_check_reads_only_the_2025_notes():
    company = CompanyFile(name="Acme", body="## About\n\nAcme makes widgets.\n\nWebsite: acme.example")
    checked = cc.updated(company, cc.Check(website="https://acme.example", loads=True,
                                            final_url="https://acme.example/", own_words="Widgets."), date(2026, 12, 26))
    assert checked.body.startswith(cc.CHECKED)
    assert cc.NOTES in checked.body and "Acme makes widgets." in checked.body
    assert cc.notes_of(checked).strip().startswith(cc.NOTES_LINE)
    assert checked.link == "https://acme.example/"
    # checked again: the old check is replaced, the notes kept once
    again = cc.updated(checked, cc.Check(website="https://acme.example", loads=False, error="down"), date(2026, 12, 27))
    assert again.body.count(cc.CHECKED) == 1 and again.body.count("Acme makes widgets.") == 1
    assert again.link == "https://acme.example"   # the notes' address, not an earlier pick


def test_checked_section_says_where_each_line_came_from():
    c = cc.Check(website="https://acme.example", website_note="from the 2025 notes", loads=True,
                 final_url="https://acme.example/", own_words="We make widgets.",
                 own_words_from="https://acme.example/", platform="ashby",
                 board_url="https://jobs.ashbyhq.com/acme", roles=3,
                 also=["https://acme.example/about", "https://acme.co/"])
    text = cc.checked_section(c, date(2026, 12, 26))
    assert "“We make widgets.” (https://acme.example/)" in text
    assert "3 open on its Ashby board" in text
    assert "acme.co" in text and "acme.example/about" not in text   # the same site is not "another site"
