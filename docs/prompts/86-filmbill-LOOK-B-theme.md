# 86 — LOOK-B: the "Soft and friendly" look as editable theme tokens

Written by Claude from Mathias's decision of 2026-12-21: "we will go with design B but not settle on any fixed colors since we have the color selector in the settings anyway, but if you do need to have a base color set, let's make that Night for Darkmode and Sand and navy for day mode". Web only, no migration. All of CLAUDE.md applies.

1. **Defaults, not fixed colours.** `app/globals.css` dark block = Night, light block = Sand and navy. Settings → Branding → Theme colors still overrides both; `lib/color-utils.ts` `DEFAULT_*_TOKENS` hold the same base values so the editor shows the right starting point. `lib/__tests__/theme-defaults.test.ts` parses the CSS tokens and checks they equal those defaults and that text, hint, button and status pairs meet contrast (4.5:1; hints 4:1 on cards).
2. **Shape as tokens.** `--radius-xs…2xl` (6–24px) now drive Tailwind's `rounded-*` (the config had no mapping before, so the variables were unused); `--radius-btn` makes buttons pills. A custom radius is one token away.
3. **Type.** Figtree (OFL, self-hosted in `fonts/figtree/`, loaded with `next/font/local`) first, DM Sans as fallback for characters outside Figtree's Latin subset. Font variables sit on `<html>`, because `--font-sans` is declared on `:root` and can only see variables defined there or above.
4. **Theme picker previews** in Settings → Appearance show the new defaults.

Known leftovers: the bundled login logo (`public/logo-full.png`) is still the old blue; components that hard-code `text-white` / `bg-black` (about 150 uses) do not follow the tokens; the other designs (A, C, D) were not built. Light hint text (`--text-tertiary`) is a little darker than the mockup so it passes contrast.
