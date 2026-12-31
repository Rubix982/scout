"""Who funds each company on the Hiring page: the join, and working it out only once."""

from src.funding.view import backers
from src.watch import ui


def org(name, site, company):
    return {"name": name, "site": site, "description": "d", "topics": ["safety"], "funders": ["f"], "grants": [],
            "text": "long", "hiring": {"company": company, "open": 1} if company else None}


def test_a_company_is_not_joined_to_another_site_with_its_name():
    data = {"topics": [], "funders": [], "orgs": [
        org("Alloy", "alloy.ai", "Alloy"), org("Lab", "lab.org", "Lab"), org("Same", "same.com", "Same"),
        org("Not hiring", "x.com", None), org("Unlisted", "y.com", "Unlisted")]}
    companies = [{"name": "Alloy", "link": "https://www.alloy.com/"}, {"name": "Lab", "link": None},
                 {"name": "Same", "link": "https://same.com/about"}]
    found = backers(data, companies)["companies"]
    assert backers(data, companies)["on_topic"] == 5
    assert set(found) == {"Lab", "Same"}            # alloy.com is not alloy.ai; no site at all is no conflict
    assert set(found["Lab"]) == {"site", "description", "topics", "funders", "grants"}


def test_a_later_match_can_still_be_the_right_one():
    data = {"topics": [], "funders": [], "orgs": [org("Alloy", "alloy.ai", "Alloy"), org("Alloy", "alloy.com", "Alloy")]}
    assert backers(data, [{"name": "Alloy", "link": "https://alloy.com"}])["companies"]["Alloy"]["site"] == "alloy.com"


def test_funding_is_worked_out_again_only_when_the_database_changes(tmp_path, monkeypatch):
    db, calls = tmp_path / "scout.db", []
    db.write_text("1")
    monkeypatch.setattr(ui, "db_path", lambda: db)
    monkeypatch.setattr(ui, "get_con", lambda: None)
    monkeypatch.setattr(ui, "_funding_kept", {})
    monkeypatch.setattr("src.funding.view.funding", lambda con: calls.append(1) or {"n": len(calls)})
    assert [ui._funding()["n"], ui._funding()["n"]] == [1, 1]
    import os
    os.utime(db, ns=(1, 1))
    assert ui._funding()["n"] == 2
