import gc
import gzip
from hashlib import sha256
from pathlib import Path

import ezdxf
import fastdxf
import numpy as np
import pytest
from dxf_helpers import check_native, records, reference, write_records
from fastdxf import _native


@pytest.mark.parametrize("version", ["R12", "R2007", "R2010", "R2013", "R2018"])
@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["LF", "CRLF"])
def test_ascii_versions_and_encodings(tmp_path, version, newline):
    doc = ezdxf.new(version)
    encoding = "cp932" if version == "R12" else "utf-8"
    if version == "R12":
        doc.encoding = encoding
    doc.layers.add("加工線").off()
    model = doc.modelspace()
    model.add_line(
        (3, -2, 1), (-6, 5, 4), dxfattribs={"layer": "加工線", "extrusion": (0, 1, 0)}
    )
    model.add_circle((5, 6), 2)
    model.add_line((1, 0), (1, 0))
    model.add_line((3, -2, 1), (-6, 5, 4))
    path = tmp_path / "加工図面.dxf"
    write_records(path, records(doc), newline=newline, encoding=encoding)
    assert "加工線".encode(encoding) in path.read_bytes()
    check_native(
        path,
        [[(3, -2, 1), (-6, 5, 4)], [(1, 0, 0), (1, 0, 0)], [(3, -2, 1), (-6, 5, 4)]],
    )


def test_literal_coordinates_and_omitted_z(tmp_path):
    path = tmp_path / "literals.dxf"
    path.write_bytes(
        b"0\nSECTION\n2\nENTITIES\n0\nLINE\n10\n-0e0\n999\ncomment\n20\n1.0000000000000002\n"
        b"11\n+3.125E-2\n21\n-1E12\n31\n-0.000\n0\nENDSEC\n0\nEOF\n"
    )
    check_native(path, [[(-0.0, np.nextafter(1.0, 2.0), 0.0), (0.03125, -1e12, -0.0)]])


def test_no_direct_lines(tmp_path):
    path = tmp_path / "nested.dxf"
    doc = ezdxf.new("R2010")
    part = doc.blocks.new("PART")
    part.add_line((1, 1), (2, 2))
    assembly = doc.blocks.new("ASSEMBLY")
    assembly.add_blockref("PART", (1, 2))
    doc.modelspace().add_blockref("ASSEMBLY", (10, 20))
    doc.modelspace().add_circle((0, 0), 2)
    doc.layout().add_line((3, 3), (4, 4))
    doc.layouts.new("Sheet 2").add_line((5, 5), (6, 6))
    doc.saveas(path)
    check_native(path, [])


def test_unknown_owner_uses_paperspace_flag(tmp_path):
    doc = ezdxf.new("R2010")
    model = doc.modelspace()
    flags = {}
    for i, flag in enumerate([None, "1", "0"]):
        line = model.add_line((i, 0), (i, 1))
        flags[line.dxf.handle] = flag
    data = records(doc)
    for record in data:
        if record[0] == (0, "LINE"):
            handle = next(v for c, v in record if c == 5)
            record[record.index((330, model.block_record_handle))] = (330, "DEADBEEF")
            if flags[handle] is not None:
                record.insert(record.index((8, "0")), (67, flags[handle]))
    path = tmp_path / "unknown-owner.dxf"
    write_records(path, data)
    check_native(path, [[(0, 0, 0), (0, 1, 0)], [(2, 0, 0), (2, 1, 0)]])


@pytest.mark.parametrize(
    ("body", "ending"),
    [
        (b"10\ninvalid\n20\n2\n", b"0\nENDSEC\n0\nEOF\n"),
        (b"10\n1\n102\n{APP\n330\nF0\n102\n}\n20\n2\n", b"0\nENDSEC\n0\nEOF\n"),
        (b"10\n1\n20\n", b""),
        (b"10\n1\n20\n2\n", b"0\nEOF\n"),
        (b"10\n1\n20\n2\n", b"0\nENDSEC\n"),
    ],
    ids=[
        "invalid-number",
        "interrupted-point",
        "truncated-pair",
        "missing-endsec",
        "missing-eof",
    ],
)
def test_structure_error_matches_ezdxf(tmp_path, body, ending):
    path = tmp_path / "malformed.dxf"
    path.write_bytes(b"0\nSECTION\n2\nENTITIES\n0\nLINE\n" + body + ending)
    with pytest.raises(ezdxf.DXFStructureError) as expected:
        reference(path)
    assert _native.try_read_lines(path) is None
    with pytest.raises(type(expected.value)) as actual:
        fastdxf.read_lines(path)
    assert actual.value.args == expected.value.args


