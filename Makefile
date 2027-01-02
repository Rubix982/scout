VENV := .venv
PY   := $(VENV)/bin/python
PIP  := $(VENV)/bin/pip

.PHONY: venv
venv:
	python3 -m venv $(VENV)
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt

# Re-resolve direct deps from requirements.in and re-pin the locked set.
# See agents/shared/decisions.md -> "[E-007] Two-file dependency management".
.PHONY: lock
lock:
	$(PIP) install -r requirements.in
	$(PIP) freeze > requirements.txt

.PHONY: tests
tests:
	$(VENV)/bin/pytest -v -s --cov=src --cov-report=term-missing

.PHONY: run
run:
	$(PY) -m src.cli run

.PHONY: sync
sync:
	$(PY) -m src.cli sync

.PHONY: snapshot
snapshot:
	$(PY) -m src.cli snapshot

.PHONY: page
# The public page: the watch page, read-only, built from data/snapshot/ into _site/.
page: web
	$(PY) -m src.public_page _site

.PHONY: video
# The video about Scout (docs/video/out/video.mp4), from the public page's data. WHAT=check or WHAT=storyboard is quicker.
PATTERNBOOK ?= ../style
WHAT ?= film
video: page
	docs/video/make.sh $(PATTERNBOOK) $(WHAT)

.PHONY: backup
# A compressed copy of the database, without private fields, in data/snapshot/.
backup:
	$(PY) -m src.cli backup

.PHONY: restore
# Load data/snapshot/ into a new database file: make restore TO=~/.scout/restored.db
restore:
	$(PY) -m src.cli restore $(TO)

.PHONY: report
report:
	$(PY) -m src.cli report

# Reading material for the Compass heading-check, e.g.
#   make compass AREA=security
.PHONY: compass
compass:
	$(PY) -m src.cli compass --area $(AREA)

# --- the watch: what researchers and labs publish -------------------------------
# Everything personal (inbox, notes, the database) lives in ~/.scout.

.PHONY: watch
watch:          # seed, inbox, fetch, then draft today's note
	$(PY) -m src.cli watch daily

.PHONY: watch-add
watch-add:      # make watch-add URL=https://... [WHY="..."]
	$(PY) -m src.cli watch add "$(URL)" $(if $(WHY),--why "$(WHY)")

.PHONY: watch-note
watch-note:     # draft today's note again from what has come in
	$(PY) -m src.cli watch note --force

.PHONY: watch-sources
watch-sources:
	$(PY) -m src.cli watch sources

# --- who funds what: grants and portfolios, narrowed to the watch's topics ------
# Funders are listed in src/funding/funders.toml. The daily run reads them again
# once a week; these run it now.

.PHONY: funding
funding:        # read every funder, then up to 150 company sites
	$(PY) -m src.cli funding fetch

.PHONY: funding-describe
funding-describe:  # read more company sites: make funding-describe N=500
	$(PY) -m src.cli funding describe --limit $(or $(N),150)

.PHONY: funding-orgs
funding-orgs:   # funded organisations on the watch's topics: make funding-orgs [TOPIC=interpretability]
	$(PY) -m src.cli funding orgs $(if $(TOPIC),--topic $(TOPIC))

.PHONY: ui
# The watch page: everything collected, and the items picked for a writeup.
ui: web
	$(PY) -m src.cli watch ui

# Run `scout watch daily` once a day with launchd, the first time after WATCH_HOUR
# (default 7) that you are logged in, unlocked and online; it checks every 15 minutes.
# `make unschedule` unloads the job; the plist file it leaves in
# ~/Library/LaunchAgents is inert once unloaded and can be deleted by hand.
WATCH_HOUR ?= 7
PLIST := $(HOME)/Library/LaunchAgents/local.scout.watch.plist

.PHONY: schedule
schedule:
	mkdir -p $(HOME)/.scout/logs $(HOME)/Library/LaunchAgents
	sed -e "s|@REPO@|$(CURDIR)|g" -e "s|@DATA@|$(HOME)/.scout|g" -e "s|@HOUR@|$(WATCH_HOUR)|g" \
	  ops/scout-watch.plist.in > $(PLIST)
	launchctl bootout gui/$$(id -u) $(PLIST) 2>/dev/null || true
	launchctl bootstrap gui/$$(id -u) $(PLIST)
	@echo "scheduled: scout watch daily, once a day after $(WATCH_HOUR):00 when you are logged in and online; log in ~/.scout/logs/watch.log"

.PHONY: unschedule
unschedule:
	launchctl bootout gui/$$(id -u) $(PLIST) 2>/dev/null || true
	@echo "unscheduled"

# Keep the watch page running with launchd: it starts at login and again if it stops,
# so there is no `make ui` to remember. Run it again after a pull or a change of branch
# to restart the page on the new code. `make ui-unservice` stops it.
UI_PORT ?= 8765
UI_PLIST := $(HOME)/Library/LaunchAgents/local.scout.ui.plist

.PHONY: web
# The page (shadcn/ui), tested and built into web/dist, where the server finds it. Needs Node 22.
web: web/node_modules
	cd web && npm test && npm run build

.PHONY: web-dev
# The page, reloading as you edit it; reads its data from the running watch page.
web-dev: web/node_modules
	cd web && npm run dev

web/node_modules: web/package-lock.json
	cd web && npm ci
	touch web/node_modules

.PHONY: ui-service
ui-service: web
	mkdir -p $(HOME)/.scout/logs $(HOME)/Library/LaunchAgents
	sed -e "s|@REPO@|$(CURDIR)|g" -e "s|@DATA@|$(HOME)/.scout|g" -e "s|@PORT@|$(UI_PORT)|g" \
	  ops/scout-ui.plist.in > $(UI_PLIST)
	launchctl bootout gui/$$(id -u) $(UI_PLIST) 2>/dev/null || true
	launchctl bootstrap gui/$$(id -u) $(UI_PLIST)
	@echo "the watch page runs on its own at http://127.0.0.1:$(UI_PORT)/ (starts at login); log in ~/.scout/logs/ui.log"

.PHONY: ui-unservice
ui-unservice:
	launchctl bootout gui/$$(id -u) $(UI_PLIST) 2>/dev/null || true
	@echo "the watch page is no longer kept running"

# Note: there is deliberately no `activate` target. Each recipe line runs in its
# own subshell, so `source .venv/bin/activate` in a Makefile cannot affect the
# caller's shell -- the old target silently did nothing. Use `make venv` to build
# the environment, and the $(PY)/$(PIP) variables to run inside it.
