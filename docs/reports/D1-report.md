# D1 — the document design engine, sheet mode

Prompt: `docs/prompts/39-filmbill-D1-document-design-engine.md` (numbered 39
like L1b's file; the prompt was written before L1b took that number). Built
2026-11-28/29.

## Summary

FilmBill now has one design system for paper: themes (colours, fonts, seven
text styles), sheet layouts made of blocks on a page, and one renderer whose
HTML is both the on-screen preview and the PDF. Settings → Branding → Design
has a Themes tab and a Sheet layouts editor with drag and drop, a keyboard
path for every move, containers three levels deep, four width units and a
live server preview with a PDF button. Rules are the engine's: the editor
asks it before applying a move and shows its sentence when it refuses.

## How this was built

Parts 1 and 2 were first built by an earlier session on top of L1 and never
merged (branch `Claude_MS/filmbill-document-design-engine-32eda4`, commits
`e600899`, `27f8fc1`). They were brought onto current `main` here, read hunk
by hunk (rule 17d), re-tested, and adjusted: migration **0035 → 0036**
(L1b took 0035), SCOPE references **D155–D162 → D162–D169** (L1b took
D155–D161), generated types and the OpenAPI snapshot regenerated. Parts 3
and 4 were written in this session. The eleven Part 1–2 mutations were run
again here, because the earlier session's FAIL lines were not available.

| Commit | Part |
|---|---|
| `beebdd6` | the prompt and its INDEX line |
| `8c50275` | Part 1 — the pure renderer, sanitiser, bundled fonts, Gotenberg flags |
| `06e706e` | Part 2 — themes, layouts, images, preview and PDF preview (migration 0036) |
| `b68191f` | Part 3 — the Design screens |
| `782cfce` | Part 4 — SCOPE D162–D171 |
| closing | INDEX notes, this report, CI floors |

## Step 0

1. **State.** `main` at `de0e77a` (L1b close), clean. CI run `46158429687`
   green on all five jobs. Baselines (L1b report): API 3658 passed / 30
   skipped, `-m realdb` 2116, web 1051 tests in 87 files. Floors 3549 and
   2053.
2. **PDF service.** `services/pdf_service.py`, one call site before D1:
   `GET /health/pdf` (`routers/health.py`). D1 adds `services/document_pdf.py`
   (the preview PDF). Per-side margins, a header page and a footer page are
   optional keyword arguments; the health check is unchanged. Gotenberg
   **8.21.1** in the dev, prod and server-test compose files; before D1 the
   flags were `--chromium-disable-javascript=false --api-timeout=60s`.
   **Flags restricting Chromium's URLs** (from `gotenberg --help` of the
   pinned image, run here): `--chromium-allow-list` and
   `--chromium-deny-list` (regular expressions; the deny default is
   `^file:(?!//\/tmp/).*`), plus `--chromium-disable-javascript`,
   `--api-disable-download-from`, `--webhook-disable`.
   **Reachability (measured here on the dev network, which has the same shape
   as the server's compose network):** the Gotenberg container reaches the
   API (HTTP 200), Redis and PostgreSQL (TCP open), the host on its LAN
   address (`192.168.11.178`, HTTP 200) and the internet (HTTP 200). **The
   flags do not change that** — they stop Chromium from loading, not the
   container from connecting. See "Findings".
3. **Branding.** `site_settings` is an installation singleton (org name,
   dark/light/login logos, favicon, theme colours) edited by the superadmin
   at `/settings/branding`. Per company there is `companies.logo_s3_key`.
   Images live in S3 and are read server-side through `services/s3_service`
   (devices' cover pictures use the same helper); browsers get them through
   the token-scoped object proxy (`routers/files.proxy_url_for`). The header
   block's "Company logo" is the company's logo, else the installation's
   light logo.
4. **Fonts.** DM Sans is self-hosted for the web app with `next/font/local`
   (`36d552b`) from `apps/web/fonts/dm-sans/` with its `OFL.txt`; no other
   font was in the repository.
5. **Editor libraries.** No rich-text editor, no drag-and-drop library, no
   `react-grid-layout`. D1 adds **no npm package** (native HTML5 drag and
   drop, `contentEditable` with a client allow-list). Python adds `nh3`
   (the sanitiser) and `pypdf` (reading PDFs back in tests);
   `test_declared_dependencies.py` requires every imported package to be in
   `requirements.txt`, and both are.
6. **Roles.** owner, admin, accountant, producer, staff, tax advisor.
   `design.view` = owner, admin, accountant, producer, staff (all but the tax
   advisor); `design.edit` = owner, admin, producer. Settings navigation:
   Design sits in the Branding group; it was an installation-admin
   placeholder and is now gated on `design.view`.

## What was built

- **Engine** (`billing/documents/`, pure, import-boundary tested):
  `render(layout, theme, data, assets, fonts) -> str`; rows of blocks;
  widths `cols`/`mm`/`percent`/`fill`; rule R1, applied inside flow
  containers; flow and free containers, at most three levels; pagination
  CSS; theme tokens and named styles; four colour overrides; titles
  automatic/manual; the `nh3` allow-list; a block registry with `header`,
  `free_text`, `contacts_table`, `container`.
- **Storage and API** (migration **0036**): `document_themes`,
  `document_layouts`, `document_assets`; themes and layouts CRUD with
  duplicate, archive, restore; images upload/list/remove; `POST
  /documents/layouts/check`; `POST /documents/preview`; `POST
  /documents/preview/pdf`; `GET /documents/catalog`.
- **Screens**: Settings → Branding → Design, Themes and Sheet layouts (see
  the Part 3 commit message for the full list).
- **Audit actions**: `design_theme.created|updated|archived|restored`,
  `design_layout.created|updated|archived|restored`,
  `design_asset.uploaded|removed`.

## Verification

### Run and observed

**Test counts** — environment: the `filmbill-api` image built from this
worktree, `CI=1`, the dev stack's PostgreSQL 15 and Redis 7, a real
Gotenberg 8.21.1 started with the compose flags; each run on a `git archive`
export of the commit.

| Suite | D1 (`b68191f`) | before (L1b) |
|---|---|---|
| API, all | **3830 passed, 31 skipped, 0 failed** | 3658 / 30 |
| API, `-m realdb` | **2211 passed, 0 skipped** | 2116 |
| Web (`pnpm ci:web`: Linux, node 20, clean export; lint, typecheck, test, build) | **1091 tests in 91 files, green** | 1051 / 87 |

The one new skip is `test_server_test_compose.py`'s Gotenberg-flags check
through the real compose loader, which needs the docker CLI inside the test
container; CI has it. **Real-DB in CI**: `test_documents_api.py` (themes,
layouts, images, preview, isolation, permissions) and
`test_design_web_fixtures.py` (the web tests' fixtures are the API's real
answers). **Real Gotenberg in CI**: `test_documents_gotenberg.py` — CI starts
Gotenberg 8.21.1 with exactly the compose flags, and these tests fail rather
than skip there if it is missing: 40 sample people run onto page 2 with the
contacts table's header text on page 2, and a free container's text is on
one page only. Isolation rows for themes, layouts and images are in
`test_company_isolation.py`.

CI floors: **3549 → 3715** and **2053 → 2144** (3.0 % under the local
counts).

**Hostile inputs (server sanitiser, `test_documents_engine.py`; client
copy, `rich-text.test.ts`)** — each removed, none reaches the HTML:
`<img src="http://169.254.169.254/">`, `<img src="http://filmbill-v2-api:8000/">`,
`<link rel=stylesheet href=…>`, `<style>@import url(…)</style>`,
`<div style="background:url(http://…)">`, `<script>`, `onerror=`,
`<a href="javascript:…">` (text kept, link dropped), an SVG with an external
reference, a `data:` image that is not one of our assets. The no-remote-URL
check passes for every block type and every one of these.

**Gotenberg, observed on 2026-11-29** against the pinned image: a page with
an `<img>`, a `<link>`, an `<iframe>` and a CSS `url()` pointing at the API
container — an **unrestricted** Gotenberg fetched all four (the API's log
showed them); the **restricted** one (the compose flags) fetched none. The
same restricted Gotenberg still embedded a `data:` PNG (one image on the
page) and the `data:` Lora font (Type3 glyphs; without the font bytes
Chromium falls back to Times).

**Mutations, each a real FAIL line, each on a clean export, reverted:**

| Mutation | Caught by (FAIL line, abridged) |
|---|---|
| a fourth nesting level is accepted | `test_three_levels_are_accepted_and_a_fourth_is_refused` — `assert [] == ['“Logo” sits... up a level.']` |
| a flowing block is accepted inside a free container | `test_a_flowing_block_inside_a_free_container_is_refused` — `assert [] == ['“Crew list”...own instead.']` (and the untitled-frame test) |
| R1 is not applied inside a flow container | `test_rule_r1_applies_inside_a_flow_container` — the R1 sentence missing, a width sentence instead |
| the sanitiser lets a remote `img src` through | `test_the_sanitiser_keeps_only_the_allow_list[<img src="http://169.254.169.254/">-]` and three more (6 FAIL) |
| the renderer emits a `<link>` | `test_hostile_input_cannot_make_the_page_fetch_anything[cloud metadata image]` — `assert ['<link>', …] == []` (14 FAIL) |
| an automatic refresh overwrites a manual title | `test_a_manual_title_is_never_overwritten_by_a_refresh_and_reset_restores_it` (2 FAIL) |
| a fixed block loses `break-inside: avoid` | `test_the_flowing_and_fixed_marks_carry_the_page_break_rules`, and in a **real Gotenberg PDF** `test_a_free_container_is_never_split_across_a_page_break` — `AssertionError: (25, [1], [2])` (the frame's text on pages 1 and 2) |
| R1 is not enforced | `test_a_flowing_block_beside_a_fixed_block_is_refused` and two more (3 FAIL) |
| a layout with another company's theme renders in the preview (only the company guard on the preview's theme lookup removed) | `test_a_preview_of_another_company_s_theme_or_image_is_404` — `assert 200 == 404` |
| the PDF route re-renders instead of sending the previewed HTML | `test_the_pdf_route_sends_exactly_the_previewed_html` — the two strings differ |
| an SVG upload is accepted (the SVG check removed) | `test_an_svg_is_refused_with_its_own_sentence[…]` ×3 — the decoder still refused the file, but with the generic sentence; the test pins the SVG one |
| **web:** the editor draws its own preview from the layout | 12 FAIL in `layout-editor.test.tsx`, e.g. `shows the HTML the server rendered, in a frame that runs nothing` |
| **web:** a drop the engine refused is applied anyway | `refuses the contacts table beside the header…` — `Unable to find an element by: [data-testid="refusal"]` |

**In a browser** (the dev web server against an API, MinIO and Gotenberg
started from this worktree; Chromium in the app's browser pane):
themes created and edited (accent, Lora headings, H1 22 pt, P1 10 pt) with
the server preview following; a Header dragged from the palette onto the
page with the mouse; the Contacts table dropped beside it refused with the
engine's sentence; Contacts and Free text added with the keyboard-path Add
buttons; sample rows 40 reaching the preview (41 table rows in the frame's
HTML); Render PDF preview answered 200 with a PDF; a free container with a
header inside, and the Contacts table refused from it. Found and fixed on
the way: the preview was clipped (now scaled to its column), the canvas was
squeezed to ~90 px at 1680 px (now the layout list is a picker and the
preview sits beside only from 1900 px), the in-row drop strips were too thin
(the whole card is now a target, left or right half), a blocked popup would
have navigated the editor away from unsaved work (now a link), "the free
container the container block" (now "the free container"), and the theme's
"saved" notice disappeared on reload.

### Statically checked only

- `tsc --noEmit` and `next lint` on the web app (one pre-existing warning in
  `contacts/page.tsx`, not D1's).
- Page breaks in a PDF **reader** (the tests read the PDF's text with
  `pypdf`, they do not look at it).

### Not checked

- **Gotenberg's URL restrictions on the server** — observed on the dev
  network only; the server's compose file has the same flags (a test keeps
  them equal) but nobody has rendered there yet.
- Image upload through the browser (the API tests cover type, size,
  re-encoding and SVG); the staff read-only view in a browser (covered by
  component tests).
- A second mouse drag in the browser pane did not deliver its drop event
  (an automation limit: the same events dispatched in the page produced the
  refusal); a person's drag was not tried on a touchpad or in Safari.

## Findings

- **The Gotenberg container can reach the LAN, the API, Redis, PostgreSQL
  and the internet.** The flags close what *Chromium loads* (observed); they
  cannot close what the *container connects to*. The rendered HTML is
  self-contained and sanitised, JavaScript is off and download-from and
  webhooks are disabled, so nothing in FilmBill asks it to connect anywhere —
  but a Gotenberg or Chromium bug would have the whole network. Closing it is
  a Docker network of Gotenberg's own (`internal: true`) with the API and
  worker attached to both; not built (D171).

## Defaults chosen

- Fonts: DM Sans (default), Lora (serif), JetBrains Mono (mono), all OFL,
  variable WOFF2.
- Default page: A4 portrait, margins 12/12/14/12 mm, page numbers on, gaps
  4 mm. Default theme: the engine's palette and styles (H1 18 pt … caption
  7 pt). The first theme a company makes is its default.
- Preview: debounce 400 ms, sample size 10 in the editor and 5 in the theme
  preview; check debounce 300 ms. Canvas 3 px/mm at most, 1.6 at least.
  Free-container snap 1 mm (0.5 and 5 offered), arrow keys 1 mm, Shift 5 mm.
- Images: PNG/JPEG/WebP, 2 MB, 40 megapixels before decoding; free-text
  images small/medium/large = 20/40/70 mm high at most, at most 12 per block.
- A container's mode can only be changed while it is empty (the control
  says so).
- A logo or a line of text placed exactly in a free container is a header
  block showing only that (D171).

## What Mathias does on the server

1. `git pull`
2. Build every service together, then start (two commands, rule 14).
3. **Migration 0036** runs on the API's start (`alembic upgrade head`).
4. **The Gotenberg container is recreated** by `up -d`, because its command
   changed (the URL flags). Afterwards `GET /health/pdf` must answer with a
   PDF — the commands are in the closing message.

## SCOPE diff

D162–D171 added; §7 gains a "two modes, one engine" paragraph; §7.1 is
marked letter mode; §7.3 amended (pure Python renderer, themes, the
`sandbox` frame, the PDF preview as the exact view); §13 gains the D1 row.
The exact diff is `git show 782cfce -- docs/SCOPE.md`.
