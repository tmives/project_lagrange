"""Binary frames: a JSON header followed by raw little-endian arrays.

Layout:

    bytes 0-3    magic b"FLXB"
    bytes 4-7    header length H (uint32, little-endian)
    bytes 8-...  header: UTF-8 JSON, padded with spaces so the payload starts
                 on an 8-byte boundary
    payload      arrays back to back, each starting on an 8-byte boundary

The header's "arrays" list gives each array's name, dtype, shape, and byte
offset relative to the start of the payload. The alignment lets a browser
create typed-array views on the received buffer without copying.
"""

from __future__ import annotations

import json
import struct
from collections.abc import Mapping, Sequence

import numpy as np

MAGIC = b"FLXB"
MEDIA_TYPE = "application/vnd.fluxlab.frame"
_ALIGN = 8
_DTYPES = {"float32": "<f4", "uint8": "u1", "uint32": "<u4"}


def _pad(n: int) -> int:
    return (-n) % _ALIGN


def layout(arrays: Sequence[tuple[str, np.ndarray]]) -> list[dict]:
    """Array specs (name, dtype, shape, offset, nbytes) for a payload."""
    specs = []
    offset = 0
    for name, a in arrays:
        dtype = a.dtype.name
        if dtype not in _DTYPES:
            raise ValueError(f"array {name!r}: unsupported dtype {dtype}")
        specs.append({"name": name, "dtype": dtype, "shape": list(a.shape), "offset": offset, "nbytes": a.nbytes})
        offset += a.nbytes + _pad(a.nbytes)
    return specs


def encode_frame(header: Mapping, arrays: Sequence[tuple[str, np.ndarray]]) -> bytes:
    """Encode `header` (which must already contain the matching "arrays" list
    from `layout`) and the arrays into one frame."""
    head = json.dumps(header, separators=(",", ":"), allow_nan=False).encode()
    head += b" " * _pad(8 + len(head))
    parts = [MAGIC, struct.pack("<I", len(head)), head]
    for _, a in arrays:
        raw = np.ascontiguousarray(a, dtype=_DTYPES[a.dtype.name]).tobytes()
        parts += [raw, b"\0" * _pad(len(raw))]
    return b"".join(parts)


def decode_frame(frame: bytes) -> tuple[dict, dict[str, np.ndarray]]:
    """Inverse of `encode_frame` (used by tests and Python clients)."""
    if frame[:4] != MAGIC:
        raise ValueError("not a FluxLab frame")
    (head_len,) = struct.unpack("<I", frame[4:8])
    header = json.loads(frame[8:8 + head_len])
    payload = memoryview(frame)[8 + head_len:]
    arrays = {}
    for spec in header["arrays"]:
        raw = payload[spec["offset"]:spec["offset"] + spec["nbytes"]]
        arrays[spec["name"]] = np.frombuffer(raw, dtype=_DTYPES[spec["dtype"]]).reshape(spec["shape"])
    return header, arrays
