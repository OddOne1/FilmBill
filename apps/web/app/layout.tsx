import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { ToastProvider } from "@/components/shared/toast";
import { ThemeInitializer } from "@/components/shared/theme-initializer";
import { FaviconInitializer } from "@/components/shared/favicon-initializer";
import { ThemeColorsInitializer } from "@/components/shared/theme-colors-initializer";
import { cookies, headers } from "next/headers";
import { I18nProvider } from "@/components/shared/i18n-provider";
import { FORMALITY_COOKIE, LOCALE_COOKIE, isFormality, resolveLocale } from "@/lib/i18n";
import { loadMessages } from "@/lib/i18n/catalog";
import { fetchSiteSettingsServer, toPublicMediaUrl } from "@/lib/site-settings-server";
import "./globals.css";

// Self-hosted, not next/font/google: the Google loader downloads the font at
// BUILD time, and one bad answer from Google failed CI's prod web image on
// 2a6f120. The file and its licence live in fonts/dm-sans/ (see README.md).
// One variable file covers every weight; upright only, as before.
const dmSans = localFont({
  src: "../fonts/dm-sans/DMSans-Variable.woff2",
  weight: "100 1000",
  style: "normal",
  display: "swap",
  variable: "--font-dm-sans",
  preload: false,
});

// Look B (Mathias, 2026-12-21): Figtree, self-hosted the same way (OFL, see
// fonts/figtree/README.md). Latin only; DM Sans above covers the rest of the
// characters, then the system font. `--font-sans` in globals.css chains them.
const figtree = localFont({
  src: "../fonts/figtree/Figtree-Latin-Variable.woff2",
  weight: "300 900",
  style: "normal",
  display: "swap",
  variable: "--font-figtree",
  preload: true,
});

export async function generateMetadata(): Promise<Metadata> {
  const base: Metadata = {
    title: "FilmBill",
    description: "Self-hosted invoicing, accounting and production resources",
  };

  // Fetched server-side so the favicon is already correct in the very
  // first HTML response -- no client-side swap, no flash of the default,
  // and every visitor (not just the browser tab that uploaded it) sees it
  // immediately. See favicon-initializer.tsx for the live-update companion
  // (keeps an already-open tab in sync right after a superadmin uploads a
  // new one, without needing a full reload).
  //
  // icons is now ALWAYS set explicitly (custom favicon_url when present,
  // otherwise the bundled default at /logo-icon.png) rather than only when
  // a custom one exists. Previously, when no custom favicon was set, this
  // fell through to Next's file-based app/favicon.ico convention icon --
  // but that file-convention icon ALWAYS renders its own
  // <link rel="icon" sizes="32x32"> regardless of what generateMetadata
  // sets, so it kept coexisting alongside the dynamic one even after a
  // custom favicon WAS uploaded. Safari picks the sizes="32x32" one over
  // the size-less dynamic one, so it kept showing the old default forever,
  // no matter what the SSR or client-side code did. app/favicon.ico has
  // been deleted from the repo for exactly this reason -- generateMetadata
  // is now the single source of truth for the tab icon, full stop.
  //
  // CORRECTION 2026-07-31: the favicon.ico deletion above was an incomplete
  // fix -- app/icon.png and app/apple-icon.png are the SAME Next.js
  // file-based icon convention (auto-generate their own <link rel="icon">/
  // <link rel="apple-touch-icon"> regardless of generateMetadata, exactly
  // like favicon.ico did) and were left in the repo the whole time,
  // shipped in the same original commit (94dfc47) as favicon.ico. This is
  // what was actually causing the old default logo to flash in on reload
  // and occasionally win outright -- not just a Safari cache quirk as
  // previously diagnosed (see the now-corrected freeframe-safari-favicon-
  // cache-false-alarm memory). Both files have been deleted for the same
  // reason favicon.ico was. If a favicon bug resurfaces again, check for
  // ANY file matching Next's icon/apple-icon/favicon convention re-added
  // under app/ before re-diagnosing as a browser cache issue.
  //
  // the fetch itself moved to lib/site-settings-server so the
  // sidebar could reuse it rather than grow a third copy. The env reasoning
  // that used to sit inline here (NEXT_PUBLIC_API_URL is build-time only,
  // and a Docker multi-stage build does not carry it into the runner stage,
  // so "/api" is hardcoded as the fallback) moved with it.
  // An unreachable backend at render time returns null from the helper
  // (it never throws), so this falls back to the bundled default icon
  // rather than failing the whole page render.
  const siteSettings = await fetchSiteSettingsServer();
  const iconHref = toPublicMediaUrl(siteSettings?.favicon_url) ?? "/logo-icon.png";
  base.icons = { icon: iconHref };

  return base;
}

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#0A0A0B",
};

export default async function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  // The display language: the person's own choice (cookie), else the browser's
  // preference, else English. Decided HERE, on the server, so the very first
  // paint is already in it and <html lang> is right for screen readers.
  const locale = resolveLocale(
    cookies().get(LOCALE_COOKIE)?.value,
    headers().get("accept-language"),
  );
  const messages = await loadMessages(locale);
  const formalityCookie = cookies().get(FORMALITY_COOKIE)?.value;
  const formality = isFormality(formalityCookie) ? formalityCookie : "sie";

  return (
    <html lang={locale} suppressHydrationWarning className={figtree.variable + " " + dmSans.variable}>
      <head>
        {/* Inline script to apply theme BEFORE paint -- prevents flash */}
        <script
          dangerouslySetInnerHTML={{
            __html: "(function(){try{var d=JSON.parse(localStorage.getItem('fb-theme')||'{}');var t=d.state&&d.state.theme||'dark';if(t==='system'){t=window.matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light'}document.documentElement.setAttribute('data-theme',t)}catch(e){document.documentElement.setAttribute('data-theme','dark')}})()",
          }}
        />
      </head>
      <body className="font-sans antialiased">
        <ThemeInitializer />
        <FaviconInitializer />
        <ThemeColorsInitializer />
        <I18nProvider locale={locale} messages={messages} formality={formality}>
          <ToastProvider>{children}</ToastProvider>
        </I18nProvider>
      </body>
    </html>
  );
}
