from io import StringIO

import ezdxf
import fastdxf
import numpy as np
from fastdxf import _native


def reference(path):
    lines = ezdxf.readfile(path).modelspace().query("LINE")
    return np.array([(e.dxf.start, e.dxf.end) for e in lines], dtype="f8").reshape(
        -1, 2, 3
    )


def check_native(path, expected=None):
    oracle = reference(path)
    if expected is not None:
        expected = np.asarray(expected, dtype="f8").reshape(-1, 2, 3)
        np.testing.assert_array_equal(oracle.view("u8"), expected.view("u8"))
    for result in (_native.try_read_lines(path), fastdxf.read_lines(path)):
        assert result is not None
        assert result.dtype == np.float64
        assert result.flags.c_contiguous and not result.flags.writeable
        np.testing.assert_array_equal(result.view("u8"), oracle.view("u8"))
    return oracle


def records(doc):
    stream = StringIO()
    doc.write(stream)
    rows = iter(stream.getvalue().splitlines())
    result = []
    for code, value in zip(rows, rows, strict=True):
        if int(code) == 0:
            result.append([])
        result[-1].append((int(code), value))
    return result


def write_records(path, data, *, newline="\r\n", encoding="utf-8"):
    path.write_bytes(
        "".join(f"{c}{newline}{v}{newline}" for r in data for c, v in r).encode(
            encoding
        )
    )
