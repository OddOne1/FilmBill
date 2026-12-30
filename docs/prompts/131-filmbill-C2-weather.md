# C2 — weather on call sheets

Mathias (2026-12-30): "another feature we can auto gather for our callsheets. The weather data through open-meteo". Kind and length of the forecast selectable per project and per call sheet; refresh only while the call sheet editor is open.

**Built (D372):** the `open-meteo` service (our own, on by default in the server-test stack, profile `weather` in dev and prod), `services/weather_client.py` and `weather_service.py`, `billing/documents/callsheet/weather.py`, the bound `weather` block (standard sheet: one per day after the key times), sunrise and sunset with `astral`, project default and per-sheet settings (`GET/PUT /projects/{id}/weather-settings`, `POST /call-sheets/{id}/weather/refresh`), migration 0104. Times of the 3-hour rows are the location's local time.

**Tried:** Open-Meteo built from its source and run against its public storage: forecasts for about a dozen places, about 60 MB in `docker stats`, fine under a 512 MB limit; the first request on an empty cache took up to a minute. The API tests replay one recorded real reply through a local HTTP server.

**Not tried:** the published image `ghcr.io/open-meteo/open-meteo:1.10.1` itself (the sandbox cannot download it), the block through the real Gotenberg, a real browser.

**Not built:** a background refresh, weather in the call sheet e-mail text, weather anywhere outside call sheets.
