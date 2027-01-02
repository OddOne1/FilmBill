# Licence audit

**Audited 2026-12-10, at `main` = a8f9ca2.** Standing rule (Mathias, 2026-12-10): every tool, library or service FilmBill uses or implements must be open source or self-built, with no proprietary APIs or SDKs.

"Open source" here means an OSI-approved licence. "Flagged" means proprietary, source-available, not OSI-approved, or open source with a practical problem for this rule.

FilmBill itself is AGPL-3.0. Everything below is compatible with that unless noted.

## Status after the swaps (SCOPE D273, 2026-12-10)

| # | Item | Status |
|---|------|--------|
| 1 | Redis | **Done.** Valkey `9.2.2-alpine` in all three compose files and CI. Existing instances clear their Redis directory once (`docs/deploy/server-test.md`). |
| 2 | Google and Apple Maps links | **Done.** Generated links go to OpenStreetMap. Pasted Google and Apple links are still read, as agreed. The one server-side request to Google or Apple stays: following a pasted short link once. |
| 3 | AWS S3 | **Done in the docs** (`docs/deploy/storage.md`). Self-hosted Garage is the documented default and was tested. The production compose file does not run a store yet. |
| 4 | Gotenberg fonts | **Done.** 8.40.0, verified to contain none of Microsoft's fonts. |
| 5 | MinIO fork | Left as is (dev and LAN test only). |
| 6 | Next.js telemetry in dev | **Done.** |
| 7, 8, 9 | Nominatim and Overpass, VIES and ABR, GitHub and others | Left as is, reasons below. |

The sections below describe the state **before** the swaps, as audited.

## Summary: what to act on

| # | Item | Where | Problem | Swap effort |
|---|------|-------|---------|-------------|
| 1 | **Redis `7-alpine`** | dev, prod, server-test compose and CI | The `7-alpine` tag is Redis 7.4.x, which is RSALv2/SSPLv1 (source-available, not OSI). Redis 7.2 and earlier were BSD-3. | **Easy.** Valkey. |
| 2 | **Google Maps and Apple Maps links** | `billing/planning/map_links.py`, `services/map_link_resolver.py` | Proprietary services are the default target of every "open map" and "directions" link. Link only, no key, no SDK. | **Easy to medium.** OpenStreetMap links. |
| 3 | **AWS S3 as production storage** | `config.py` (`S3_STORAGE=s3`), `docker-compose.prod.yml` has no storage service | Production storage is assumed to be a proprietary cloud service. | **Config only.** Self-hosted S3-compatible storage. |
| 4 | **Gotenberg 8.21.1 image** | all three compose files | The code is MIT, but this image installs Microsoft Core Fonts (proprietary EULA). FilmBill does not use them. | **Easy.** Bump to a tag without them. |
| 5 | **MinIO fork `pgsty/minio`** | dev and server-test compose | Licence is fine (AGPL-3.0), but upstream MinIO is archived and this fork has one maintainer. Dev and test only. | **Easy.** Garage or SeaweedFS. |
| 6 | **Next.js telemetry in dev** | `docker-compose.dev.yml` web service | Anonymous usage data goes to Vercel unless `NEXT_TELEMETRY_DISABLED=1`. Prod image already sets it. | **One line.** |
| 7 | **Public Nominatim and Overpass servers** | `config.py`, compose, `.env` generator | Software and data are open (GPL/AGPL, ODbL), but the public servers have usage policies and no guarantee. | **Medium, optional.** Self-host. |
| 8 | **Government look-up services (VIES, ABR)** | `services/vies.py`, `services/verification/abn_provider.py` | Public registers. No open-source equivalent exists for the data. | **None possible.** Accept. |
| 9 | **GitHub, Docker Hub, Cloudflare tunnel** | CI, images, test server | Proprietary hosting around the code, not in the code. | Out of scope, listed for completeness. |

Everything else (all Python and npm packages, Postgres, Mailpit, Caddy, Traefik, fonts) is OSI open source or an open font licence.

---

## 1. Docker images

