import * as React from 'react'

/**
 * The two halves of a layout editor: what is edited on the left, the server's
 * preview on the right. The preview goes underneath when both do not fit,
 * which depends on the room the editor has, not on the window: the side menus
 * take a changing share of it.
 */
export function EditorSplit({ preview, children }: { preview: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap gap-4" data-testid="editor-split">
      {/* Side by side from 61rem of room. The left half grows first, up to what
          its widest editor can use; the preview gets what is beyond that. */}
      <div className="min-w-0 max-w-[60rem] flex-[999_1_34rem] space-y-3">{children}</div>
      <div className="min-h-[640px] min-w-0 flex-[1_1_26rem]">{preview}</div>
    </div>
  )
}
