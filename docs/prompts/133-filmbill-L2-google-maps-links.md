# L2 — a Google Maps link beside the OpenStreetMap one

Mathias (2027-01-01): "would it still be possible to get a google maps link even if we internally use openstreetmap?", then "that works for me, one little addition though is the openstreetmap link would need to be shorter as well".

**Built (D375):** `google_map_link` beside `map_link` (locations, hospital suggestions, crew page), both on screen; `companies.map_provider` (default `google`, migration 0106) for call sheet link, QR code and hotel routes; the OpenStreetMap link is the short `osm.org/go/…` form.

**Not tried:** opening either link in a real browser (the sandbox cannot reach those sites), the QR code on a phone, a PDF through the real Gotenberg.
