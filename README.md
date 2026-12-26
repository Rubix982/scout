# Scout

Tracks what companies are actually hiring for.

You keep a list of companies in [`companies/`](companies/), one Markdown file each.
Scout resolves each one's job board, pulls every open role into a local DuckDB, and diffs it run over run — so
new, closed and reopened roles surface on their own instead of you re-reading a
spreadsheet that quietly went stale.

It also ingests the [80,000 Hours job board](https://jobs.80000hours.org/) as a
curated feed — ~937 roles across ~386 organisations, weighted toward AI safety,
policy and biosecurity.

It also tells you what it *cannot* see, which matters more than it sounds.

**Personal data never goes in this repository.** The code and the company list
are public; anything about people (names, contact details, your own profile, the
inbox and notes) lives in `~/.scout` on your machine.

And it keeps a **watch** over what researchers and labs publish in
interpretability, knowledge editing, AI safety, model safety and AI ethics: it
follows their blogs, arXiv searches, authors and pages, and drafts a short dated
note each day from what came in. See [The watch](#the-watch).

---

## What it produces

```
Scout report -- run 4 (2026-09-08 15:54:45)
  database: ~/.scout/scout.db (schema v5)

Coverage
--------
  from the sheet           13 employers
    with a live board       5   (460 open roles)
    unresolved              8   see below
  from 80,000 Hours       386 organisations (907 open roles)
  sources excluded         13   boards, agencies, investors, communities
  unclassified             10   blank Type in the sheet

  31 talent-pool posting(s) set aside as not real vacancies

Since run 3
-----------
  appeared     0
  changed      0
  closed       5
  reopened     0

  Closed (5)
    wolt
      - Operations Associate, Courier Onboarding
      - Partnership Manager
      - Senior Account Manager, Restaurant
      - Staff Software Engineer, iOS
      - Support Associate (English speaking)

What they are hiring for (share of open roles)
----------------------------------------------
  affirm  (205 open)
    Consumer Engineering                  14.6%  ####....................    30
    Financial Platforms - Engineering     14.6%  ####....................    30
    Infrastructure Platform Eng           13.2%  ###.....................    27
    Checkout                               8.3%  ##......................    17

  wolt  (242 open)
    Order Fulfillment                     21.5%  #####...................    52
    Merchant acquisition SMB              11.2%  ###.....................    27
    Country Support                        7.4%  ##......................    18

80,000 Hours feed (907 roles, 367 organisations)
------------------------------------------------
  Roles carry MULTIPLE skill tags, so these shares do not sum to 100%
  and are not a partition -- unlike the department mix above.
    Research                              41.3%  ##########..............   375
    Software engineering                  25.7%  ######..................   233
    Operations                            19.2%  #####...................   174
    Information security                  17.6%  ####....................   160

  Organisations posting most:
    Anthropic                                    39
    OpenAI                                       27

Employers Scout cannot see (8)
------------------------------
    Clari                    no_board_url
    ada engage               no_board_url
    ...
```

That last section is deliberate. Affirm is ~42% engineering across three
engineering orgs; wolt is operations-led with engineering barely present. Those
are different companies to approach differently — and you can only trust that
comparison if you also know how much of the list is missing.

---

## Quickstart

Requires Python 3.11+ (developed on 3.14).

```bash
git clone git@github.com:Rubix982/scout.git
cd scout
make venv            # creates .venv and installs pinned deps
make run             # sync companies/ -> resolve boards -> snapshot roles -> report
```

### 1. The company list

Each file in `companies/` is one company: a few fields between `---` lines, then
whatever you know about it.

```markdown
---
name: "Wolt"
type: "employer"
link: "https://wolt.com"
board_url: "https://boards.greenhouse.io/wolt"
comments: ""
origin: "sheet"
---

## About

What the company does, how to apply, how to reach it.
```

The fields are the columns described under [The sheet](#3-the-sheet-optional).
Names must be unique. Only company-level information goes here: shared inboxes
like careers@ are fine, people's names and personal contact details are not.

`scripts/import_company_research.py FILE.xlsx` imports the "Company Research" tab
of a spreadsheet (Company, Company Info, Contact Info) into this folder. It reads
no other tab, and it takes out personal emails, phone numbers, personal LinkedIn
profiles, whole "Key People" sections, and the names listed in
`~/.scout/private-names.txt` (a private file: a list of names is personal data
too). `--names` lists the name-like words still in the text, to review before
importing.

`scripts/check_companies.py` then checks each imported company against its own
website and writes a dated "Checked" section above the original notes: whether
the site loads, a line in the company's own words, and its job board, whose
address goes into `board_url` so `make snapshot` follows it. Where several sites
share a company's name it keeps the address the notes give, unless another site
matches the notes clearly better, and flags the close calls for you. Once you
settle one, write the answer in the file's "Reviewed" section and the check
follows it from then on. Run it again whenever you like; it replaces its own
section and leaves the review and the notes alone. See
[`companies/README.md`](companies/README.md).

### 2. Google credentials (optional)

Without files in `companies/`, or with `SCOUT_COMPANIES=sheet`, Scout reads the
list from one Google Sheet instead, read-only. Follow
[`docs/google_auth_setup.md`](docs/google_auth_setup.md), then:

```bash
# place the downloaded service-account JSON here (git-ignored)
cp ~/Downloads/your-key.json secrets/gcp/gcloud_service_account.json

# create secrets/gcp/.env (git-ignored)
echo 'SHEET_URL=https://docs.google.com/spreadsheets/d/<your-id>/edit' > secrets/gcp/.env
```

Then **share the sheet with the service account's `client_email`** as Viewer.
Missing this step produces a `SpreadsheetNotFound` that reads like a bad URL.

You must also enable the **Google Sheets API** on the project. Scout does not use
the Drive API, and its OAuth scope is a single read-only Sheets scope — it can
never modify your data.

### 3. The sheet (optional)

One worksheet (default `Sheet1`) with these columns:

| Column | Required | Meaning |
| :-- | :-- | :-- |
| `Company Name` | yes | Primary key. Anything else is ignored if this is blank. |
| `Comments` | no | Free text, carried through untouched. |
| `Link` | no | Whatever link you had. Not used for resolution. |
| `Type` | no | `employer` · `board` · `agency` · `investor` · `community`. Blank ⇒ `unknown`. |
| `Board URL` | no | The employer's job-board **root**, e.g. `https://boards.greenhouse.io/wolt`. |

`Type` is the important one. See [Employers vs sources](#employers-vs-sources).

### 4. Run

```bash
make run        # sync companies -> resolve boards -> snapshot roles -> report
make report     # re-print the last report without re-fetching
```

---

## Commands

| | |
| :-- | :-- |
| `make run` | full pipeline: sync, resolve, snapshot, report |
| `make sync` | read `companies/` (or the sheet), resolve employer boards |
| `make snapshot` | fetch roles, record a snapshot, diff against the previous run |
| `make report` | print the report for the latest completed run |
| `make compass AREA=security` | print roles in an area with their stated requirements |
| `make backup` | write a compressed copy of the database, without private fields, to `data/snapshot/` |
| `make restore TO=<file>` | load `data/snapshot/` into a new database file |
| `make tests` | pytest with coverage |
| `make lock` | re-resolve `requirements.in` and re-pin `requirements.txt` |

Equivalent to `python -m src.cli <sync|snapshot|report|run>`.

For the watch: `make watch` (the daily run), `make watch-add URL=...`,
`make watch-note`, `make watch-sources`, `make schedule` and `make unschedule`.
See [The watch](#the-watch).

---

## The watch

The watch follows what researchers, labs and companies publish, and turns it into
a short dated note: a handful of items kept, the rest set aside for good so
nothing piles up. It is built to feed a daily field note on a blog, with each
item marked by how far you went with it (read, ran or checked) and a line in
your own words.

### Every day

```bash
make watch            # = python -m src.cli watch daily
```

That adds the default sources, reads your inbox, fetches every source, and
drafts `~/.scout/notes/YYYY-MM-DD.md`. Run `make schedule` once to have launchd
do it every day: the first time after 7 (`make schedule WATCH_HOUR=9` for another
hour) that you are logged in with the screen unlocked and the network is up.
launchd checks every 15 minutes and at login, so a Mac that wakes locked waits
for you instead of fetching offline. If every source still fails, no note is
drafted and the next check tries again. The log is `~/.scout/logs/watch.log`.

`make ui` opens the watch page at http://127.0.0.1:8765, on this machine only:
everything the watch collected, newest first, with filters for field, source and
note status, and a search box. **Pick for a writeup** keeps an item under Picked,
with a line on why. **Start writeup** on a pick makes `~/code/<name>/CARD.md`
(`SCOUT_WRITEUPS_DIR` for another folder), filled in from the item. The page opens
the database only for the moment of each request, so the daily run is never locked
out.

The note is MDX for the Open Concept Lab blog and starts as `draft: true`. To
finish it: under each item keep one depth word and write your line, or delete
the item. `python -m src.cli watch check` counts what is left to do.

### Adding sources

Paste links into `~/.scout/inbox.txt`, one per line, whenever you find them:

```
https://example.org/blog/some-post
https://example.org/blog/some-post | why it caught me
https://lnkd.in/abc123 | why | the post I found it in
author: Jane Doe | why
```

The next run (or `python -m src.cli watch inbox`) adds them. Lines that work
move to `inbox-done.txt`; lines that fail stay with the reason. One at a time:
`make watch-add URL=... WHY="..."`.

| You paste | Scout |
| :-- | :-- |
| a blog post | follows the blog's feed and saves the post for the next note |
| a blog with no feed | watches the listing page for new posts (and reads each new post's title), or for a change in its text |
| an arXiv or Hugging Face paper | saves it for the next note |
| an arXiv author page, a GitHub repo or user, a Substack, a Medium author, a YouTube channel | follows its feed |
| `author: Name` | follows the first OpenAlex match; `watch add-author Name` lists matches to pick from |
| a LinkedIn, X or Google Scholar page | nothing; it says what to add instead |

LinkedIn, X and Google Scholar don't allow automated reading, so the watch
never reads them. A LinkedIn short link (`lnkd.in`) is followed once, like a
click, to the page it points to. The reason you give and the post you found a
link in stay in the local database; they never go into a note.

### Followed closely

Some sources you want every word of. These go into the note in full, in their
own section and outside the ten-item cap, and a Mac notification tells you when
they publish. By default that is **80,000 Hours** (its articles and its
podcast) and **Goodfire** (its research page). Make any source one with
`python -m src.cli watch follow NAME`; undo it with `--off`.

The notification comes from AppleScript, so nothing leaves the machine. macOS
treats it as coming from Script Editor, and drops it silently until Script Editor
is allowed to notify. Script Editor only appears in System Settings →
Notifications after it has asked once, so on a new Mac: open Script Editor, run
`display notification "test"`, and click Allow. `SCOUT_NOTIFY=0` turns
notifications off. A
post that reaches Scout through two feeds (80,000 Hours publishes each episode in
both of its feeds) notifies once and appears once.

80,000 Hours' job board is separate: Scout already reads it as a role feed (see
[The 80,000 Hours feed](#the-80000-hours-feed)).

### What it follows by default, and how it ranks

[`src/watch/seeds.toml`](src/watch/seeds.toml) lists the default sources
(research groups and newsletters with feeds, pages without one, five arXiv
searches) and the topic terms. An item's score is 3 for each term in its title
and 1 for each in its summary. Fields take turns filling the note, at most three
items come from one source, and cross-posts with the same title appear once.
Edit the file to change any of it; `python -m src.cli watch remove NAME` stops
a default source and keeps it stopped.

On a source's first fetch, only items from the last seven days count as new;
older ones are kept as background, so adding a blog with a long archive doesn't
flood the next note.

| | |
| :-- | :-- |
| `watch daily` | seed, inbox, fetch, then draft today's note |
| `watch add URL [--why] [--via]` | follow a source or save an item |
| `watch add-author NAME [--pick N]` | follow an author's papers through OpenAlex |
| `watch inbox` | add everything in `~/.scout/inbox.txt` |
| `watch fetch [--only NAME]` | fetch every source |
| `watch note [--date] [--force] [--keep N]` | draft a day's note |
| `watch sources [-v] [--all]` | list sources, their last fetch and errors |
| `watch remove NAME` | stop following a source |
| `watch follow NAME [--off]` | follow a source closely: every item, and a notification |
| `watch check [PATH]` | count items still missing a depth word or your line |

All as `python -m src.cli watch <command>`.

---

## Employers vs sources

The central concept, and the thing that took the longest to get right.

A list of "companies I'm interested in" is usually two different kinds of thing:

- an **employer** yields *roles* — track its board
- a **source** yields *companies* — a job board, recruiting agency, VC portfolio,
  or community

Scout originally treated everything as an employer, which is why an early
measurement of board-resolution rate came out at 19%: roughly 16 of 36 rows were
sources that no ATS could ever resolve. Worse, two of the apparent "successes"
were wrong in a way that corrupts analysis — a recruiting agency contributed 47
of its *clients'* roles, and Greenhouse-the-vendor contributed its own 18.

So `Type` gates everything. Only `employer` rows are resolved and tracked.
Everything else is recorded and visibly excluded, with the exclusion reported as
a count.

A blank `Type` becomes `unknown`, never `employer`. That is on purpose: guessing
`employer` would put an untriaged row into the tracked set, where a failure to
resolve is indistinguishable from a genuine coverage gap. An *unrecognised*
value fails the sync loudly, naming the row — a typo must not silently become
`unknown` either.

---

## How resolution works

Scout needs a platform and a board token per employer, e.g.
`greenhouse` + `wolt`. It gets them by parsing the `Board URL` you supply.

**Manual entry is the primary path, not a fallback.** Automatic resolution was
measured at 7 of 36 rows (19%), with a ceiling around 31% even after adding three
more platforms — 13 of 18 employers run career pages with no ATS signature at
all, and board tokens are neither derivable from company names nor present in
careers-page HTML (pages ship an empty `<div>` and inject the token via
JavaScript). Pasting a board root is one click from a careers page.

Supported for fetching: **Greenhouse** (US and EU — separate tenancies, a token
valid on one 404s on the other), **Lever**, **Ashby**.

Recognised but not yet fetchable: Workable, SmartRecruiters, JazzHR, Rippling,
Workday, Teamtailor, Personio, Recruitee. Recognising more than we can read is
deliberate — it lets an employer be reported `platform_unsupported` ("we know
what they use, we can't read it yet") rather than the useless `token_not_found`.

Every employer gets a `company_ats` row whether or not it resolved, with a
reason: `no_board_url`, `unrecognised_url`, `no_token_in_url`,
`platform_unsupported`, `board_unreachable`, `board_empty`. Nothing is silently
absent.

Validation is **content-based, never status-code-based**: SmartRecruiters returns
HTTP 200 with `totalFound: 0` for companies that do not exist, so a 200 alone
proves nothing.

---

## Heading-checks

```bash
make compass AREA=security
```

Prints up to 8 roles — one per organisation, ranked by how much each actually
*states* about the area — with the requirements pulled from their job
descriptions, and the URL to read further.

This exists to serve a habit, not to replace it: fetch 5–10 relevant job
descriptions so the question *"which of these stated needs does my current work
produce evidence for?"* can be asked against real text. Scout does not answer
that question. It does not score alignment, keep heading-check history, or
suggest what to work on next — that judgment needs to know the work being
checked, which a corpus cannot see, and automating it would be the trap rather
than the tool.

Every run prints the corpus composition first, because absence is easy to
misread. With 67% of roles currently coming from a board curated for AI safety
and policy, a term returning nothing says something about the corpus, not about
demand.

## The 80,000 Hours feed

A second source, and a different shape. Where an ATS board must be *resolved*
per employer, this one arrives whole: 937 roles across 386 organisations from a
single request against the board's public Algolia index (search-only credentials,
published in the board's own page source; `robots.txt` is fully permissive).

That matters because it sidesteps the constraint everything else here runs into.
Board-token resolution tops out around 31%; the feed needs none, and roughly
triples the corpus.

Three things are modelled deliberately:

- **Provenance is kept.** Feed roles are stored under `platform="80000hours"`, so
  they can never collide with a first-party ATS role and the report can attribute
  them. 80k *curates* — 605 of 937 roles are tagged "AI safety & policy" — so its
  distribution reflects its editorial focus as much as the market's. Pooling it
  with first-party data would hide that.
- **Tags are not departments.** 80k labels roles with `tags_skill` (Research,
  Software engineering, Information security, …), which covers 100% of roles and
  is cleaner than ATS departments. But 53% of roles carry *more than one* tag,
  while a department partitions. They get their own `tags` column and their own
  report section, labelled as non-partitioning, rather than being coerced into
  `department`.
- **Its evergreen flag is authoritative.** 80k marks talent-pool postings itself
  (30 of 937). Where a source states it, Scout believes it and does not guess
  from the title.

Discovered organisations are written with `source = '80000hours'`, which keeps
them out of two things they do not belong in: the sheet's delta sync, which
deletes rows absent from the sheet, and ATS resolution, since their roles already
arrive and an absent board URL is not a coverage gap for them.

A failed feed request closes nothing — the same guardrail the ATS path uses. A
*successful* fetch that omits a role does close it, because the whole feed is
fetched at once and absence is then real information.

## How diffing works

Roles are keyed on `(platform, token, external_id)` — the ATS's own id, **never
the title**. Real data forces this: wolt lists "Grocery Associate" 14 times under
distinct ids, "Sales Manager" 7 times; affirm lists "Analyst II, Full Stack
(Revenue Analytics)" twice. Title-keying would collapse them and churn every run.
A rename is recorded as `changed`, not as one role closing and another appearing.

Change detection compares normalised **content**, not timestamps. Only Greenhouse
reports `updated_at`; Lever and Ashby expose creation time only, so a
timestamp-based design would silently never detect changes on two of three
platforms.

**A failed fetch closes nothing.** Roles are only closed for a company whose
fetch actually succeeded, so one network blip cannot mark an entire company's
roles as closed and report it to you as a hiring freeze. "Fetched, zero roles"
and "fetch failed" are kept strictly apart.

Evergreen postings — "Don't see the role you're looking for? Join our Talent
Community!" — are real board entries that are not vacancies. Scout flags them by
title heuristic, excludes them from counts, **and reports how many it set aside**,
since the heuristic runs on free text. "Talent Acquisition Partner" and
"Community Manager" are real jobs and are not flagged.

---

## Data

Everything lands in `~/.scout/scout.db` (DuckDB), outside the repo. Override with
`SCOUT_DB_PATH`.

`make backup` keeps a copy in the repository, at `data/snapshot/`: every table as
Parquet with zstd compression (under a megabyte, where the database file is
hundreds), plus DuckDB's `schema.sql` and `load.sql`. Because the repository is
public, the copy leaves out the reason you gave for saving or picking an item,
where you found a link, the full path of a writeup folder (only its name is kept),
and the full text of job ads (`roles.raw`, which names recruiters and staff, with
their emails and profiles). Run it when you want a new copy and commit the result.
`make restore TO=~/.scout/scout.db` rebuilds a database from it, into a file that
does not exist yet; the next `make snapshot` fetches the ad text again for roles
still open.

| Table | |
| :-- | :-- |
| `companies` | name, comments, link, `entity_type`, `board_url`, `source` (`sheet` or a feed) |
| `company_ats` | resolved platform/token per employer, with status and reason |
| `roles` | one row per role, with `first_seen` / `last_seen` / `closed_at`, `tags`, and the raw payload |
| `role_changes` | append-only audit trail: appeared / changed / closed / reopened |
| `runs` | one row per snapshot, including how many boards failed |
| `schema_version` | applied migrations |

Schema changes go through ordered, transactional migrations in
`src/db/migrations.py`. Append a `Migration`; never edit one that has shipped.
The five outreach-era tables (`email_drafts`, `company_contacts`, …) remain from
the original design — nothing reads or writes them.

The database is rebuildable from `companies/` (or the sheet) in one `make run`, with one exception:
**accumulated run history cannot be re-fetched.** If you wipe it you lose the
diffs.

---

## What Scout deliberately does not do

- **No trend claims.** With little history, "they're investing in X" fails
  against the null hypothesis that a big company simply posts a lot of
  everything. The report states shares and deltas; it does not editorialise.
  A test asserts the output contains no trend language.
- **No alignment scoring.** Ranking roles against your profile needs the role
  corpus to exist first. Tracked as thread `T-004`.
- **No LLM enrichment.** The original design asked GPT-4o "any recent news about
  {company}?" with no web access, intending to "simulate web-like search." A
  model answering from training data cannot be the freshness mechanism for a
  system whose purpose is staying current. See decision `O-001`.
- **No writes to your sheet.** The sheet is input; everything derived lives in
  DuckDB. Keeps the data flow one-directional and the credential harmless.
- **No outreach.** No contact discovery, no email drafting, no sending. The
  original design for all of it is archived at
  [`docs/outreach-design-archive.md`](docs/outreach-design-archive.md) — kept as
  a record, not a roadmap.

---

## Repo conventions

| | |
| :-- | :-- |
| `plan.md` | objective, phase, ticket ledger, design re-passes |
| `threads.md` | open research questions (`T-` ids), tree-structured |
| `CHANGELOG.md` | one line per closed ticket |
| `agents/shared/findings.md` | measurements, with confidence levels |
| `agents/shared/decisions.md` | engineering decisions, with what would make us revisit |
| `agents/*/tickets.md` | tickets by role — `O-` orchestrator, `R-` researcher, `E-` engineer, `D-` documentor |

Findings and decisions are append-only. If you want to know *why* something is
shaped the way it is, those two files are the answer — including the cases where
a measurement falsified the design and it had to change.

Nothing here is committed to the database or the sheet; it is all plain markdown.

---

## Status

v1 works end to end, over two sources: **1,398 open roles** — 460 from 5
first-party ATS boards, 937 from the 80,000 Hours feed.

Sheet coverage is **5 of 13 employers** with a board URL. Raising that is data
entry, not engineering — add `Board URL` values to the sheet.

Deferred and tracked: automatic token resolution as an assist (`E-004`), refresh
cadence versus diff noise (`T-002`), competitor/peer set definition (`T-003`),
alignment mechanics (`T-004`), harvesting sources to discover companies
(`T-006`).
