"""The block registry, as one import for the rest of the package."""

from .blocks import BLOCK_TYPES, BlockType, assets_used, new_block

__all__ = ["BLOCK_TYPES", "BlockType", "assets_used", "new_block"]
