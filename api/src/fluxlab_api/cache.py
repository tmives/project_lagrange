"""Process-wide basis cache.

Keyed by content hashes (coil geometry, grid, quadrature, backend), so it
holds nothing that cannot be rebuilt from a scene document and could be
replaced by a shared store if the API is ever hosted.
"""

from __future__ import annotations

import os

from fluxlab_engine import BasisCache

DEFAULT_CACHE_MB = 256


def make_basis_cache() -> BasisCache:
    megabytes = float(os.environ.get("FLUXLAB_BASIS_CACHE_MB", DEFAULT_CACHE_MB))
    return BasisCache(max_bytes=int(megabytes * 1024 * 1024))
