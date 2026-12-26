# Companies

One file per company Scout tracks: the fields `scout sync` reads (name, type,
link, board_url, comments) between `---` lines, then what is known about it.

Files researched by hand in 2025 (`origin: "company-research"`) have up to three
parts:

- **Reviewed**, dated, in some files: decisions taken by hand after a check, each
  with its reason. Four kinds of line are acted on: `Website` (this site is the
  company), `Not this company`, `Job board` (this board is theirs) and
  `Not its job board`. The check follows them on every run and never rewrites
  this section. To settle a question the check raised, add the line here.
- **Checked**, dated: copied from the company's own pages by
  `scripts/check_companies.py`, each line naming the page it came from. The
  website and whether it loads, one line in the company's own words, and its job
  board with the number of open roles. A board marked "found by trying the
  company's name" is a guess to confirm. "Also at this name" means another site
  could be this company; check which.
- **Notes from 2025**: the original research, kept as it was and not checked.
  Some of it is out of date or wrong; where it disagrees with the checked part,
  the checked part is the one to trust.

Files from the old Google Sheet (`origin: "sheet"`) hold the sheet's columns.

Company-level information only: no people's names or personal contact details.
