# Resort day-pass SEO previews (local only, not for push)

Preview pages for the Resort for a Day SEO rollout: one canonical page per resort property
(allocation matrix, Option 1) plus the port's `/resort-day-passes/` collection page.

This folder is **not** part of the tour site build or deploy:

- it sits under `workers/`, which `.assetsignore` excludes from the Worker asset upload;
- the Tailwind content globs (`./*.html`, `./*/index.html`, `./js/**/*.js`, `./scripts/**/*.py`) do not scan it;
- the site build scripts never import it;
- generated HTML is written **outside** the repository (`~/Desktop/resort-for-a-day-data/previews/<site>/`).

Product copy is not stored here. It comes from one central file per product group in
`~/Desktop/resort-for-a-day-data/content/resort-seo/` (`products/`, `sites/`, `hub/`). Facts come from
catalogue v3 (`master-catalogue.csv`, `booking-records.json`); prices come from the resort Worker's
pinned snapshot when the site has one (pin re-verified on every run), otherwise from catalogue v3
booking records, which is flagged on the page's reviewer panel.

| File | Purpose |
|---|---|
| `site.json` | site key, shell/config modules, price source, links, output folder, preview port, build-check bases |
| `generate_seo_pages.py` | writes the preview pages + `manifest.json` (refuses to write inside the repo) |
| `qa_seo_pages.py` | per-site and cross-site QA (exit 1 on failure) |
| `preview_server.py` | loopback-only server; `X-Robots-Tag: noindex, nofollow` on every response |
| `check_build_unchanged.sh` | proves only this folder changed and the tour build / deploy asset set is byte-identical |
| `assets/seo.css` | self-contained styles for the preview pages |

```bash
python3 <this folder>/generate_seo_pages.py
python3 <this folder>/qa_seo_pages.py
python3 <this folder>/preview_server.py      # Ctrl-C to stop
bash    <this folder>/check_build_unchanged.sh
```

Every page: `noindex, nofollow`, TEST PREVIEW banner, self-canonical to the future URL on the owning
site, JSON-LD limited to WebPage + BreadcrumbList (+ FAQPage for factual answers only), no images,
no third-party requests, visible reviewer panel. Nothing is in any sitemap or linked from live pages.
