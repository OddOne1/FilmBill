# DD9: the call sheet layout editor laid out like the document editor

Asked (2027-01-01) whether the call sheet editor should look like the document one, Mathias: "yes on your question. preview on the right or below if the view isn't wide enough".

**Built (D380):** `components/design/editor-split.tsx`, used by both editors: editing on the left, the preview on the right, underneath when the room the editor has is under 61 rem (the side menus count, so the window width alone does not decide). In the call sheet editor the block list moved from a left column to "add" buttons under the page, as in the document editor (still draggable), and the page or block settings sit beside the page, or under it when there is no room.

**Not changed:** how a call sheet layout is built (free rows, containers, page settings). Web only.
