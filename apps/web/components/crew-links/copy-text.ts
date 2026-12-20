/**
 * Put text on the clipboard, and say whether it worked.
 *
 * `navigator.clipboard` exists only in a secure context (https, or
 * localhost). The LAN test instance is plain http, where the whole API is
 * `undefined`; an unguarded call threw before anything was shown and the
 * button looked dead (rule 17c, settings/admin invite link). So: try the
 * modern API, then the old selection trick, and when both fail return false so
 * the caller can show the text for copying by hand.
 */
export async function copyText(text: string): Promise<boolean> {
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    // fall through to the selection trick
  }
  try {
    const field = document.createElement('textarea')
    field.value = text
    field.setAttribute('readonly', '')
    field.style.position = 'fixed'
    field.style.opacity = '0'
    document.body.appendChild(field)
    field.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(field)
    return ok
  } catch {
    return false
  }
}
