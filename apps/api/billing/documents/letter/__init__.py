"""Letter mode (DD1): quotes, invoices and credit notes from a layout.

SCOPE §7 / P4 and D162: the same engine as the call sheet's sheet mode, for
the document that has an address window, a flow region (the items table) and
a footer. A letter layout is an ordered list of blocks bound to the
document's own data (`print_data`, the snapshot finalize stores); the
renderer computes nothing, it arranges what the calculation engine produced.

Pure, like the rest of `billing/documents`: no database, no web framework,
no network.
"""

from . import grid, model
from .blocks import BLOCKS, LABELS as BLOCK_LABELS, LetterBlock
from .default import default_layout
from .model import PRESETS, SCHEMA_VERSION, layout_problems, required_blocks
from .render import render_letter

__all__ = [
    "BLOCKS",
    "BLOCK_LABELS",
    "LetterBlock",
    "PRESETS",
    "SCHEMA_VERSION",
    "default_layout",
    "layout_problems",
    "render_letter",
    "required_blocks",
]
