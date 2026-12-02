"""Process-wide caches.

Both are keyed by content (coil geometry, grid, quadrature, backend), so
they hold nothing that cannot be rebuilt from a scene document and could be
replaced by a shared store if the API is ever hosted.
"""

from __future__ import annotations

import os

from fluxlab_engine import BasisCache, TableCache

DEFAULT_CACHE_MB = 256
DEFAULT_TABLE_CACHE_MB = 64


def make_basis_cache() -> BasisCache:
    megabytes = float(os.environ.get("FLUXLAB_BASIS_CACHE_MB", DEFAULT_CACHE_MB))
    return BasisCache(max_bytes=int(megabytes * 1024 * 1024))


def make_table_cache() -> TableCache:
    """Field tables for line tracing: one per winding shape, about 1.5 MB each."""
    megabytes = float(os.environ.get("FLUXLAB_TABLE_CACHE_MB", DEFAULT_TABLE_CACHE_MB))
    return TableCache(max_bytes=int(megabytes * 1024 * 1024))
