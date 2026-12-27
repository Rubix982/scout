"""Who funds what: reading funders' lists, leaving people out, joining one organisation's
mentions, and narrowing to the watch's topics. No network."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest

from src.db.init import close_con, get_con, init_tables
from src.funding import names, readers, store, view
from src.funding.readers import Grant, MapEntry, SiteFacts

AT = datetime(2026, 12, 27, 10, 0)


# --- names ----------------------------------------------------------------------------


def test_one_organisation_written_several_ways_meets_itself():
    assert names.norm_name("Goodfire") == names.norm_name("Goodfire AI") == names.norm_name("Goodfire, Inc.") \
        == names.norm_name("goodfire.ai") == "goodfire"
    assert names.norm_name("Agent Foundations Field Network (AFFINE)") == "agentfoundationsfieldnetwork"
    assert names.norm_name("Apollo Research") != names.norm_name("Apollo")
    assert names.site_domain("https://www.goodfire.ai/research?x=1") == "goodfire.ai"
    assert names.site_domain("team.example.co.uk") == "example.co.uk"
    assert names.not_an_organisation("linkedin.com") and not names.not_an_organisation("anthropic.com")
    assert names.display_name("DUKE UNIVERSITY") == "Duke University"


def test_people_are_not_organisations():
    for person in ("Katherine (Katie) Dammer", "Alex Turner", "Jane Doe"):
        assert not names.looks_like_org(person)
    for org in ("AI Safety Camp", "MATS", "George Mason University", "Lida Safety Research", "Catalyze Impact"):
        assert names.looks_like_org(org)


def test_amounts_are_summed_as_written():
    assert readers.parse_amount("$4,000 and $26,000") == 30000
    assert readers.parse_amount("$338,000 +$16,000‡") == 354000
    assert readers.parse_amount("$1.2M") == 1_200_000
    assert readers.parse_amount("undisclosed") is None


# --- grant lists ------------------------------------------------------------------------

SFF_PAGE = """
<table><tr><th>Round</th><th>Source</th><th>Organization</th><th>Amount</th><th>Receiving Charity</th><th>Purpose</th></tr>
<tr><td>SFF-2026</td><td>A funder</td><td>Agent Foundations Field Network (AFFINE) [Technical Research]</td>
    <td>$37,000 and $166,000</td><td>Principles of Intelligence</td><td>General support of Technical Research</td></tr>
<tr><td>SFF-2025</td><td>A funder</td><td>Apollo Research</td><td>$500,000</td><td>Apollo Research</td>
    <td>General support</td></tr>
