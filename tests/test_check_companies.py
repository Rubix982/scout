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


REVIEWED_BODY = """## Reviewed (26 December 2026)

- **Website:** https://acme.example/. Acme the widget maker; the notes describe a different Acme.
- **Not this company:** https://acme.co/ (a bakery)
- **Job board:** https://jobs.ashbyhq.com/acmewidgets. Its job ads name Acme.
- **Not its job board:** https://jobs.ashbyhq.com/acme, a different Acme.

## Checked (25 December 2026)

- **Jobs:** 3 open on its Ashby board, https://jobs.ashbyhq.com/acme (found by trying the company's name on the hiring system; confirm it is theirs)

## Notes from 2025

Acme makes widgets."""


def test_a_reviewed_section_is_read_and_kept_on_top():
    company = CompanyFile(name="Acme", board_url="https://jobs.ashbyhq.com/acme", body=REVIEWED_BODY)
    review = cc.review_of(company)
    assert review.site == "https://acme.example/"          # trailing full stop dropped
    assert review.not_sites == ["https://acme.co/"]
    assert review.board == "https://jobs.ashbyhq.com/acmewidgets"
    assert review.not_boards == ["https://jobs.ashbyhq.com/acme"]
    assert cc.candidate_sites(company) == [("https://acme.example/", "confirmed by hand")]

    checked = cc.updated(company, cc.Check(website="https://acme.example/", website_note="confirmed by hand",
                                            loads=True, final_url="https://acme.example/"), date(2026, 12, 26))
    assert checked.body.startswith(cc.REVIEWED) and checked.body.count(cc.REVIEWED) == 1
    assert checked.body.index(cc.REVIEWED) < checked.body.index(cc.CHECKED) < checked.body.index(cc.NOTES)
    assert checked.body.count(cc.CHECKED) == 1 and "Acme makes widgets." in checked.body
    assert checked.board_url == "https://jobs.ashbyhq.com/acmewidgets"
    assert cc.review_of(checked) == review                  # a second run reads the same decisions


def test_rejected_sites_are_not_candidates():
    company = CompanyFile(name="Acme", body="## Reviewed (26 December 2026)\n\n- **Not this company:** https://acme.com/\n\n"
                                            "## Notes from 2025\n\nWebsite: acme.example")
    hosts = [cc.host(u) for u, _ in cc.candidate_sites(company)]
    assert "acme.example" in hosts and "acme.com" not in hosts


def test_a_rejected_board_is_cleared():
    company = CompanyFile(name="Acme", board_url="https://jobs.ashbyhq.com/acme",
                          body="## Reviewed (26 December 2026)\n\n- **Not its job board:** https://jobs.ashbyhq.com/acme\n")
    checked = cc.updated(company, cc.Check(website="https://acme.example", loads=True), date(2026, 12, 26))
    assert checked.board_url == ""


def test_the_check_replaces_its_own_board_but_not_one_typed_in():
    previous = ("## Checked (25 December 2026)\n\n- **Jobs:** 3 open on its Ashby board, https://jobs.ashbyhq.com/old "
                "(found by trying the company's name on the hiring system; confirm it is theirs)\n")
    found = cc.Check(website="https://acme.example", loads=True, board_url="https://jobs.ashbyhq.com/new", roles=5)
    own = CompanyFile(name="Acme", board_url="https://jobs.ashbyhq.com/old", body=previous)
    assert cc.updated(own, found, date(2026, 12, 26)).board_url == "https://jobs.ashbyhq.com/new"
    typed = CompanyFile(name="Acme", board_url="https://boards.greenhouse.io/acme", body=previous)
    assert cc.updated(typed, found, date(2026, 12, 26)).board_url == "https://boards.greenhouse.io/acme"


def test_guessing_a_board_skips_rejected_ones(monkeypatch):
    monkeypatch.setattr(cc, "validate", lambda board: (True, 4, None))
    skip = frozenset(cc.rejected_boards(cc.Review(not_boards=["https://jobs.ashbyhq.com/acmewidgets"])))
    board = cc.board_from_name(CompanyFile(name="Acme Widgets"), skip)
    assert board is not None and (board.platform.value, board.token) == ("greenhouse", "acmewidgets")


def test_a_lander_redirect_is_a_parked_domain():
    assert cc._LANDER.search('<html><head><script>window.onload=function(){window.location.href="/lander"}</script>')
    text = cc.checked_section(cc.Check(website="https://acme.dev", website_note="from the 2025 notes",
                                       parked=True, error="a parked domain"), date(2026, 12, 26))
    assert "https://acme.dev is a parked domain" in text and "did not load" not in text
