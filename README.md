# TraceWorks Desktop

Scout is the floating Windows research assistant for this edition of TraceWorks. It searches selected public indexes, ranks source snippets locally and builds a review brief from selected leads.

This is a separate desktop distribution branch. It replaces the hosted storefront, order intake, billing, delivery queue, admin endpoints and Wix bundle. **Do not merge this branch into a branch serving the previous website unless retiring that entire product.** There are no public query endpoints. The static page only explains where to launch the app.

## Quick start

With a packaged Windows x64 release, extract the whole ZIP and run **TraceWorks.exe**. Keep the runtime and app folders beside it. See [the user guide](desktop/START%20HERE.txt) for examples, search limits and data flow.

The GitHub source tree intentionally excludes the compiled launcher, Windows runtime and model files. From the root of a fresh source checkout, use a trusted Python 3.12+ environment on Windows x64 or Linux to build the portable app.

```sh
python desktop/source/build.py
```

The builder checks pinned hashes, stages the Windows CPython distribution and Minish Lab potion-base-8M weights, then compiles a small GUI launcher with Zig 0.14.1. No installer or persistent service runs. The generated directory is portable. Icon sources are included, and regenerating icons is optional and requires Pillow. Preserve the notices in desktop/THIRD-PARTY.txt and the runtime and model directories.

## Research workflow

- The desktop Python client uses fixed HTTPS search endpoints and no browser cookies. It never automatically visits returned pages. The operator selects providers and starts each request.
- Nine public adapters cover GitHub, Bluesky, Mastodon, Stack Overflow, Wikipedia, Texas active franchise taxpayers, GLEIF, DOJ press releases and the Federal Register. Brave Search and CourtListener are optional and use provider keys entered for the session.
- A public handle search is a query to four public profile indexes. Exact labels can belong to different people. Email-shaped terms only use web searches. There are no login attempts, registration tests or account recovery requests.
- The two local text fields guide source selection and reranking. The CPU model uses a compact WordPiece implementation and normalized static embeddings. It retrieves passages from returned titles and excerpts, without generating a narrative or inferring identity. A source checkout with no model runs in keyword mode.
- HTML and JSON exports include only selected leads, notes and search coverage. They are plaintext. Availability, timeouts and empty responses remain distinct. A response digest is not a copy of a web page.

## Shared TraceWorks logic

The JavaScript research modules in netlify/functions/_lib remain available for offline development. They are not deployed as functions and the desktop does not execute the legacy network adapters. The desktop build imports the original research plans, checklist sections, public record families, Texas portal catalog and result vocabulary through scripts/desktop-catalog.mjs. This keeps automated HTTPS requests separate from manual county lookups. The JSON export has a sources array compatible with makeSourceResult. It uses not_verified for every selected item.

After editing shared plans or source configuration, regenerate the checked-in portable catalog with `npm run catalog`. Node 22+ and Python 3.12+ are used for verification. The tests run offline with synthetic data.

```sh
npm ci
npm run ci
python desktop/tests/gui_smoke.py
```

The last check needs a graphical session and Tk. On Windows, if the Python executable is named python instead of python3, run `npm run lint:js`, `node scripts/desktop-catalog.mjs --check`, `npm test` and `python -B -m unittest discover -s desktop/tests` separately.

## Deployment boundary

There is no auto-updater or code signing in this build. Verify and approve the executable on a Windows test machine before using client information. Managed-device controls may prevent unsigned programs from running. Browser activity and provider logs are outside Scout's control. Choose approved destinations for reports and keep confidential information out of public queries.