</table>"""


def test_sff_reads_the_organisation_not_its_fiscal_sponsor():
    grants = readers.read_sff(SFF_PAGE).grants
    assert [g.recipient for g in grants] == ["Agent Foundations Field Network (AFFINE)", "Apollo Research"]
    first = grants[0]
    assert first.amount_usd == 203000 and first.year == 2026 and first.round == "SFF-2026"
    assert first.kind == "nonprofit"


def _next(data) -> str:
    return f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>'


def test_eafunds_keeps_organisations_and_drops_people_before_storing():
    page = _next({"props": {"pageProps": {"grantsList": [
        {"id": "a", "fund": "Long-Term Future Fund", "grantee": "Katherine (Katie) Dammer", "amount": 10000,
         "description": "Top-up", "round": "2026 Q2", "year": 2026},
        {"id": "b", "fund": "Long-Term Future Fund", "grantee": "Lida Safety Research", "amount": 121388,
         "description": "AI safety research grant", "round": "2026 Q1", "year": 2026},
        {"id": "c", "fund": "Animal Welfare Fund", "grantee": "Some Animal Charity", "amount": 1, "year": 2026},
    ]}}})
    reading = readers.read_eafunds(page, "Long-Term Future Fund")
    assert [g.recipient for g in reading.grants] == ["Lida Safety Research"]
    assert reading.left_out == 1
    assert "Dammer" not in json.dumps([g.__dict__ for g in reading.grants])


def test_award_searches_keep_only_awards_on_the_watchs_topics():
    relevant = view.relevance()
    payload = {"response": {"award": [
        {"id": "1", "title": "Variable stars and transients", "abstractText": "Astronomy with interpretable models.",
         "awardeeName": "CUNY HUNTER COLLEGE", "fundsObligatedAmt": "300000", "startDate": "01/01/2026"},
        {"id": "3", "title": "AI Institute for crop science", "abstractText": "Machine learning with transparency.",
         "awardeeName": "Somewhere State University", "fundsObligatedAmt": "9000000", "startDate": "01/01/2026"},
        {"id": "2", "title": "CAREER: Mechanistic interpretability of large language models",
         "abstractText": "We study circuits in language models.", "awardeeName": "Brown University",
         "fundsObligatedAmt": "500000", "startDate": "06/01/2025", "fundProgramName": "Robust Intelligence"},
    ]}}
    (g,) = readers.read_nsf(payload, relevant).grants
    assert g.recipient == "Brown University" and g.kind == "university" and g.year == 2025
    assert g.detail_url.endswith("AWD_ID=2") and g.amount_usd == 500000


def test_federal_awards_to_a_named_person_are_left_out():
    relevant = view.relevance()
    payload = {"results": [
        {"Award ID": "X1", "Recipient Name": "JOHN SMITH", "Award Amount": 1000,
         "Description": "AI safety evaluation of language models", "Start Date": "2025-01-01"},
        {"Award ID": "X2", "Recipient Name": "SCALE AI INC", "Award Amount": 2_000_000,
         "Description": "Red teaming and AI safety evaluation of frontier AI models", "Start Date": "2025-02-01",
         "generated_internal_id": "CONT_AWD_X2"},
    ]}
    (g,) = readers.read_usaspending(payload, relevant).grants
    assert g.recipient == "Scale AI Inc" and g.kind == "company"
    assert g.detail_url == "https://www.usaspending.gov/award/CONT_AWD_X2"


# --- portfolio pages ----------------------------------------------------------------------

PATHS_PAGE = """
<nav><a href="/portfolio/">Portfolio</a><a href="/focus-areas/ai/">Artificial Intelligence</a></nav>
<a href="https://menlovc.com/portfolio/goodfire/">View more</a>
<a href="https://menlovc.com/portfolio/goodfire/">Goodfire</a>
<a href="/portfolio/anthropic/" aria-label="View Anthropic company details"><img alt=""></a>
<a href="/portfolio/greylock-style/"><img alt="Gray Swan" src="x.svg"><p>Security and safety evaluations for AI agents.</p></a>
<a href="/portfolio/a/b/">Too deep</a>
"""


def test_a_portfolio_with_a_page_per_company():
    grants = readers.read_portfolio_paths(PATHS_PAGE, "https://menlovc.com/portfolio/", "/portfolio/").grants
    by_page = {g.detail_url.rsplit("/", 2)[-2]: g for g in grants}
    assert set(by_page) == {"goodfire", "anthropic", "greylock-style"}
    assert by_page["goodfire"].recipient == "Goodfire"          # a later link names what "View more" did not
    assert by_page["anthropic"].recipient == "Anthropic"
    assert by_page["greylock-style"].recipient == "Gray Swan"
    assert by_page["greylock-style"].purpose == "Security and safety evaluations for AI agents."


LINKS_PAGE = """
<a href="https://www.lionheart.vc/team">Team</a>
<a href="https://twitter.com/x">X</a>
<a href="https://lucidcomputing.ai/?ref=lh">GO TO WEBSITE</a>
<a href="https://softmax.com">Go to website</a>
<a href="https://techcrunch.com/story">Softmax raises a round</a>
<a href="https://example-article.com/post">An article about a company</a>
"""


def test_a_portfolio_that_links_each_companys_site():
    grants = readers.read_portfolio_links(LINKS_PAGE, "https://www.lionheart.vc/", "go to website").grants
    assert [(g.recipient, g.domain) for g in grants] == [("Lucidcomputing", "lucidcomputing.ai"),
                                                       ("Softmax", "softmax.com")]


def test_a16z_companies_come_from_the_pages_data():
    page = ('var d=[{"id":"1","logo_width":"","title":"Abridge","web":"https:\\/\\/abridge.com","overview":'
            '"Enterprise-grade AI for clinical conversations","stages":["Growth"]},'
            '{"id":"2","logo_width":"","title":"Espresso (Translucence Research Inc)","web":"","overview":"",'
            '"stages":[]},{"id":"3","logo_width":"","title":"[untitled]","web":""}];')
    grants = readers.read_a16z(page).grants
    assert [(g.recipient, g.domain, g.round) for g in grants] == [("Abridge", "abridge.com", "Growth"),
                                                                ("Espresso", None, None)]


def test_the_field_map_gives_what_each_organisation_does():
    page = """<li id="recABC" class="card cursor-pointer" data-card=""><div><h3><a href="https://www.goodfire.com/?utm_source=x"
      class="t">Goodfire<span class="visually-hidden"> (opens in new tab)</span></a></h3></div>
      <p class="paragraph-small color-white">Mechanistic interpretability lab.</p>
      <p class="paragraph-xs"><span class="visually-hidden">Category<!-- -->: </span>Empirical research</p></li>"""
    (e,) = readers.read_field_map(page)
    assert (e.name, e.domain, e.description, e.categories) == (
        "Goodfire", "goodfire.com", "Mechanistic interpretability lab.", "Empirical research")


def test_a_funders_page_about_a_company_names_it_and_links_its_site():
    page = """<html><head><title>SpaceX | Founders Fund</title><meta property="og:site_name" content="Founders Fund">
      <meta name="description" content="Rockets and spacecraft."></head><body>
      <a href="https://foundersfund.com/team">Team</a><a href="https://twitter.com/spacex">X</a>
      <a href="https://www.spacex.com/">Website</a></body></html>"""
    facts = readers.read_site(page, "https://foundersfund.com/company/spacex/", funder_page=True)
    assert (facts.name, facts.website, facts.description) == ("SpaceX", "spacex.com", "Rockets and spacecraft.")


# --- the funding view -----------------------------------------------------------------------


@pytest.fixture
def funding_db():
    init_tables()
    con = get_con()
    tables = ("fundings", "funders", "funding_sites", "funding_map")
    for t in tables:
        con.execute(f"DELETE FROM {t}")
    funders = [
        store.Funder("menlo", "Menlo", "venture", "https://menlovc.com/portfolio/", "paths"),
        store.Funder("juniper", "Juniper", "venture", "https://juniperventures.xyz/", "links"),
        store.Funder("sff", "SFF", "philanthropy", "https://survivalandflourishing.fund/", "sff"),
        store.Funder("gone", "Gone", "venture", "https://x.vc/", "none", note="cannot be read"),
    ]
    store.sync_funders(funders)
    store.save_reading("menlo", [
        Grant("Goodfire", detail_url="https://menlovc.com/portfolio/goodfire/", kind="company"),
        Grant("Arch", detail_url="https://menlovc.com/portfolio/arch/", kind="company"),
        Grant("Privly", detail_url="https://menlovc.com/portfolio/privly/", kind="company",
              purpose="Privacy software for payroll teams."),
    ], 0, AT)
    store.save_reading("juniper", [
        Grant("Goodfire", domain="goodfire.ai", kind="company"),
        Grant("Arch", domain="arch-robotics.com", kind="company"),
    ], 0, AT)
    store.save_reading("sff", [Grant("Goodfire AI", amount_usd=500000, round="SFF-2026", year=2026,
                                     purpose="General support", kind="nonprofit")], 0, AT)
    store.save_site("https://menlovc.com/portfolio/goodfire/", SiteFacts("Goodfire", None, "menlovc.com", "goodfire.ai"),
                    "ok", AT)
    store.save_site("goodfire.ai", SiteFacts("Goodfire", "Interpretability research lab.", "goodfire.com"), "ok", AT)
    store.save_map([MapEntry("rec1", "Goodfire", "goodfire.com", "Mechanistic interpretability lab.",
                             "Empirical research")], AT)
    yield con
    for t in tables:
        get_con().execute(f"DELETE FROM {t}")


def test_one_organisation_named_by_three_funders_is_one_row(funding_db):
    data = view.funding()
    goodfire = [o for o in data["orgs"] if o["name"] == "Goodfire"]
    assert len(goodfire) == 1
    g = goodfire[0]
    assert set(g["funders"]) == {"menlo", "juniper", "sff"}
    assert g["site"] == "goodfire.com"                       # goodfire.ai redirects there
    assert g["on_map"] and "interpretability" in g["topics"] and "safety" in g["topics"]
    assert g["total_usd"] == 500000 and g["latest_year"] == 2026
    assert g["description"] == "Mechanistic interpretability lab."


def test_two_companies_that_share_a_name_are_not_joined(funding_db):
    arch = [o for o in view.funding()["orgs"] if o["name"] == "Arch"]
    # Juniper's Arch has a site; Menlo's has none known yet, and "Arch" is too plain a name to join on
    assert sorted(o["funders"] for o in arch) == [["juniper"], ["menlo"]]


def test_words_like_privacy_count_only_for_organisations_about_ai(funding_db):
    privly = next(o for o in view.funding()["orgs"] if o["name"] == "Privly")
    assert not privly["ai"] and privly["topics"] == []


def test_funders_that_cannot_be_read_still_show(funding_db):
    rows = {f["id"]: f for f in view.funder_rows()}
    assert rows["gone"]["reader"] == "none" and rows["gone"]["note"] == "cannot be read"
    assert rows["menlo"]["organisations"] == 3


def test_a_funder_dropped_from_the_list_stops_showing(funding_db):
    store.sync_funders([store.Funder("menlo", "Menlo", "venture", "https://menlovc.com/portfolio/", "paths")])
    data = view.funding()
    assert [f["id"] for f in data["funders"]] == ["menlo"]
    assert all(set(o["funders"]) <= {"menlo"} for o in data["orgs"])


def test_the_funder_list_reads_and_every_reader_is_known():
    funders, map_spec = store.load_config()
    known = {"sff", "eafunds", "nsf", "usaspending", "a16z", "paths", "links", "none"}
    assert funders and all(f.reader in known for f in funders)
    assert all(f.note for f in funders if f.reader == "none")
    assert all(f.options.get("item_path") for f in funders if f.reader == "paths")
    assert len({f.funder_id for f in funders}) == len(funders)
    assert map_spec["url"].startswith("https://")


def test_a_community_on_a_platform_is_not_the_platform(funding_db):
    # the field map lists an AI safety Slack at slack.com; Slack the company is not it
    store.save_map([MapEntry("rec2", "AI Alignment Slack", "slack.com", "A community for AI safety.", "Community")], AT)
    store.save_reading("juniper", [Grant("Slack", domain="slack.com", kind="company")], 0, AT)
    slack = next(o for o in view.funding()["orgs"] if o["name"] == "Slack")
    assert not slack["on_map"] and slack["topics"] == []


def test_a_portfolio_company_is_not_an_ai_safety_group_that_shares_its_name(funding_db):
    store.save_map([MapEntry("rec3", "Kairos", "kairos-safety.org", "Fieldbuilding for AI safety.", "Training")], AT)
    store.save_reading("menlo", [Grant("Kairos", detail_url="https://menlovc.com/portfolio/kairos/", kind="company")],
                       0, AT)
    store.save_site("https://menlovc.com/portfolio/kairos/", SiteFacts("Kairos", "Sales software.", "menlovc.com",
                                                                        "kairos.com"), "ok", AT)
    kairos = next(o for o in view.funding()["orgs"] if o["name"] == "Kairos")
    assert kairos["site"] == "kairos.com" and not kairos["on_map"] and kairos["topics"] == []


def test_one_generic_word_does_not_put_a_portfolio_company_on_a_topic(funding_db):
    store.save_reading("juniper", [
        Grant("Mirage", domain="mirage.app", kind="company", purpose="Short-form video with frontier AI research."),
        Grant("Haize", domain="haizelabs.com", kind="company",
              purpose="Red teaming and jailbreak testing for AI models."),
    ], 0, AT)
    orgs = {o["name"]: o for o in view.funding()["orgs"]}
    assert orgs["Mirage"]["ai"] and orgs["Mirage"]["topics"] == []
    assert orgs["Haize"]["topics"] == ["safety", "model-safety"]


def test_weak_words_alone_do_not_put_a_portfolio_company_on_a_topic(funding_db):
    store.save_reading("menlo", [Grant("Ledgerly", domain="ledgerly.com", kind="company",
                                       purpose="AI-powered accountability and transparency for IT spend.")], 0, AT)
    store.save_reading("juniper", [Grant("Probe Labs", domain="probelabs.ai", kind="company",
                                         purpose="Interpretability tools with privacy built in, for AI teams.")], 0, AT)
    orgs = {o["name"]: o for o in view.funding()["orgs"]}
    assert orgs["Ledgerly"]["ai"] and orgs["Ledgerly"]["topics"] == []
    # a specific word carries its own topic; the weak word beside it adds no topic of its own
    assert orgs["Probe Labs"]["topics"] == ["interpretability"]


def test_a_companys_own_page_counts_not_just_its_pitch(funding_db):
    store.save_reading("juniper", [Grant("Quietlab", domain="quietlab.ai", kind="company")], 0, AT)
    store.save_site("quietlab.ai", SiteFacts("Quietlab", "Better AI for teams.", "quietlab.ai",
                                             text="We build red teaming and jailbreak testing for language models."),
                    "ok", AT)
    quiet = next(o for o in view.funding()["orgs"] if o["name"] == "Quietlab")
    assert quiet["topics"] == ["safety", "model-safety"]
    assert quiet["description"] == "Better AI for teams."            # the page text is read, never shown


def test_an_ai_safety_funds_ai_companies_count_as_ai_safety(funding_db):
    store.sync_funders([
        store.Funder("menlo", "Menlo", "venture", "https://menlovc.com/portfolio/", "paths"),
        store.Funder("juniper", "Juniper", "venture", "https://juniperventures.xyz/", "links", focus="safety"),
        store.Funder("sff", "SFF", "philanthropy", "https://survivalandflourishing.fund/", "sff"),
    ])
    store.save_reading("juniper", [
        Grant("Lucid Computing", domain="lucidcomputing.ai", kind="company", purpose="Hardware-backed AI assurance."),
        Grant("Calm", domain="calm.com", kind="company", purpose="Sleep, meditation and relaxation."),
    ], 0, AT)
    orgs = {o["name"]: o for o in view.funding()["orgs"]}
    assert orgs["Lucid Computing"]["topics"] == ["safety"] and orgs["Lucid Computing"]["focus_from"] == ["juniper"]
    assert orgs["Calm"]["topics"] == [] and orgs["Calm"]["focus_from"] == []


def test_a_site_read_keeps_the_opening_of_its_text():
    page = "<html><head><title>Haize Labs</title></head><body><h1>Red teaming for AI</h1><p>We test models.</p></body></html>"
    facts = readers.read_site(page, "https://haizelabs.com/")
    assert facts.name == "Haize Labs" and "Red teaming for AI We test models." in facts.text


def test_a_write_waits_for_a_database_held_by_another_process(monkeypatch):
    import duckdb

    monkeypatch.setattr(store.time, "sleep", lambda s: None)
    calls = []

    def write():
        calls.append(1)
        if len(calls) < 3:
            raise duckdb.IOException('Could not set lock on file "scout.db": Conflicting lock is held')
        return "stored"

    assert store.with_db(write) == "stored" and len(calls) == 3

    def broken():
        raise duckdb.IOException("disk full")

    with pytest.raises(duckdb.IOException):
        store.with_db(broken)


# --- from funding to the watches ---------------------------------------------------------


def test_a_funders_papers_are_found_by_its_openalex_id_and_the_topic_search(monkeypatch):
    from src.watch import fetch, net

    seen = {}

    class Answer:
        def json(self):
            return {"results": [{"id": "https://openalex.org/W1", "title": "Sparse autoencoders at scale",
                                 "publication_date": "2026-12-20", "authorships": [],
                                 "primary_location": {"landing_page_url": "https://example.org/p"}}]}

    monkeypatch.setattr(net, "get", lambda url, params=None, **kw: seen.update(params) or Answer())
    (item,) = fetch.fetch_openalex("F4320315389")
    assert seen["filter"].startswith("funders.id:F4320315389,title_and_abstract.search:")
    assert '"mechanistic interpretability"' in seen["filter"]
    assert item.title == "Sparse autoencoders at scale"
    fetch.fetch_openalex("A5033305045")
    assert seen["filter"] == "author.id:A5033305045"                # authors are unchanged


def test_organisations_found_through_funding_go_into_the_company_list(tmp_path, monkeypatch):
    from src.funding import companies

    (tmp_path / "goodfire.md").write_text('---\nname: "Goodfire"\ntype: "employer"\nlink: "https://goodfire.ai"\n'
                                          '---\n', encoding="utf-8")
    monkeypatch.setattr(companies, "COMPANIES_DIR", tmp_path)
    org = lambda name, **kw: {"name": name, "site": None, "url": None, "kind": "company", "topics": ["safety"],
                              "funders": ["juniper"], "focus_from": [], "on_map": False, "map_categories": None,
                              "grants": [{"funder": "juniper", "round": None, "amount_usd": None}], **kw}
    data = {
        "funders": [{"id": "juniper", "name": "Juniper Ventures"}, {"id": "sff", "name": "SFF"},
                    {"id": "us-national-science-foundation", "name": "NSF"},
                    {"id": "us-federal-contracts-and-grants", "name": "US federal"}],
        "topics": [{"key": "safety", "label": "AI safety"}],
        "orgs": [
            org("Goodfire", site="goodfire.ai"),                             # already on the list
            org("Haize Labs", site="haizelabs.com", url="https://haizelabs.com/", focus_from=["juniper"]),
            org("Apart Research", funders=["sff"], on_map=True, map_categories="Research support",
                grants=[{"funder": "sff", "round": "SFF-2025", "amount_usd": 300000}]),
            org("Somewhere University", kind="university", funders=["sff", "juniper"]),
            org("Plain Co"),                                                # one funder, no other signal
            org("One Award Institute", kind="organisation",                 # one NSF award, in both US sources
                funders=["us-national-science-foundation", "us-federal-contracts-and-grants"]),
            org("Off Topic Inc", topics=[], funders=["sff", "juniper"]),
        ],
    }
    found = companies.candidates(data)
    assert [o["name"] for o in found] == ["Haize Labs", "Apart Research"]
    assert [o["name"] for o in companies.candidates(data, everything=True)] == ["Haize Labs", "Apart Research",
                                                                               "Plain Co", "One Award Institute"]
    companies.write(found, data, date(2026, 12, 27))
    text = (tmp_path / "apart-research.md").read_text()
    assert 'origin: "funding"' in text and 'type: "employer"' in text
    assert "## Found through funding" in text and "- **SFF**: SFF-2025, $300k" in text
    assert "- **On AISafety.com's field map:** Research support" in text
    assert 'link: "https://haizelabs.com/"' in (tmp_path / "haize-labs.md").read_text()


def test_the_company_check_keeps_how_a_company_was_found():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import check_companies as cc

    body = "## Found through funding\n\nAdded 27 December 2026.\n\n- **SFF**: SFF-2025, $300k\n"
    section, rest = cc.split_funding(body)
    assert section.startswith("## Found through funding") and "$300k" in section and rest == ""
    checked = "## Checked (27 December 2026)\n\n- **Website:** https://apartresearch.com/\n"
    section, rest = cc.split_funding(checked + "\n" + body)
    assert "$300k" in section and rest.startswith("## Checked")


def test_people_named_among_organisations_are_left_out(monkeypatch):
    # the word lists macOS ships, cut down, so the test runs the same on any machine
    monkeypatch.setattr(names, "_word_lists", (
        {"priority", "philanthropy", "market", "compute", "payor", "research", "control"},
        {"John", "James", "Petr", "Jane", "David"},
    ))
    for person in ("John Wentworth", "Zvi Mowshowitz", "James Payor", "Petr Salaba", "Jane Doe c/o Lightcone"):
        assert names.looks_like_person(person), person
    for org in ("Rethink Priorities", "Longview Philanthropy", "Manifold Markets", "Atlas Computing",
                "The Unjournal", "Manifund", "Humans in Control", "Palisade Research", "MIRI"):
        assert not names.looks_like_person(org), org
    page = SFF_PAGE.replace("</table>", "<tr><td>SFF-2026</td><td>A funder</td><td>John Wentworth</td>"
                                        "<td>$100,000</td><td>Someone</td><td>General support</td></tr></table>")
    reading = readers.read_sff(page)
    assert "John Wentworth" not in [g.recipient for g in reading.grants] and reading.left_out == 1


def test_a_company_site_that_redirects_to_linkedin_is_not_read(monkeypatch):
    from src.funding import commands
    from src.watch import net

    asked = []

    class Redirect:
        status_code, headers, text = 301, {"Location": "https://www.linkedin.com/in/someone"}, ""

    def get(url, **kw):
        asked.append(url)
        assert kw.get("allow_redirects") is False
        return Redirect()

    monkeypatch.setattr(net, "get", get)
    site_key, facts, status, _ = commands._read_one("example-co.com", "https://example-co.com/", "site")
    assert facts is None and status == "refused: linkedin.com"
    assert asked == ["https://example-co.com/"]                     # LinkedIn itself is never asked


def test_a_link_on_every_one_of_a_firms_pages_is_not_a_companys_site(funding_db):
    store.save_reading("menlo", [Grant(n, detail_url=f"https://menlovc.com/portfolio/{n.lower()}/", kind="company")
                                 for n in ("Anthropic", "Mistral", "Cohere")], 0, AT)
    store.save_reading("juniper", [Grant("Anthropic", domain="anthropic.com", kind="company")], 0, AT)
    for n in ("anthropic", "mistral", "cohere"):          # the firm's sister site, linked from every page
        store.save_site(f"https://menlovc.com/portfolio/{n}/", SiteFacts(n.title(), None, "menlovc.com",
                                                                         "menlo-family.com"), "ok", AT)
    orgs = {o["name"]: o for o in view.funding()["orgs"]}
    assert orgs["Anthropic"]["site"] == "anthropic.com" and set(orgs["Anthropic"]["funders"]) == {"menlo", "juniper"}
    assert orgs["Mistral"]["site"] is None


def test_a_funders_name_for_a_company_beats_a_headline_on_its_site(funding_db):
    store.save_reading("sff", [Grant("Stainless", domain="stainless.com", kind="nonprofit")], 0, AT)
    store.save_site("stainless.com", SiteFacts("Anthropic acquires Stainless", None, "stainless.com"), "ok", AT)
    assert "Stainless" in {o["name"] for o in view.funding()["orgs"]}