def test_missing_file_preserves_os_error(tmp_path):
    path = tmp_path / "見つからない.dxf"
    with pytest.raises(FileNotFoundError) as expected:
        ezdxf.readfile(path)
    with pytest.raises(FileNotFoundError) as actual:
        fastdxf.read_lines(path)
    assert actual.value.errno == expected.value.errno
    assert actual.value.filename == expected.value.filename


def test_r12_table_with_subclass_marker_uses_ezdxf(tmp_path):
    data = records(ezdxf.new("R12"))
    viewport = next(record for record in data if record[0] == (0, "VPORT"))
    viewport.insert(viewport.index((2, "*Active")), (100, "AcDbSymbolTableRecord"))
    path = tmp_path / "hybrid-r12.dxf"
    write_records(path, data)
    with pytest.raises(ezdxf.DXFTypeError) as expected:
        reference(path)
    assert _native.try_read_lines(path) is None
    with pytest.raises(type(expected.value)) as actual:
        fastdxf.read_lines(path)
    assert actual.value.args == expected.value.args


@pytest.mark.parametrize(
    ("version", "fmt"), [("R2010", "asc"), ("R2004", "asc"), ("R2010", "bin")]
)
def test_array_and_view_lifetime(tmp_path, version, fmt):
    path = tmp_path / "lifetime.dxf"
    doc = ezdxf.new(version)
    line = doc.modelspace().add_line((-0.0, 2, 3), (4, 5, 6))
    doc.saveas(path, fmt=fmt)
    expected = reference(path)
    result = fastdxf.read_lines(path)
    starts = result[:, 0, :]
    assert result.dtype == np.float64 and result.flags.c_contiguous
    assert not result.flags.writeable and not starts.flags.writeable
    with pytest.raises(ValueError):
        result[0, 0, 0] = 9

    line.dxf.start = (9, 8, 7)
    doc.saveas(path, fmt=fmt)
    np.testing.assert_array_equal(fastdxf.read_lines(path)[0, 0], [9, 8, 7])
    path.unlink()
    np.testing.assert_array_equal(result.view("u8"), expected.view("u8"))
    del result
    gc.collect()
    np.testing.assert_array_equal(starts.view("u8"), expected[:, 0, :].view("u8"))


@pytest.mark.parametrize(
    ("name", "input_hash", "count", "array_hash"),
    [
        (
            "wipeout_random.dxf",
            "672a9bcdf4d2f7caa5229e3b89f38dd741fb97237616b8027623833e2c9f2f21",
            30,
            "b30038d8be8104e4129d9934528e191f1de0ff76c4f07f01ec0ef39c4c93ae12",
        ),
        (
            "wipeout_door.dxf",
            "26794284e4e52db626b889fbbaf847fabb3c6ac85603096af244d7b6d95448bb",
            136,
            "0f61f90bd91fc70646b6c4cc80d6f311a4ec10a90bffc33252423af0c08fd2fa",
        ),
    ],
    ids=["R2013", "R2018"],
)
def test_public_drawings(tmp_path, name, input_hash, count, array_hash):
    path = tmp_path / name
    data = gzip.decompress(
        (Path(__file__).with_name("data") / (name + ".gz")).read_bytes()
    )
    assert sha256(data).hexdigest() == input_hash
    path.write_bytes(data)
    expected = check_native(path)
    assert expected.shape == (count, 2, 3)
    assert (
        sha256(expected.astype("<f8", copy=False).tobytes()).hexdigest() == array_hash
    )
