# Rook · TraceWorks

Rook is a portable Windows x64 research assistant. One floating raven opens a question box. Ask about a name, handle, email, phone number, company or property and get a short answer with source links. There is no payment integration, hosted search endpoint, browser extension or background monitoring service.

This is a separate desktop distribution branch. Replacing the hosted product with this branch would also remove its storefront and server functions. The static site here is a launch note only.

## Quick start

Extract the **entire** Windows release ZIP and open **Rook.exe** from the extracted Rook folder. Keep the bundled app and runtime folders beside it. Read [START HERE.txt](desktop/START%20HERE.txt) for use, troubleshooting and limits. No Python installation or API key is needed for that package. The source checkout alone does not contain the runtime, launcher binary or model.

| Try asking | What happens |
| --- | --- |
| Who was Ada Lovelace? | Looks for English Wikipedia and Wikidata entries and cites the source of the excerpt. |
| Find public profiles for @NASA | Checks selected public profile indexes. Label matches are leads. |
| Which of those mention Canada? | Checks the last name or company results locally. |
| Find companies called Siemens in Germany | Looks for legal names in GLEIF and checks the jurisdiction in the results. |
| Who owns 1 Centre Street, New York, NY 10007? | Checks the reported primary address in NYC PLUTO and links the lot record. |
| Property ID 194308 in Travis County, TX | Queries the county parcel service. Williamson County, Texas also accepts IDs. |
| Recent sale prices in EC1V 3AP | Displays up to three dated Price Paid transactions for an England or Wales postcode. |
| Map “Eiffel Tower, Paris, France” | Checks the location via Photon with OpenStreetMap attribution. |
| Where do I find a deed in Ontario, Canada? | Selects the regional land title service from local metadata. |
| Where are parcel records for Cook County, Illinois? | Shows a state resource and a county parcel catalog link when available. |

## Find a public contact mention

Enter a single email address or phone number, or ask “Find public mentions of info@example.org.” Both examples here use reserved test contacts. Entering a 10-digit North American number such as 202-555-0146 searches for common formatting variants. Use the international prefix for other countries.

Typing stays local. Pressing Enter sends the full contact to the services listed under the box. The no-key providers are the US Federal Register and Internet Archive item descriptions. For an email, Rook also checks GitHub’s public email index and requires the complete email field on the public profile to match. Rook never queries a signup, password recovery or private account endpoint.

Rook checks excerpts and metadata for complete, literal matches. A document may refer to an old, reassigned or shared number. These indexes have limited coverage. Each checks up to eight records, or two GitHub candidates, per request. The reply distinguishes partial, unavailable and completed searches. A browser link opens a broader quoted Google search only when clicked. A firm can optionally configure ROOK_BRAVE_API_KEY in the app environment to add Brave Search results in the chat. Provider costs and quotas may apply. The release contains no key.

Answers mask the submitted contact in the question header. Copy and Save omit the contact search link. Public citations, page titles, provider logs and browser history can still contain identifying information. Use only details authorized for public searching.

## What is included

- A Python question planner with a local CPU embedding model for ranking and excerpt retrieval. The answer builder uses the returned text and structured fields. It does not require a generative AI account. An unbuilt source checkout falls back to keyword ranking.
- Eleven public search adapters cover Wikipedia, Wikidata, Open Library authors, GitHub, Bluesky, Mastodon, Stack Overflow, GLEIF, Texas franchise taxpayers, US Department of Justice releases and Federal Register documents. Rook selects a subset for each question. A manual search link is a separate action.
- Property routing includes all 50 US states and DC, a US fallback and 52 international guides. Some links are office directories, paid document portals or instructions. The country table has 252 entries and includes territories. Recognition of a place does not imply ownership records are available.
- A local catalog adds 410 area-to-website mappings, including 384 US county-level entries. These are third-party references, not 410 independent live APIs. Some links are shared or historical. The buyer, owner, recorded deed and current market value cannot be inferred from coordinates, labels or sale-price samples.
- Exact property lookups cover primary NYC tax-lot addresses and two Texas county layers by address or parcel ID. Include the borough and NY or the county and TX. The US Census Geocoder estimates US locations and counties. Photon handles other map requests. The England and Wales price query uses a single full qualifying postcode.
- Recorded title, court documents, restricted registries and identity checks require independent review. A missing or unavailable index leaves the issue open. The app cannot guarantee complete jurisdiction or social-network coverage.

## Reuse and provenance

| Repository | How Rook uses it |
| --- | --- |
| [OpenAddresses](https://github.com/openaddresses/openaddresses/tree/f7a4bd7188d4a78e698a99fd75b64d9ed94f5a4c/sources) | The CC0 source metadata supplies the local parcel website index. Underlying datasets retain their own terms. |
| [Google Open Location Code](https://github.com/google/open-location-code/tree/448c1cb287d259c30c453474383a31467b632ac6/python) | The original Apache-2.0 Python module encodes and decodes full Plus Codes offline. |
| [Annexare Countries](https://github.com/annexare/Countries/tree/f7857a825bb08e45604e3761e506cc8c0a93f4d2) | Original MIT country and native-name data for geography recognition. |
| [Photon](https://github.com/komoot/photon) | A public geocoding service is queried on demand. Its server and database are not distributed here. |
| [Open Library](https://github.com/internetarchive/openlibrary) | Author directory API only. |
| [Model2Vec](https://github.com/MinishLab/model2vec) | The portable release includes Minish Lab potion-base-8M weights and a local standard-library inference implementation. |

See [notices](desktop/THIRD-PARTY.txt) and the individual licenses in desktop/app/vendor. To regenerate the parcel metadata, download the [pinned source archive](https://codeload.github.com/openaddresses/openaddresses/tar.gz/f7a4bd7188d4a78e698a99fd75b64d9ed94f5a4c) and run `python desktop/source/catalog.py path/to/archive.tar.gz`. The tool checks the archive digest.

## Build and verify

Use Python 3.12 or later on Windows x64 or Linux. The builder verifies pinned runtime, model, compiler and icon hashes before producing the portable desktop folder. It invokes Zig 0.14.1 to compile the launcher. Node 22 or later is needed only for the shared TraceWorks checks.

```sh
python desktop/source/build.py
npm ci
npm run ci
python desktop/tests/gui_smoke.py
```

The GUI test needs Tk and a graphical session. If Windows lacks a python3 alias, run `npm run lint:js`, `node scripts/desktop-catalog.mjs --check`, `npm test` and `python -B -m unittest discover -s desktop/tests` instead of the combined CI command. The shared JavaScript plans remain in netlify/functions/_lib for offline development. Run `npm run catalog` after changing them. The desktop app reads the generated catalog and never runs the legacy JS adapters.

## Data flow

Typing previews the intended public term locally. Submitting a live question sends that term to the listed public services. Do not submit privileged facts or private identifiers. No cookies, arbitrary web crawling, automated sign-ins or account recovery. Provider availability, throttling and logging are outside Rook’s control. The app retains the latest reply and related results in memory. Clipboard, plaintext exports and browser history may persist. It has no firm-system integration. Review the unsigned executable on a Windows test system before operational use.
