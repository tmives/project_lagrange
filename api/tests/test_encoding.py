import json

import numpy as np
import pytest

from fluxlab_api.encoding import MAGIC, decode_frame, encode_frame, layout


def _frame():
    rng = np.random.default_rng(0)
    arrays = [
        ("B_T", rng.normal(size=(5, 7, 3)).astype(np.float32)),
        ("mask", rng.integers(0, 4, size=(5, 7)).astype(np.uint8)),  # 35 bytes: forces padding
        ("B_mag_T", rng.normal(size=(5, 7)).astype(np.float32)),
    ]
    header = {"kind": "test", "note": "µT ≠ mT", "arrays": layout(arrays)}
    return header, arrays, encode_frame(header, arrays)


def test_round_trip():
    header, arrays, frame = _frame()
    decoded_header, decoded = decode_frame(frame)
    assert decoded_header == header
    for name, a in arrays:
        np.testing.assert_array_equal(decoded[name], a)
        assert decoded[name].dtype == a.dtype


def test_payload_and_every_array_start_on_8_byte_boundaries():
    """So a browser can create Float32Array views on the buffer without copying."""
    header, _, frame = _frame()
    assert frame[:4] == MAGIC
    head_len = int.from_bytes(frame[4:8], "little")
    assert (8 + head_len) % 8 == 0
    assert json.loads(frame[8:8 + head_len]) == header
    assert all(spec["offset"] % 8 == 0 for spec in header["arrays"])
    assert [spec["offset"] for spec in header["arrays"]] == [0, 424, 464]
    assert len(frame) % 8 == 0


def test_rejects_other_dtypes_non_finite_headers_and_bad_magic():
    with pytest.raises(ValueError, match="dtype"):
        layout([("x", np.zeros(3))])
    with pytest.raises(ValueError):
        encode_frame({"x": float("nan"), "arrays": []}, [])
    with pytest.raises(ValueError, match="not a FluxLab frame"):
        decode_frame(b"nope" + bytes(12))
