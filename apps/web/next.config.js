/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone',
  // Lint is its own CI job and its own `pnpm lint`. Failing the build on it
  // too would just make one problem look like two.
  eslint: {
    ignoreDuringBuilds: true,
  },
  images: {
    // Nothing is loaded straight from the object store: brand images and
    // avatars come through the API's own proxy (apps/api/routers/files.py),
    // which is why there is no MinIO/S3 host listed here.
    remotePatterns: [],
  },
  // P1b-4: the screen is called Contacts now. The old addresses keep
  // working so no bookmark breaks; the API and the code still say party.
  // Not permanent (307): a browser caches a 308 for good, and the day the
  // old path means something else again it should not be stuck.
  async redirects() {
    return [
      { source: '/parties', destination: '/contacts', permanent: false },
      { source: '/parties/:id', destination: '/contacts/:id', permanent: false },
      // UI-1: crew are people, so there is no Crew page any more; they are
      // the Crew tab of the Contacts list.
      { source: '/crew', destination: '/contacts?tab=crew', permanent: false },
      // L1b: locations live in each project (its Locations tab); there is no
      // general Locations page any more.
      { source: '/locations', destination: '/projects', permanent: false },
      // CAT-1: Catalog and Gear are one. The catalog's settings screens are
      // under Catalog → Settings; the gear list is the Equipment tab. An
      // old `/gear/{device id}` is NOT here: it needs the device's item,
      // which `app/(dashboard)/gear/[id]/page.tsx` asks the API for.
      { source: '/catalog/categories', destination: '/catalog/settings/categories', permanent: false },
      { source: '/catalog/units', destination: '/catalog/settings/units', permanent: false },
      { source: '/catalog/rental-factors', destination: '/catalog/settings/rental-factors', permanent: false },
      { source: '/catalog/import', destination: '/catalog/settings/import', permanent: false },
      { source: '/catalog/calculator', destination: '/catalog/settings/calculator', permanent: false },
      { source: '/gear', destination: '/catalog/equipment', permanent: false },
    ]
  },
}

module.exports = nextConfig
