/**
 * A list row that opens its item wherever it is clicked. Lives under components/
 * so Tailwind scans these class names (tailwind.config.ts only reads app/ and components/).
 *
 * The row's main <Link> keeps being a real link (middle-click, ⌘-click, "open
 * in a new tab", keyboard, screen readers) and its ::after covers the whole
 * row. Anything else clickable inside the row (another link, a button) sits
 * above that cover with ROW_ABOVE, so it still gets its own click.
 *
 * Why not an onClick on the row: it needs the router, loses ⌘-click and
 * "open in new tab", and has to guess which clicks belong to inner controls.
 */
export const ROW = 'relative cursor-pointer hover:bg-bg-hover/50'
export const ROW_LINK = "after:absolute after:inset-0 after:content-['']"
export const ROW_ABOVE = 'relative z-10'
