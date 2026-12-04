"""Reads workout files into clean second-by-second data.

The engine is plain Python with no web or database code, so every number it produces can be
recomputed from the original file when a formula improves.
"""

from wolftrail_engine.version import ENGINE_VERSION

__all__ = ["ENGINE_VERSION"]