| Image | Used in | Licence | Status |
|-------|---------|---------|--------|
| `postgres:15-alpine` | dev, prod, test, CI | PostgreSQL Licence (OSI) | OK |
| `redis:7-alpine` | dev, prod, test, CI | **RSALv2 or SSPLv1** (Redis 7.4.x) | **Flagged, see below** |
| `pgsty/minio:RELEASE.2026-08-04T00-00-00Z` | dev, test | AGPL-3.0 | OSI, but fork risk, see below |
| `gotenberg/gotenberg:8.21.1` | dev, prod, test | MIT (Gotenberg), plus contents | **Flagged for fonts, see below** |
| `axllent/mailpit:v1.21.8` | dev, test | MIT | OK |
| `traefik:v2.11` | prod | MIT | OK |
| `caddy:2.11.9-alpine` | test | Apache-2.0 | OK |
| `python:3.15-slim` | api, worker, beat | PSF licence, Debian packages (mixed free licences) | OK |
| `node:20-alpine` | web build, dev | MIT (Node), Alpine packages (mixed free licences) | OK for licence. Node 20 is past end of life (April 2026), which is a security matter, not a licence one. |

### Redis, flagged

- **Fact [Certain]:** Redis 7.4 and later are released under RSALv2 or SSPLv1 only. Redis 7.2 and earlier are BSD-3. Redis 8 adds AGPLv3 as a third option. I checked Docker Hub: the newest `7.x` tags are `7.4.x`, so `7-alpine` is a 7.4 build.
- **Replacement:** [Valkey](https://valkey.io), the Linux Foundation fork of Redis 7.2.4, BSD-3-Clause. Image `valkey/valkey:9-alpine` exists on Docker Hub.
- **Effort [Likely]:** Easy. Valkey speaks the Redis protocol, and the app uses `redis-py` and Celery's Redis transport, which both work against it. Change the `image:` line in four places (dev, prod, server-test compose, CI service) and the healthchecks, which call `redis-cli` (Valkey ships `valkey-cli`; whether the image keeps a `redis-cli` alias was not checked, so switch the commands to `valkey-cli` to be safe). Not tested here. Run the API suite against the real container before merging (CLAUDE.md rule 17b).
- **Cheaper alternative:** pin `redis:7.2-alpine` (BSD). It gets no further security fixes, so Valkey is better.
- **Client library:** `redis` (redis-py) is MIT. No change.

### MinIO fork, open source but fragile

- **Fact [Certain]:** `pgsty/minio` is AGPL-3.0. The compose comment already says it is one maintainer and dev/test only.
- **Context [Likely]:** upstream MinIO Community Edition went into maintenance mode in December 2025, and its repository was later archived. Sources disagree on the date. Binaries and images stopped coming from upstream, which is why the fork exists.
- **Replacements:** [Garage](https://garagehq.deuxfleurs.fr) (AGPL-3.0, Rust, actively released) or [SeaweedFS](https://github.com/seaweedfs/seaweedfs) (Apache-2.0). Both speak the S3 API.
- **Effort [Guessing]:** easy to medium. `s3_service.py` uses plain `boto3` with an `endpoint_url`, so no code change is expected. Garage needs its own bootstrap (layout, key and bucket creation) before the API's `ensure_bucket_exists` can work, so the compose file gets an init step, and path-style addressing may need setting. Test with the real container.
- **Priority:** low. Nothing in production depends on it.

### Gotenberg, flagged for bundled fonts

- **Fact [Certain]:** Gotenberg itself is MIT. Its 8.21.1 `Dockerfile` installs `ttf-mscorefonts-installer` (checked at tag `v8.21.1`). Those fonts are under Microsoft's EULA, which is proprietary. Tags `v8.30.0` and `v8.31.0` no longer contain that line.
- **Impact [Certain]:** FilmBill documents use bundled open fonts (DM Sans, Lora, JetBrains Mono, all SIL OFL, embedded as data URIs; `billing/documents/fonts.py`, `apps/api/data/fonts/FONTS.md`). The Microsoft fonts are in the image but unused. We never redistribute the image (rule 18), so there is no redistribution issue today.
- **Other contents:** Chromium (BSD-3 and others), LibreOffice (MPL-2.0), PDFtk (GPL-2.0), qpdf (Apache-2.0), pdfcpu (Apache-2.0), ExifTool. All open source, running as separate programs in a separate container.
- **Replacement:** bump to Gotenberg 8.30 or later. **Effort:** easy to change, but CLAUDE.md pins the exact tag because a Chromium change can re-flow an invoice. Do it as its own change and compare rendered PDFs of a quote and an invoice before and after. A different PDF renderer (for example WeasyPrint, BSD-3) would be a rewrite of the document engine and is not recommended.

---

## 2. Python packages (API)

Resolved from `apps/api/requirements.txt` in a clean virtualenv with `pip-licenses` (78 packages incl. transitive, plus `gunicorn` in the prod image). Every one is OSI open source. **No flagged packages.**

### Direct dependencies

| Package | Version | Licence |
|---------|---------|---------|
| fastapi | 0.115.0 | MIT |
| uvicorn | 0.30.6 | BSD-3-Clause |
| gunicorn (prod image only) | latest | MIT |
| sqlalchemy | 2.0.54 | MIT |
| alembic | 1.13.3 | MIT |
| psycopg2-binary | 2.9.13 | LGPL with exceptions |
| pydantic / pydantic-settings | 2.14.4 / 2.15.0 | MIT |
| python-jose | 3.5.0 | MIT |
| bcrypt | 4.2.0 | Apache-2.0 |
| python-multipart | 0.0.12 | Apache-2.0 |
| boto3 / botocore | 1.35.30 / 1.35.99 | Apache-2.0 |
| celery | 5.4.0 | BSD-3-Clause |
| kombu | 5.4.2 | BSD-3-Clause |
| redis (client) | 5.1.0 | MIT |
| httpx | 0.28.1 | BSD-3-Clause |
| requests | 2.32.3 | Apache-2.0 |
| email-validator | 2.3.0 | Unlicense (public domain) |
| jinja2 | 3.1.6 | BSD-3-Clause |
| cryptography | 43.0.1 | Apache-2.0 or BSD-3-Clause |
| starlette | 0.38.6 | BSD-3-Clause |
| tzdata | 2024.2 | Apache-2.0 |
| pyotp | 2.9.0 | MIT |
| qrcode | 7.4.2 | BSD |
| osm-shortlink | 3.0.4 | 0BSD. Builds the short `osm.org/go/…` location link, no request (D375) |
| Pillow | 13.0.0 | MIT-CMU (HPND). Since P5 also builds the sRGB colour profile of the PDF/A files (`ImageCms`, LittleCMS inside, MIT) |
| lxml | 6.2.1 | BSD-3-Clause. Builds the e-invoice XML (P5). Links libxml2 and libxslt (MIT), bundled in the wheel |
| drafthorse | 2025.2.0 | Apache-2.0 (pretix). Declared **only** for the official Factur-X XSD files it ships (FNFE-MPE, free to use); none of its code is called (P5) |
| zxcvbn | 4.5.0 | MIT |
| PyYAML | 6.0.4 | MIT |
| nh3 | 0.3.8 | MIT |
| pytest, pytest-asyncio | 8.4.2, 0.26.0 | MIT, Apache-2.0 |
| pypdf | 7.2.0 | BSD-3-Clause. Tests, and since P5 the app: `services/pdfa.py` makes the PDF/A-3b |

### Notes on the transitive set

- **LGPL: psycopg2-binary.** Open source and compatible with AGPL. It is dynamically imported, not modified. The wheel bundles libpq (PostgreSQL Licence) and OpenSSL (Apache-2.0).
- **MPL-2.0: certifi.** File-level copyleft, unmodified. Fine.
- **PSF-2.0: typing_extensions, greenlet (MIT AND PSF-2.0).** Fine.
- Remaining transitives are MIT, BSD, Apache-2.0, ISC or Unlicense.

---

## 3. npm packages (`apps/web`)

From `pnpm licenses list` on the lockfile, installed on Linux: **525 packages in total, 86 in the production dependency tree.** Platform-specific optional binaries for macOS and Windows are the same packages under the same licences. Every licence is OSI open source or a free-culture/data licence. **No flagged packages.**

| Licence | Packages (all) | Packages (production tree) |
|---------|---------------|------------------|
| MIT | 450 | 77 |
| ISC | 28 | 3 |
| Apache-2.0 | 17 | 3 |
| BSD-2-Clause / BSD-3-Clause | 9 / 4 | 0 / 1 |
| BlueOak-1.0.0 | 5 | 0 |
| MPL-2.0 | 4 | 0 |
| CC0-1.0, MIT-0, 0BSD, `(MIT OR CC0-1.0)`, Python-2.0 | 2, 2, 1, 1, 1 | 0, 0, 1 (tslib), 0, 0 |
| CC-BY-4.0 | 1 | 1 |

### Direct dependencies

- **MIT:** all `@radix-ui/*`, all `@dnd-kit/*` (dashboard drag, checked in the installed `package.json` files 2026-12-10), `@zxcvbn-ts/*`, `clsx`, `cmdk`, `next`, `react`, `react-dom`, `swr`, `tailwind-merge`, `zustand`, and the dev tools (`vitest`, `eslint`, `jsdom`, `tailwindcss`, `postcss`, `autoprefixer`, `openapi-typescript`, `@testing-library/*`, `@vitejs/plugin-react`, `@types/*`).
- **Apache-2.0:** `class-variance-authority`, `typescript` (dev).
- **ISC:** `lucide-react`, `react-image-crop` (the logo window, no dependencies, checked 2027-01-02).

### Notes

- **`caniuse-lite` is CC-BY-4.0.** It is browser-support data, pulled in by Next.js through browserslist. Free licence with attribution. Not software code. Fine.
- **MPL-2.0 (dev only):** `axe-core`, `lightningcss`. Not shipped in the production image.
- **Next.js is MIT**, although Vercel authors it. It collects anonymous telemetry unless disabled. The production Dockerfile sets `NEXT_TELEMETRY_DISABLED=1` in builder and runner stages. **The dev compose `web` service does not** (item 6). Fix: add `NEXT_TELEMETRY_DISABLED=1` to its `environment:`.
- **Fonts:** DM Sans, Lora and JetBrains Mono are SIL OFL 1.1 and self-hosted (`next/font/local`, no Google Fonts request). The licence texts ship beside the font files.
- **Data file:** `apps/api/data/common_passwords.txt` derives from SecLists (MIT), noted in its header.

---

## 4. External services the code calls or links to

| Service | What for | Called from | Open? | Verdict |
|---------|----------|-------------|-------|---------|
| Google Maps | "Open map" and "Directions" links; pasted short links followed once server-side | `map_links.py`, `map_link_resolver.py` | Proprietary | **Flagged** |
| Apple Maps | Accepted as pasted link source; short links followed once | same | Proprietary | **Flagged** (minor) |
| OpenStreetMap embed | Map iframe on a location | `map_links.embed_link` | Open data (ODbL) | OK |
| Nominatim (public, `nominatim.openstreetmap.org`) | Reverse geocoding of a pin | `services/nominatim.py` | Software GPL-2.0, data ODbL | OK, usage policy applies |
| Overpass (public: `overpass-api.de`, `overpass.private.coffee`) | Nearest hospital for call sheets | `services/osm_hospitals.py` | Software AGPL-3.0, data ODbL | OK, usage policy applies |
| VIES (European Commission) | VAT number check | `services/vies.py` | Public government service | Accept |
| ABR (Australian Business Register) | ABN check, needs a registered GUID | `services/verification/abn_provider.py` | Public government service | Accept |
| SMTP server of the user's choice | Outgoing mail | `services/email_service.py` | Standard protocol | OK. Mailpit in dev. |
| S3-compatible storage | Documents and pictures | `services/s3_service.py` | Standard protocol | See below |

No analytics, error-tracking, payment, captcha, AI, CDN or font services are called (searched `apps/`, compose files, scripts, deploy).

### Google and Apple Maps links, flagged

- **Fact [Certain]:** `map_link()` and `directions_link()` build `https://www.google.com/maps/...` URLs. No key, no account, no SDK, no request from our servers when generating them. Opening the link happens in the person's own browser. The one server-side request is `map_link_resolver`, which follows a pasted `maps.app.goo.gl` or Apple short link (Mathias approved this on 2026-11-28).
- **Why it still counts:** the rule covers services, and these links send every user to Google by default.
- **Replacement:** OpenStreetMap links. Map: `https://www.openstreetmap.org/?mlat=LAT&mlon=LON#map=17/LAT/LON`. Directions: `https://www.openstreetmap.org/directions?from=...&to=...` (routing by OSRM, GraphHopper or Valhalla, all open source).
- **Effort [Likely]:** easy for generated links (two constants and their tests, plus the call-sheet snapshot text in `sheet_blocks.py`). Medium if the paste feature for Google share links must stay, because it exists to read Google's own link formats. Suggested approach: switch the generated links to OSM, keep the paste reader as an input convenience (we read a link the user brought, we do not send them there), and decide whether short-link following stays. Directions on OSM are weaker than Google's for road trips, and this is the one UX cost. An optional per-company setting could allow a different link provider.

### AWS S3 for production, flagged

- **Fact [Certain]:** `config.py` documents `S3_STORAGE=s3` for AWS S3, and `docker-compose.prod.yml` runs no storage service ("production storage is real S3" in the MinIO comment).
- **Replacement:** any self-hosted S3-compatible store (Garage, SeaweedFS, Ceph RGW), or an EU S3-compatible hosting provider if self-hosting is unwanted. AWS is the only proprietary option, and it is not required.
- **Effort [Likely]:** no code change. `S3_STORAGE` set to anything but `s3` takes `S3_ENDPOINT` from config. The production compose would need a storage service added, plus `S3_PUBLIC_ENDPOINT` for presigned URLs (rule 16). This also resolves the MinIO fork concern, because dev, test and prod can then run the same software.

### Nominatim and Overpass

Both public instances have fair-use policies (Nominatim: about one request per second, a valid User-Agent, caching, no bulk use). FilmBill caches Nominatim results and sends a generic User-Agent ("FilmBill (self-hosted production software)"). For a single company this stays within the policy. If it ever becomes a problem, both can be self-hosted (`NOMINATIM_URL` and `OVERPASS_URLS` are already settings), at the cost of a large OSM extract on disk. Not recommended now.

### VIES and ABR

These are official registers, so no open-source substitute exists for their data. They are plain HTTPS calls with no SDK. The ABR call needs a registration GUID that the user supplies. Treat as acceptable unless Mathias says otherwise. Whether both fail soft when unreachable was not checked in this audit.

---

### Test and CI tooling that is not in the app (P5)

| Tool | Version | Licence | Use |
|---|---|---|---|
| Mustang CLI | 2.27.0 | Apache-2.0 | Validates the e-invoice PDF and XML in `tests/test_einvoice_validator.py`; CI downloads the jar from Maven Central and checks its sha256. Never runs in the app. |
| veraPDF (bundled in Mustang) | — | GPL-3.0 or MPL-2.0 (dual) | PDF/A rules. Used by running Mustang, not linked into FilmBill. |
| OpenJDK | CI image | GPL-2.0 with Classpath Exception | Runs the jar in CI only. |

## 5. Infrastructure outside the code

Not dependencies of FilmBill, but part of how it is built and run. Listed for completeness.

- **GitHub** (hosting, pull requests, Dependabot) and **GitHub Actions** (CI). Proprietary service. The actions used (`actions/checkout`, `setup-node`, `setup-python`, `docker/setup-buildx-action`, `pnpm/action-setup`) are MIT or Apache-2.0. CI could move to Forgejo/Gitea Actions or Woodpecker with moderate effort. Not recommended while the repository lives on GitHub.
- **Docker Hub** (image source, and Watchtower for v1). Proprietary registry, open-source images. Any OCI registry works.
- **Cloudflare tunnel** (test server access, per project notes). Proprietary service. Open alternatives: WireGuard, Tailscale-compatible Headscale, or a plain reverse proxy with a public IP.
- **Let's Encrypt** (Traefik ACME in prod). Open CA and protocol.

---

## 6. How to keep this true

- Check the licence of any new dependency before adding it, and add a row here in the same PR.
- Re-run the Python check with `pip install -r apps/api/requirements.txt pip-licenses && pip-licenses --format=csv` in a clean virtualenv, and the npm check with `pnpm install --frozen-lockfile && pnpm licenses list --json`.
- Floating tags (`redis:7-alpine`, `postgres:15-alpine`) can change licence without a diff in this repository. That is exactly how Redis got here. Pin to exact versions when swapping.
- Not done in this audit: a CI job that fails on a new non-OSI licence. It would be a small addition once the flagged items are decided.

## Method and limits

- Python: clean virtualenv on Python 3.13 (sandbox), versions from `requirements.txt`. Transitive versions are whatever pip resolved on 2026-12-10, and the production image uses Python 3.15, so a few transitives may differ.
- npm: lockfile-exact, Linux install.
- Docker images: upstream licence files and Dockerfiles, Docker Hub tags. Image contents inside Alpine and Debian base layers were not scanned package by package.
- Licence classification is mine, not legal advice. Where sources disagree (MinIO archive date, which Redis 7.x versions are affected), I used the primary source (Redis `LICENSE.txt` on the `7.4` branch, Gotenberg `Dockerfile` at the tags named above) or marked the claim.
- Not run: any swap. This document changes no dependency.

## Added since the audit

| Date | Item | Licence | Where |
|------|------|---------|-------|
| 2026-12-13 | `icalendar` 7.3.3 (Plone Foundation) | BSD-2-Clause (read from the installed package's metadata) | **Tests only**, pinned in `apps/api/requirements.txt`: reads the calendar feed back so `services/ics.py` is not marked right by its own writer. The feed itself is written by hand. |
| 2026-12-30 | `icalendar` 7.3.3 and `python-dateutil` 2.9.0.post0 as **production** dependencies (CAL3, `services/busy_service.py`) | icalendar BSD-2-Clause (above); python-dateutil Apache-2.0 / BSD dual licence (read from the package metadata; both compatible with AGPL-3.0) | `icalendar` was tests-only; the busy-time reader now parses the entries of a person's own calendar with it, and `python-dateutil` works out the repeats of a recurring entry. Both were already installed (celery and icalendar need dateutil); `python-dateutil` is now pinned on its own because production code imports it. |
| 2026-12-30 | `astral` 3.2 (production) and the Open-Meteo server (`open-meteo` container, C2) | astral Apache-2.0; Open-Meteo AGPL-3.0, its weather data CC BY 4.0 (the printed block carries the credit line) | astral computes sunrise and sunset in the API. The forecast comes from our own Open-Meteo server; its hosted free API is for non-commercial use only and is not used. |
| 2026-12-13 | `Radicale` 3.9.3 (Unrud and contributors) | GPL-3.0 (read from the installed package's metadata; compatible with this project's AGPL-3.0) | **Tests only**, pinned in `apps/api/requirements.txt` and run as a **separate process** (`tests/radicale_server.py`), never imported: a real CalDAV server for the calendar push to talk to. Its own dependencies (vobject Apache, passlib, defusedxml PSFL, bcrypt Apache) come with it. |
| 2026-12-29 | `defusedxml` 0.7.1 (Christian Heimes) | PSFL, the Python Software Foundation licence (read from the package metadata; compatible with AGPL-3.0) | Reads the XML a calendar server sends back (`caldav_discovery`, `caldav_client`) without expanding entities, so a hostile server cannot exhaust memory. Already installed through Radicale; now pinned on its own in `apps/api/requirements.txt` because production code uses it. |
| 2027-01-01 | `osm-shortlink` 3.0.4 (production). Also Google Maps **links** (D375) | 0BSD. The links are plain URLs | Mathias asked for a Google Maps link beside OpenStreetMap. Nothing of Google's is used, loaded or called: no SDK, no API, no key. |
