# UI: one design rule for every settings page

Asked (2027-01-01), Mathias, with a screenshot of Settings → Documents: "The Documents Settings don't follow the other settings ui choices the padding from the top and left, also the font sizes are different. Doublecheck all settings windows, their paddings, the headlines, text fonts etc. and make sure they are following one design rule." And: "the document text tab in the settings should be part of right below Design in it's tab group."

**Built (D385):** `components/settings/settings-page.tsx` is the frame of every settings page (the rule is written in its doc comment); `CompanySection` uses it. Profile, Notifications, Calendars, Design, Documents, Team, New company and Admin moved onto it. Icons beside headlines are gone, as the company pages never had them. Catalog → Settings uses the same section heading size, and its headline is translated. The German breadcrumbs for Calendars and Documents are translated. Document texts sits under Design.

**Also fixed:** Settings → Calendars asked for its data before the company was known, so a reload showed "could not be loaded".

**Not changed:** the inside of the Design page's editors (`components/design/*`).
