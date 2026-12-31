# The watch page

All five tabs, built with [shadcn/ui](https://ui.shadcn.com), React and Vite. `src/watch/ui.py`
serves the build at http://127.0.0.1:8765/ with its data. The public copy on GitHub Pages is
still made from `src/watch/static/index.html`.

```bash
make web        # from the repo root: test, then build into web/dist
make web-dev    # reload while editing; the watch page must be running for its data
```

Add a component with `npx shadcn@latest add <name>`, run in this folder. It is copied into
`src/components/ui/`, where it can be edited. Colours and fonts are variables in `src/index.css`.

Each tab is a file in `src/tabs/`. It gives `filter-bar.tsx`, `sort-table.tsx` and `lib/search.ts`
its rows, its filters and the fields to search, from `lib/research.ts`, `lib/hiring.ts` or
`lib/funding.ts`. Filters, search, order and tab live in the address bar (`lib/url-state.ts`).
