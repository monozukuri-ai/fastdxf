"""Compatibility checks against the public ezdxf API, run on an installed wheel."""

from io import StringIO

import ezdxf
import fastdxf
import numpy as np
import pytest
from ezdxf.addons import r12writer
from ezdxf.document import Drawing
from fastdxf import _native


def reference(path):
    lines = ezdxf.readfile(path).modelspace().query("LINE")
    return np.array([(e.dxf.start, e.dxf.end) for e in lines], dtype="f8").reshape(
        -1, 2, 3
    )


def check_native(path, expected):
    expected = np.asarray(expected, dtype="f8").reshape(-1, 2, 3)
    oracle = reference(path)
    np.testing.assert_array_equal(oracle.view("u8"), expected.view("u8"))
    for result in (_native.try_read_lines(path), fastdxf.read_lines(path)):
        assert result is not None
        assert result.dtype == np.float64
        assert result.flags.c_contiguous and not result.flags.writeable
        np.testing.assert_array_equal(result.view("u8"), oracle.view("u8"))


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


def write_records(path, data):
    path.write_bytes(
        "".join(f"{c}\r\n{v}\r\n" for r in data for c, v in r).encode("utf-8")
    )


def test_readfile_and_new_preserve_document_behavior(tmp_path):
    from ezdxf import recover as upstream_recover
    from fastdxf import recover

    path = tmp_path / "図面.dxf"
    assert recover is upstream_recover
    assert fastdxf.read is ezdxf.read
    assert fastdxf.new is ezdxf.new
    assert fastdxf.readfile is ezdxf.readfile
    assert fastdxf.DXFStructureError is ezdxf.DXFStructureError
    drawing = fastdxf.new("R2010")
    line = drawing.modelspace().add_line((1, 2), (3, 4))
    line.set_xdata("APP1", [(1000, "payload")])
    drawing.appids.new("APP1")
    drawing.saveas(path)
    loaded = fastdxf.readfile(path, encoding="utf-8", errors="strict")
    assert isinstance(loaded, Drawing)
    loaded.modelspace().query("LINE").first.dxf.end = (4, 5, 6)
    loaded.saveas(path)
    entity = ezdxf.readfile(path).modelspace().query("LINE").first
    assert entity.dxf.end == (4, 5, 6)
    assert entity.get_xdata("APP1")[0].value == "payload"


def test_native_headerless_r12(tmp_path):
    path = tmp_path / "r12.dxf"
    with r12writer(path) as stream:
        stream.add_line((-0.0, 1.25), (3, 4, -5))
        stream.add_circle((0, 0), 3)
    check_native(path, [[(-0.0, 1.25, 0), (3, 4, -5)]])


def test_paperspace_owner_overrides_flag(tmp_path):
    path = tmp_path / "owners.dxf"
    doc = ezdxf.new("R2010")
    model = doc.modelspace().add_line((0, 1), (1, 2))
    paper = doc.layout().add_line((0, 5), (5, 5))
    doc.blocks.new("PART").add_line((0, 9), (9, 9))
    data = records(doc)
    for record in data:
        if record[0] != (0, "LINE"):
            continue
        if (5, paper.dxf.handle) in record:
            record.remove((67, "1"))
            i = record.index((330, paper.dxf.owner))
            record[i:i] = [(102, "{ACAD_REACTORS"), (330, model.dxf.owner), (102, "}")]
        if (5, model.dxf.handle) in record:
            record.insert(record.index((8, "0")), (67, "1"))
    write_records(path, data)
    check_native(path, [[(0, 1, 0), (1, 2, 0)]])


def test_lines_in_model_block_precede_entities(tmp_path):
    doc = ezdxf.new("R2010")
    model = doc.modelspace()
    model.add_line((1, 1), (2, 2))
    moved = doc.blocks.new("PART").add_line((9, 9), (10, 10))
    data = records(doc)
    line = next(r for r in data if r[0] == (0, "LINE") and (5, moved.dxf.handle) in r)
    data.remove(line)
    line[line.index((330, moved.dxf.owner))] = (330, model.block_record_handle)
    block = next(
        i
        for i, r in enumerate(data)
        if r[0] == (0, "BLOCK") and (2, "*Model_Space") in r
    )
    data.insert(block + 1, line)
    path = tmp_path / "block-order.dxf"
    write_records(path, data)
    check_native(path, [[(9, 9, 0), (10, 10, 0)], [(1, 1, 0), (2, 2, 0)]])


@pytest.mark.parametrize(("version", "fmt"), [("R2010", "bin"), ("R2004", "asc")])
def test_upstream_fallback(tmp_path, version, fmt):
    path = tmp_path / "fallback.dxf"
    doc = ezdxf.new(version)
    doc.modelspace().add_line((1, 7), (3, 4))
    doc.saveas(path, fmt=fmt)
    assert _native.try_read_lines(path) is None
    result = fastdxf.read_lines(path)
    np.testing.assert_array_equal(result, reference(path))
    assert result.flags.c_contiguous and not result.flags.writeable


def test_empty_and_exceptions(tmp_path):
    path = tmp_path / "empty.dxf"
    with pytest.raises(FileNotFoundError):
        fastdxf.read_lines(path)
    ezdxf.new("R2010").saveas(path)
    check_native(path, [])
    path.write_text(
        "0\nSECTION\n2\nENTITIES\n0\nLINE\n10\n1\n11\n2\n0\nENDSEC\n0\nEOF\n"
    )
    with pytest.raises(ezdxf.DXFStructureError):
        fastdxf.read_lines(path)


@pytest.mark.parametrize("case", ["orphan_block_record", "empty_handle"])
def test_ambiguous_structure_uses_upstream_errors(tmp_path, case):
    path = tmp_path / "structural-error.dxf"
    doc = ezdxf.new("R2010")
    line = doc.modelspace().add_line((0, 0), (1, 1))
    data = records(doc)
    if case == "orphan_block_record":
        head = next(
            r for r in data if r[0] == (0, "TABLE") and (2, "BLOCK_RECORD") in r
        )
        data.remove(head)
    else:
        record = next(r for r in data if r[0] == (0, "LINE"))
        record[record.index((5, line.dxf.handle))] = (5, "")
    write_records(path, data)
    assert _native.try_read_lines(path) is None
    with pytest.raises((ezdxf.DXFError, ValueError)) as expected:
        ezdxf.readfile(path)
    with pytest.raises(type(expected.value)):
        fastdxf.read_lines(path)
