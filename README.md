# Scout

Scout keeps two watches for one person, on their own Mac, and a map of who funds the work they follow.

- **The research watch** follows what researchers and labs publish in
  interpretability, knowledge editing, AI safety, model safety and AI ethics. Each
  day it drafts a short note from what came in, and a local page shows everything
  it has collected, where you pick the items worth a writeup.
- **The hiring watch** tracks what a list of companies is hiring for. It reads each
  company's own job board and the [80,000 Hours job board](https://jobs.80000hours.org/),
  and compares every run with the last, so new, closed and reopened roles show up
  on their own. It also says which companies it cannot see.
- **Who funds what** reads the published lists of philanthropic funders, US
  government award searches and venture firms' portfolio pages. It ties each funder to
  the organisations it funds, keeps the ones working on the research watch's topics,
  and says which of those the hiring watch sees hiring.

A read-only copy of both, built from the latest database snapshot in this repository,
is at **[rubix982.github.io/scout](https://rubix982.github.io/scout/)**.

**Personal data never goes in this repository.** The code and the company list are
public; anything about people (names, contact details, your own profile, your inbox,
notes and the reasons you give for saving or picking things) lives in `~/.scout` on
your machine.

Contents: [Quickstart](#quickstart) ·
[The research watch](#the-research-watch) ·
[The hiring watch](#the-hiring-watch) ·
[Who funds what](#who-funds-what) ·
[Data and backups](#data-and-backups) ·
[What Scout does not do](#what-scout-does-not-do) ·
[Repo conventions](#repo-conventions) ·
[Status](#status)

---

## Quickstart

Requires Python 3.11+ (developed on 3.14) and macOS for the schedule and notifications.

```bash
git clone git@github.com:Rubix982/scout.git
cd scout
make venv        # creates .venv and installs pinned dependencies

make watch       # the research watch: fetch every source, draft today's note
make ui-service  # build the page (needs Node 22) and keep it running at http://127.0.0.1:8765 (launchd)
make schedule    # run the research watch once a day (launchd)

make run         # the hiring watch: read companies/, find boards, snapshot roles, report

make funding     # who funds what: read every funder, then up to 150 company sites
```

---

## The research watch

Everything the watch collects goes into one database on your Mac. From there it
drafts a short note each day and fills a page with every item, and a writeup starts
only from an item you pick.

```mermaid
---
title: How an item travels from a source to a writeup
config:
  flowchart:
    wrappingWidth: 260
---
flowchart TB
  sources["<b>Research sources</b><br/>[External systems]<br/>Blogs, lab pages, arXiv, OpenAlex"]:::external
  daily["<b>Daily run</b><br/>[Container: Python, launchd]<br/>Once a day after 07:00, when you are logged in and online"]:::container
  db[("<b>Watch database</b><br/>[Container: DuckDB in ~/.scout]<br/>Every item collected, and your picks")]:::container
  note["<b>Daily note</b><br/>[Container: MDX draft]<br/>Up to ten items a day"]:::container
  page["<b>Watch page</b><br/>[Container: local web page, make ui]<br/>Every item, with filters"]:::container
  card["<b>Writeup folder</b><br/>[Container: ~/code/name/CARD.md]<br/>One card open at a time"]:::container
  blog["<b>Open Concept Lab</b><br/>[External system]<br/>Where notes and writeups are published"]:::external
  you(["<b>You</b><br/>[Person]<br/>Read, pick and write"]):::person
  sources -->|"new items"| daily
  daily -->|"stores every item in"| db
  daily -->|"drafts the day's best items into"| note
  db -->|"every item, and your picks"| page
  you -->|"pick items on"| page
  page -->|"Start writeup creates"| card
  you -->|"add a depth word and a line to"| note
  note -->|"published by hand on"| blog
  card -->|"the writeup, published by hand on"| blog
  subgraph key[Key]
    direction LR
    k1(["Person"]):::person
    k2["Part of Scout"]:::container
    k3["System outside Scout"]:::external
  end
  blog ~~~ key
  style key fill:#ffffff,stroke:#aaaaaa,stroke-dasharray:4 3
  classDef person fill:#08427b,color:#fff,stroke:#052e56
  classDef container fill:#438dd5,color:#fff,stroke:#2e6295
  classDef external fill:#8a8a8a,color:#fff,stroke:#5c5c5c
```
*Figure 1. Everything collected lands in one local database; the note keeps up to ten items a day, the page shows all of them, and a writeup starts only from an item you pick.*

### How a day works

`make schedule` installs a launchd job that tries every 15 minutes and at login. The
day's run goes ahead once: the first try after 07:00 (`make schedule WATCH_HOUR=9`
for another hour) when you are logged in with the screen unlocked and the network is
up. A Mac that wakes locked waits for you instead of fetching into a dead network.
`make unschedule` removes the job. The log is `~/.scout/logs/watch.log`.

Each run adds any new default sources, reads your inbox, fetches every source, and
drafts `~/.scout/notes/YYYY-MM-DD.md`:

- **What counts as new.** On a source's first fetch, only items from the last seven
  days count as new; older ones are kept as background, so a blog with a long
  archive does not flood the next note.
- **What makes the note.** An item scores 3 for each topic term in its title and 1
  for each in its summary. The five fields take turns filling the note, at most
  three items come from one source, and a post that arrives through two sources
  appears once. Up to ten items are kept; the rest are set aside for good, so
  nothing piles up. Items you saved by hand and items from sources you follow
  closely go in outside the ten.
- **When a site refuses.** A rate limit, a busy server or a timeout is tried twice
  more, after 15 and 45 seconds (or after the wait the server asks for, up to five
  minutes). If arXiv's API still refuses, that search and the rest of the day's
  arXiv searches go through OpenAlex instead; a paper is keyed by its arXiv number
  whichever way it came, so it is never listed twice.
- **When everything fails.** If every source fails, no note is drafted, and the
  next try runs again.

The note is MDX for the Open Concept Lab blog and starts as `draft: true`. Under each item, keep one depth word (**read**, **ran** or
**checked**: how far you went with it) and write a line of your own, or delete the
item. `python -m src.cli watch check` counts what is left. Publishing it is up to you.

### The watch page

![The watch page: the New tab, with filters for field, source and note status, and the first item of the day](docs/images/watch-page.png)

`make ui-service` keeps the page running at http://127.0.0.1:8765, on this machine
only: launchd starts it when you log in and again if it stops, so there is nothing
to start by hand. It runs the code as it was when it started; after a pull or a change
of branch, `make ui-service` again restarts it. `make ui-unservice` stops it, and
`make ui` serves the page once, in a terminal. Its log is `~/.scout/logs/ui.log`.

- **New** holds items found since each source's first fetch, newest day first.
  **Archive** holds what a first fetch found already published. **Picked** holds
  what you chose to write up.
- **Filters**: search (titles, summaries, authors, sources), field, source, note
  status (in a note, set aside, not in one yet), and sources you follow closely.
  Each filter's counts are for the tab in view; a filter that finds nothing says
  which tab holds its items.
- **Each item** shows its source, date and authors, the field it matched best with
  the terms that matched, whether it made a note, and the summary. An item you
  saved by hand also shows your reason, which stays on your machine.
- **Pick for a writeup** asks for an optional line on why and moves the item to
  Picked.
- **Start writeup** on a pick suggests a folder name, which you can change, and
  creates `~/code/<name>/CARD.md` (`SCOUT_WRITEUPS_DIR` for another folder). A
  started pick can open its folder in Finder, or be marked done or dropped.

The page opens the database only for the moment of each request, so the daily run
is never locked out. It refuses write requests that do not come from the page
itself, so another website open in your browser cannot add picks or create folders.

### From a pick to a writeup

1. **The note is the daily log.** A few items a day, each with how far you went and
   one line in your own words.
2. **A pick is a queue entry.** Anything worth more than a line, with a reason. Picks
   cost nothing and commit you to nothing.
3. **A card is the work.** Start writeup turns one pick into a folder with a
   `CARD.md`. Its first lines name the item it came from (link, source, date) and
   your reason. Then come six fields to fill in before any work starts: where things
   stand, the one action, why it is worth doing, what it would change, the
   conclusion for each possible outcome, and what is lost if it is never done.
4. **One card is open at a time.** The page asks before opening a second.
5. **A card closes with a number, or with a sentence that could have come out the
   other way.** Mark the pick done on the page; publish the writeup by hand.

Scout drafts nothing in your voice. The note and the card are skeletons with
placeholders for your own words.

### Sources

[`src/watch/seeds.toml`](src/watch/seeds.toml) lists the default sources and the
topic terms. Thirty-seven sources, read four ways:

| Kind | How it is read | Default sources |
| :-- | :-- | :-- |
| Feed (16) | RSS or Atom | Transformer Circuits, Alignment Forum, LessWrong (curated), Redwood Research, METR, AI Safety Newsletter, Import AI, EleutherAI, Google DeepMind, OpenAI, Hugging Face, Montreal AI Ethics Institute, AI Now Institute, Neel Nanda's posts, 80,000 Hours and its podcast |
| Page (6) | A listing page with no feed: its new links (the site's menus, header and footer are skipped), paths in the page's own data, or a change in its text | Anthropic research, Apollo Research, UK AI Security Institute, Transluce, Goodfire research, NDIF's research highlights |
| arXiv search (5) | arXiv's API, newest first, or OpenAlex when arXiv refuses | interpretability; knowledge editing and latent knowledge; AI safety; model safety; AI ethics |
| OpenAlex (10) | An author's papers, the papers citing one paper, or new papers that acknowledge a funder and match the `[funded_work]` search | David Bau; Neel Nanda's papers; research using NDIF (the works citing the NNsight and NDIF paper); papers funded by Open Philanthropy, NSF, Schmidt Sciences, DARPA, the Future of Life Institute, UK Research and Innovation and the European Research Council |

The five fields are interpretability, knowledge and latent information, AI safety,
model safety and security, and AI ethics and governance.

**Followed closely.** Some sources you want every word of: every new item goes into
the note, outside the ten, and a Mac notification says when they publish. By default
that is 80,000 Hours (its articles and its podcast) and Goodfire. Make any source one
with `python -m src.cli watch follow NAME`; undo it with `--off`. The notification
comes from AppleScript, so nothing leaves the machine. macOS treats it as coming from
Script Editor and drops it silently until Script Editor may notify, and Script Editor
only appears in System Settings → Notifications after it has asked once: on a new
Mac, open Script Editor, run `display notification "test"`, and click Allow.
`SCOUT_NOTIFY=0` turns notifications off.

**Adding sources.** Paste links into `~/.scout/inbox.txt`, one per line, whenever you
find them:

```
https://example.org/blog/some-post
https://example.org/blog/some-post | why it caught me
https://lnkd.in/abc123 | why | the post I found it in
author: Jane Doe | why
```

The next run (or `python -m src.cli watch inbox`) adds them. Lines that work move to
`inbox-done.txt`; lines that fail stay, with the reason. One at a time:
`make watch-add URL=... WHY="..."`.

| You paste | Scout |
| :-- | :-- |
| a blog post | follows the blog's feed and saves the post for the next note |
| a blog with no feed | watches the listing page for new posts (and reads each new post's title), or for a change in its text |
| an arXiv or Hugging Face paper | saves it for the next note |
| an arXiv author page, a GitHub repo or user, a Substack, a Medium author, a YouTube channel | follows its feed |
| `author: Name` | follows the first OpenAlex match; `watch add-author Name` lists matches to pick from |
| a LinkedIn, X or Google Scholar page | nothing; it says what to add instead |

LinkedIn, X and Google Scholar don't allow automated reading, so the watch never
reads them. A LinkedIn short link (`lnkd.in`) is followed once, like a click, to the
page it points to. The reason you give and the post you found a link in stay in the
local database; they never go into a note.

**Changing the defaults.** Edit `seeds.toml`. When a default source is removed or
replaced there, the next run stops following the old one (its items stay stored and
leave the page; picks of them stay under Picked). Sources you added yourself are
never touched. `python -m src.cli watch remove NAME` stops any source and keeps it
stopped.

80,000 Hours' job board is a separate thing: the hiring watch reads it as a role
feed (see [The 80,000 Hours feed](#the-80000-hours-feed)).

### Commands

| | |
| :-- | :-- |
| `make watch` | the daily run now: seed, inbox, fetch, draft today's note |
| `make ui` | the watch page (`watch ui --port N --no-open`) |
| `make schedule` / `make unschedule` | install or remove the daily launchd job |
| `make watch-add URL=... WHY=...` | follow a source or save an item |
| `make watch-note` | draft today's note again from what has come in |
| `make watch-sources` | list sources, their last fetch and errors |
| `watch add-author NAME [--pick N]` | follow an author's papers through OpenAlex |
| `watch inbox` | add everything in `~/.scout/inbox.txt` |
| `watch fetch [--only NAME]` | fetch every source, or the ones matching NAME |
| `watch note [--date] [--force] [--keep N]` | draft a day's note |
| `watch remove NAME` | stop following a source |
| `watch follow NAME [--off]` | follow a source closely: every item, and a notification |
| `watch check [PATH]` | count note items still missing a depth word or your line |

The `watch` ones run as `python -m src.cli watch <command>`.

---

## The hiring watch

### The company list

Each file in [`companies/`](companies/) is one company: a few fields between `---`
lines, then whatever you know about it.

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

Names must be unique. Only company-level information goes here: shared inboxes like
careers@ are fine, people's names and personal contact details are not.

`scripts/import_company_research.py FILE.xlsx` imports the "Company Research" tab of a
spreadsheet (Company, Company Info, Contact Info) into this folder. It reads no other
tab, and it takes out personal emails, phone numbers, personal LinkedIn profiles,
whole "Key People" sections, and the names listed in `~/.scout/private-names.txt` (a
private file: a list of names is personal data too). `--names` lists the name-like
words still in the text, to review before importing.

`scripts/check_companies.py` then checks each imported company against its own
website and writes a dated "Checked" section above the original notes: whether the
site loads, a line in the company's own words, and its job board, whose address goes
into `board_url` so `make snapshot` follows it. Where several sites share a company's
name it keeps the address the notes give, unless another site matches the notes
clearly better, and flags the close calls. Once you settle one, write the answer in
the file's "Reviewed" section and the check follows it from then on. Run it again
whenever you like; it replaces its own section and leaves the review and the notes
alone. See [`companies/README.md`](companies/README.md).

### Employers vs sources

The central concept, and the thing that took the longest to get right.

A list of "companies I'm interested in" is usually two different kinds of thing:

- an **employer** yields *roles*: track its board
- a **source** yields *companies*: a job board, recruiting agency, VC portfolio, or
  community

Scout originally treated everything as an employer, which is why an early
measurement of board-resolution rate came out at 19%: roughly 16 of 36 rows were
sources that no ATS could ever resolve. Worse, two of the apparent "successes" were
wrong in a way that corrupts analysis: a recruiting agency contributed 47 of its
*clients'* roles, and Greenhouse-the-vendor contributed its own 18.

So `type` gates everything. Only `employer` companies are resolved and tracked.
Everything else is recorded and visibly excluded, with the exclusion reported as a
count.

A blank `type` becomes `unknown`, never `employer`. That is on purpose: guessing
`employer` would put an untriaged row into the tracked set, where a failure to
resolve is indistinguishable from a genuine coverage gap. An *unrecognised* value
fails the sync loudly, naming the row; a typo must not silently become `unknown`
either.

### How boards are found and read

Scout needs a platform and a board token per employer, e.g. `greenhouse` + `wolt`. It
gets them by parsing the `board_url` in the company's file.

Finding that address is the company check's job: it looks on the company's home page,
then its careers pages, and as a last resort tries the company's name on Ashby,
Greenhouse and Lever, marking those guesses for you to confirm. An early measurement,
on the sheet's first 36 rows, resolved 7 automatically (19%), with a ceiling around
31%: 13 of 18 employers ran career pages with no ATS signature at all, and their board
tokens appeared neither in the page's HTML nor in their names. On today's list,
trying names did better (10 of 13 guesses were the right company), but a board root
pasted from a careers page is still the surest path.

Supported for fetching: **Greenhouse** (including boards hosted in the EU, which are
read through the main API), **Lever**, **Ashby**.

Recognised but not yet fetchable: Workable, SmartRecruiters, JazzHR, Rippling,
Workday, Teamtailor, Personio, Recruitee. Recognising more than Scout can read lets an
employer be reported `platform_unsupported` ("we know what they use, we can't read it
yet") rather than the useless `token_not_found`.

Every employer gets a `company_ats` row whether or not it resolved, with a reason:
`no_board_url`, `unrecognised_url`, `no_token_in_url`, `platform_unsupported`,
`board_unreachable`, `board_empty`. Nothing is silently absent.

Validation is **content-based, never status-code-based**: SmartRecruiters returns HTTP
200 with `totalFound: 0` for companies that do not exist, so a 200 alone proves
nothing.

### How diffing works

Roles are keyed on `(platform, token, external_id)`, the ATS's own id, **never the
title**. Real data forces this: wolt lists "Grocery Associate" 14 times under distinct
ids, "Sales Manager" 7 times; affirm lists "Analyst II, Full Stack (Revenue
Analytics)" twice. Title-keying would collapse them and churn every run. A rename is
recorded as `changed`, not as one role closing and another appearing.

Change detection compares normalised **content**, not timestamps. Only Greenhouse
reports `updated_at`; Lever and Ashby expose creation time only, so a timestamp-based
design would silently never detect changes on two of three platforms.

**A failed fetch closes nothing.** Roles are only closed for a company whose fetch
actually succeeded, so one network blip cannot mark an entire company's roles as
closed and report it to you as a hiring freeze. "Fetched, zero roles" and "fetch
failed" are kept strictly apart.

Evergreen postings ("Don't see the role you're looking for? Join our Talent
Community!") are real board entries that are not vacancies. Scout flags them by title
heuristic, excludes them from counts, **and reports how many it set aside**, since the
heuristic runs on free text. "Talent Acquisition Partner" and "Community Manager" are
real jobs and are not flagged.

### The 80,000 Hours feed

A second source, and a different shape. Where an ATS board must be *resolved* per
employer, this one arrives whole: every role on the board (981 open roles across 493
organisations at the last snapshot) from a single request against the board's public
Algolia index (search-only credentials, published in the board's own page source;
`robots.txt` is fully permissive). It needs no board resolution at all.

Three things are modelled on purpose:

- **Provenance is kept.** Feed roles are stored under `platform="80000hours"`, so they
  can never collide with a first-party ATS role and the report can attribute them. 80k
  *curates*: when first measured, 605 of 937 roles were tagged "AI safety & policy", so
  its distribution reflects its editorial focus as much as the market's. Pooling it
  with first-party data would hide that.
- **Tags are not departments.** 80k labels roles with `tags_skill` (Research, Software
  engineering, Information security, …), which covers every role and is cleaner than
  ATS departments. But about half of roles carry *more than one* tag, while a
  department partitions. They get their own `tags` column and their own report
  section, labelled as non-partitioning, rather than being coerced into `department`.
- **Its evergreen flag is authoritative.** 80k marks talent-pool postings itself.
  Where a source states it, Scout believes it and does not guess from the title.

Discovered organisations are written with `source = '80000hours'`, which keeps them
out of two things they do not belong in: the company list's sync, which deletes
companies absent from the list, and ATS resolution, since their roles already arrive
and an absent board URL is not a coverage gap for them. A company on both (Gensyn,
say) belongs to the list.

A failed feed request closes nothing, the same guardrail the ATS path uses. A
*successful* fetch that omits a role does close it, because the whole feed is fetched
at once and absence is then real information.

### Heading-checks

```bash
make compass AREA=security
```

Prints up to 8 roles, one per organisation, ranked by how much each actually
*states* about the area, with the requirements pulled from their job descriptions and
the URL to read further.

This exists to serve a habit, not to replace it: fetch 5 to 10 relevant job
descriptions so the question *"which of these stated needs does my current work
produce evidence for?"* can be asked against real text. Scout does not answer that
question. It does not score alignment, keep heading-check history, or suggest what to
work on next; that judgment needs to know the work being checked, which a corpus
cannot see.

Every run prints the corpus composition first, because absence is easy to misread.
With about 42% of open roles coming from a board curated for AI safety and policy
(run 10), a term returning nothing says something about the corpus, not about demand.

### What the report looks like

From an earlier run (run 4, September 2026, when the list still came from a Google
Sheet):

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

That last section is on purpose. Affirm is ~42% engineering across three engineering
orgs; wolt is operations-led with engineering barely present. Those are different
companies to approach differently, and you can only trust that comparison if you also
know how much of the list is missing.

### A Google Sheet instead of `companies/` (optional)

Without files in `companies/`, or with `SCOUT_COMPANIES=sheet`, Scout reads the list
from one Google Sheet instead, read-only. Follow
[`docs/google_auth_setup.md`](docs/google_auth_setup.md), then:

```bash
# place the downloaded service-account JSON here (git-ignored)
cp ~/Downloads/your-key.json secrets/gcp/gcloud_service_account.json

# create secrets/gcp/.env (git-ignored)
echo 'SHEET_URL=https://docs.google.com/spreadsheets/d/<your-id>/edit' > secrets/gcp/.env
```

Then **share the sheet with the service account's `client_email`** as Viewer. Missing
this step produces a `SpreadsheetNotFound` that reads like a bad URL. You must also
enable the **Google Sheets API** on the project. Scout does not use the Drive API, and
its OAuth scope is a single read-only Sheets scope: it can never modify your data.

The sheet is one worksheet (default `Sheet1`) with the same fields as a company file:

| Column | Required | Meaning |
| :-- | :-- | :-- |
| `Company Name` | yes | Primary key. Anything else is ignored if this is blank. |
| `Comments` | no | Free text, carried through untouched. |
| `Link` | no | Whatever link you had. Not used for resolution. |
| `Type` | no | `employer` · `board` · `agency` · `investor` · `community`. Blank ⇒ `unknown`. |
| `Board URL` | no | The employer's job-board **root**, e.g. `https://boards.greenhouse.io/wolt`. |

### Commands

| | |
| :-- | :-- |
| `make run` | the full pipeline: sync, resolve, snapshot, report |
| `make sync` | read `companies/` (or the sheet), resolve employer boards |
| `make snapshot` | fetch roles, record a snapshot, diff against the previous run |
| `make report` | print the report for the latest completed run |
| `make compass AREA=security` | print roles in an area with their stated requirements |

Each is also `python -m src.cli <command>`.

## Who funds what

Funders are listed in [`src/funding/funders.toml`](src/funding/funders.toml), each with
the way Scout reads it. `make funding` reads them all, and the daily run reads them
again once a week.

| Kind | Funders | What their list gives |
| :-- | :-- | :-- |
| Philanthropy | Survival and Flourishing Fund, Long-Term Future Fund | each grant: organisation, amount, round, purpose |
| Government | US National Science Foundation, US federal contracts and grants (USAspending) | each award found by a search on the topics: institution, amount, programme or agency, title |
| Venture capital | Juniper, Lionheart, a16z, Menlo, Lightspeed, Greylock, Accel, Index, General Catalyst, Founders Fund, Lux, Khosla, Kleiner Perkins, Spark | the companies on the firm's portfolio page; no amounts or dates |

Two funders are listed but cannot be read: Open Philanthropy's grants database refuses
automated requests, and Sequoia's portfolio page lists its companies only after scripts
run in a browser. The page names both, so the gap is visible.

**Only organisations are kept.** Grant lists that mix people and organisations name the
people; a grantee whose name does not read as an organisation's is dropped before
anything is stored, and the funder's line says how many were left out. The Survival and
Flourishing Fund lists a few people under "Organization"; a name with a person's shape
(two or three capitalised words, no word an organisation would use) that starts with a
common first name or ends in a word that is not English is left out. A few small
organisations with name-like names are left out with them. Award searches
read the institution, never the investigators.

**Award searches match loosely**, so a search for "trustworthy AI" also finds an AI
institute for crop science that mentions transparency once. An award is kept only when
it is about AI and a topic word from [`seeds.toml`](src/watch/seeds.toml) is in its
title, or three different ones are in its description.

**One organisation, many names.** Funders write "Goodfire", "Goodfire AI" or link
goodfire.ai, and the organisation's site is goodfire.com. Scout joins mentions by the
organisation's own site when it knows it, and otherwise by a distinctive name when
exactly one organisation with a known site has it. Plain names collide ("Arch",
"Kairos"), so they are not joined on name alone. `make funding-describe` reads each
portfolio company's site, or the firm's page about it, which gives the site and a line
about what the company does; the daily run reads 150 more each day.

**Topics.** An organisation's topics come from the same topic words as the research
watch, matched against what it does and what its grants are for. An organisation on
[AISafety.com's field map](https://www.aisafety.com/map) counts as AI safety (and as
AI ethics and governance when the map files it under governance or advocacy).

A company known only from portfolio pages is matched against its own site: the line it
gives about itself and the opening of its page. It needs a specific topic word, such as
"interpretability" or "red teaming", and a second word beside it. Words that say little
in a sales pitch ("accountability", "transparency", "governance", "guardrails", "frontier
AI") are listed as weak in `funders.toml` and never decide a topic alone, so a finance
tool that promises accountability and transparency stays off your topics. A funder
marked with a `focus`, such as Juniper and Lionheart for AI safety, puts every company
it funds under that topic when the company's site is about AI; Lionheart's meditation
app is not. The page shows the words that matched, or the funder that decided it.

**Hiring.** An organisation the hiring watch follows, by site or by name, shows its
open roles, and one click opens them on the Hiring tab.

**From funding to the watches.** `python -m src.cli funding companies` lists the
organisations on your topics that the hiring watch does not follow yet, universities
aside: those with two or more funders (NSF and the federal awards database hold the same
grants, so they count once), an AI safety fund behind them, or a place on the field
map. `--write` adds each to `companies/` with `origin: "funding"` and a "Found through
funding" section (funders, rounds and amounts; grant descriptions are left out, since
some name the people paid). `python scripts/check_companies.py --origin funding` then
finds each one's site and job board, and `make sync` and `make snapshot` start following
the boards. Universities hire elsewhere, so their funded work is followed in the
research watch instead: one OpenAlex source per funder lists new papers that acknowledge
it and match the `[funded_work]` search in `seeds.toml`. That is also how Scout follows
what Open Philanthropy funds, since its grants database cannot be read.

On the watch page, the Funding tab lists the organisations (filter by topic, kind of
funder, funder, kind of organisation, or hiring now; sort by number of funders, money
or recency) and the funders, with when each was last read. The public copy has it too,
worked out by `make backup` from the full local database and saved next to the
snapshot as `funding.json`: there, a description is only an organisation's own words
from its site (none that names a founder), a grant's purpose shows only for government
awards, and an entry whose site is a person's page is left out.

The Map tab draws funders, hiring companies and topics as one graph. It starts with the
companies that share funders; click a funder or topic to show the rest of its companies, or
choose any two nodes to see how they connect. A company with no funder Scout knows of is not
on it, and the page says how many there are.

```bash
make funding                         # read every funder, then up to 150 company sites
make funding-describe N=500          # read more company sites
make funding-orgs TOPIC=interpretability
.venv/bin/python -m src.cli funding funders   # each funder and its last read
```

---

## Data and backups

Everything lands in `~/.scout/scout.db` (DuckDB), outside the repository. Override
with `SCOUT_DB_PATH`.

| Table | |
| :-- | :-- |
| `watch_sources` | the sources the research watch follows, how each is fetched, and whether it is still followed |
| `watch_items` | every item collected: link, title, summary, authors, dates, and whether it made a note |
| `watch_picks` | your picks, with your reason, their status and writeup folder |
| `companies` | name, comments, link, `entity_type`, `board_url`, `source` (the company list or a feed) |
| `company_ats` | resolved platform/token per employer, with status and reason |
| `roles` | one row per role, with `first_seen` / `last_seen` / `closed_at`, `tags`, and the job ad as published |
| `role_changes` | append-only audit trail: appeared / changed / closed / reopened |
| `runs` | one row per hiring snapshot, including how many boards failed |
| `funders` | the funders in `funders.toml`, how each is read, and its last read |
| `fundings` | each grant, award or portfolio listing: organisation, its site when known, amount, round, year, purpose |
| `funding_sites` | what a funded company's site, or a funder's page about it, says: name, site, a line about it, and the opening of the page (read for topic words, not shown) |
| `funding_map` | AISafety.com's field map: organisation, site, a line about it, categories |
| `schema_version` | applied migrations |

Schema changes go through ordered, transactional migrations in
`src/db/migrations.py`. Append a `Migration`; never edit one that has shipped. The
five outreach-era tables (`email_drafts`, `company_contacts`, …) remain from the
original design; nothing reads or writes them, and they are empty.

`make backup` keeps a copy in the repository, at [`data/snapshot/`](data/snapshot/):
every table as Parquet with zstd compression (under a megabyte, where the database
file is hundreds), plus DuckDB's `schema.sql` and `load.sql`. Because the repository
is public, the copy leaves out the reason you gave for saving or picking an item,
where you found a link, the full path of a writeup folder (only its name is kept), and
the full text of job ads (`roles.raw`, which names recruiters and staff, with their
emails and profiles), the Long-Term Future Fund's grant descriptions and bracketed words in its grantee names, which often
name the people paid, and text copied from other sites that is read only for topic words (award descriptions, the
opening of each company's page, the field map's line about each organisation); `make funding` fetches it again. Run it when you want a new copy and commit the result.
`make restore TO=~/.scout/scout.db` rebuilds a database from it, into a file that does
not exist yet; the next `make snapshot` fetches the ad text again for roles still open.

What a backup cannot bring back is what only your machine has: the private fields
above, and the ad text of roles that have closed since.

**The public page.** `make page` builds a read-only copy of the watch page from
`data/snapshot/` into `_site/`: the same five lists and map, with your picks shown without
your reasons and nothing to click that writes. It reads JSON files where the watch page
asks its server, and the build stops if a private field or a local path is in them. Roles on a board Scout has stopped following are left
out, since nothing closes them. The `pages` workflow builds it the same way and
publishes it with GitHub Pages whenever a new snapshot or a change to the page reaches `main`, so
`make backup`, a commit and a merge update the page. The Hiring tab is on the local
watch page too.

---

## What Scout does not do

- **No trend claims.** With little history, "they're investing in X" fails against the
  null hypothesis that a big company simply posts a lot of everything. The report
  states shares and deltas; it does not editorialise. A test asserts the output
  contains no trend language.
- **No alignment scoring.** Ranking roles against your profile needs the role corpus
  to exist first. Tracked as thread `T-004`.
- **No LLM enrichment.** The original design asked GPT-4o "any recent news about
  {company}?" with no web access, intending to "simulate web-like search." A model
  answering from training data cannot be the freshness mechanism for a system whose
  purpose is staying current. See decision `O-001`.
- **No writing in your voice.** The research watch collects, ranks and lays out; the
  note and the writeup card leave the words to you.
- **No reading of LinkedIn, X or Google Scholar.** They don't allow automated
  reading.
- **No writes to your sheet.** The sheet is input; everything derived lives in DuckDB.
  That keeps the data flow one-directional and the credential harmless.
- **No outreach.** No contact discovery, no email drafting, no sending. The original
  design for all of it is archived at
  [`docs/outreach-design-archive.md`](docs/outreach-design-archive.md), kept as a
  record, not a roadmap.

---

## Repo conventions

| | |
| :-- | :-- |
| `plan.md` | objective, phase, ticket ledger, design re-passes |
| `threads.md` | open research questions (`T-` ids), tree-structured |
| `CHANGELOG.md` | one line per closed ticket |
| `agents/shared/findings.md` | measurements, with confidence levels |
| `agents/shared/decisions.md` | engineering decisions, with what would make us revisit |
| `agents/*/tickets.md` | tickets by role: `O-` orchestrator, `R-` researcher, `E-` engineer, `D-` documentor |

Findings and decisions are append-only. If you want to know *why* something is shaped
the way it is, those two files are the answer, including the cases where a
measurement falsified the design and it had to change.

`make tests` runs the test suite with coverage; `make lock` re-resolves
`requirements.in` and re-pins `requirements.txt`.

---

## Status

As of 26 December 2026.

**The research watch** follows its 30 default sources, plus the items you save by
hand. Its page holds 1,193 items: 129 new and 1,064 in the archive.

**The hiring watch** has 100 companies in `companies/`: 64 researched by hand and
checked against their own websites, and 36 from the old sheet. It reads job boards
for 38 of 77 employers. The last snapshot (run 10) saw 1,359 open roles on 40 company
boards and 981 on the 80,000 Hours board; the review that followed dropped three
boards that belonged to other companies and added one.

**Who funds what** (27 December 2026) reads 18 of 20 funders and finds about 3,350
organisations they fund, about 360 of them on the research watch's topics. 57 of those,
which the hiring watch did not follow, were added to `companies/` (`origin: "funding"`);
the check found job boards for 11, 7 readable, and the hiring watch now reads 45 boards
(run 11 saw 2,439 roles). The research watch follows papers funded by seven funders.

Deferred and tracked: automatic token resolution as an assist (`E-004`), refresh
cadence versus diff noise (`T-002`), competitor/peer set definition (`T-003`),
alignment mechanics (`T-004`), harvesting sources to discover companies (`T-006`).
