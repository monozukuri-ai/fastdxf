from unittest.mock import Mock

import ezdxf
import fastdxf
import pytest
from ezdxf.document import Drawing


@pytest.fixture
def fallback(monkeypatch):
    saved = Mock(wraps=ezdxf.readfile)
    monkeypatch.setattr(fastdxf, "_upstream_readfile", saved)
    return saved


@pytest.mark.parametrize("errors", ["strict", "ignore", "surrogateescape"])
def test_encoding_and_errors(tmp_path, fallback, errors):
    path = tmp_path / "文字.dxf"
    doc = ezdxf.new("R12")
    doc.modelspace().add_text("PLACEHOLDER")
    doc.saveas(path)
    data = path.read_bytes().replace(b"PLACEHOLDER", "線".encode("cp932") + b"\x81")
    path.write_bytes(data)
    if errors == "strict":
        with pytest.raises(UnicodeDecodeError) as expected:
            ezdxf.readfile(path, "cp932", errors)
        with pytest.raises(UnicodeDecodeError) as actual:
            fastdxf.readfile(filename=path, encoding="cp932", errors=errors)
        assert actual.value.args == expected.value.args
        fallback.assert_called_once_with(path, "cp932", errors)
    else:
        expected = ezdxf.readfile(path, "cp932", errors)
        actual = fastdxf.readfile(filename=path, encoding="cp932", errors=errors)
        assert actual.modelspace()[0].dxf.text == expected.modelspace()[0].dxf.text
        assert actual.encoding == expected.encoding == "cp932"
        assert actual.filename == expected.filename == str(path)
        fallback.assert_not_called()


def test_layouts_handles_and_linked_entities(tmp_path, fallback):
    path, out = tmp_path / "parts.dxf", tmp_path / "edited.dxf"
    doc = ezdxf.new("R2013")
    doc.blocks.new("PART").add_attdef("NAME", (0, 1))
    msp = doc.modelspace()
    insert = msp.add_blockref("PART", (1, 2))
    insert.add_auto_attribs({"NAME": "部品"})
    poly = msp.add_polyline3d([(1, 2, 3), (4, 5, 6)])
    paper = doc.layouts.new("Sheet B")
    paper.add_circle((7, 8), 9)
    doc.saveas(path)

    def snapshot(doc):
        def space(layout):
            return layout.name, [
                (type(e), e.dxf.handle, e.dxf.owner, doc.entitydb[e.dxf.handle] is e)
                for e in layout
            ]

        return (
            [space(layout) for layout in doc.layouts],
            [space(block) for block in doc.blocks],
            [(e.dxf.name, e.dxf.handle, e.dxf.owner) for e in doc.layers],
            [(h, type(e), e.dxf.owner) for h, e in doc.entitydb.items()],
        )

    expected = ezdxf.readfile(path, "utf-8")
    actual = fastdxf.readfile(str(path), "utf-8")
    fallback.assert_not_called()
    assert type(actual) is Drawing
    assert actual.encoding == expected.encoding
    assert actual.loaded_dxfversion == expected.loaded_dxfversion == "AC1027"
    assert actual.dxfversion == expected.dxfversion
    assert snapshot(actual) == snapshot(expected)
    attrib = actual.entitydb[insert.dxf.handle].attribs[0]
    assert actual.entitydb[attrib.dxf.handle] is attrib and attrib.dxf.text == "部品"
    vertices = actual.entitydb[poly.dxf.handle].vertices
    assert all(actual.entitydb[v.dxf.handle] is v for v in vertices)
    vertices[0].dxf.location = (8, 9, 10)
    actual.saveas(out)
    check = ezdxf.readfile(out)
    assert list(check.entitydb[poly.dxf.handle].points()) == [(8, 9, 10), (4, 5, 6)]
    assert check.layouts.get("Sheet B")[0].dxf.radius == 9


@pytest.mark.parametrize(
    "variant",
    ["binary", "R2004", "codec", "handler", "new_ezdxf", "late_header", "duplicate"],
)
def test_saved_upstream_reader(tmp_path, monkeypatch, fallback, variant):
    path = tmp_path / "委譲.dxf"
    doc = ezdxf.new("R2004" if variant in ("R2004", "late_header") else "R2018")
    doc.modelspace().add_line((1, 2), (3, 4))
    doc.saveas(path, fmt="bin" if variant == "binary" else "asc")
    if variant in ("late_header", "duplicate"):
        text = path.read_text(encoding="utf-8")
        pos = 0 if variant == "late_header" else text.rindex("  0\nEOF")
        section = "  0\nSECTION\n  2\nOTHER\n  0\nENDSEC\n"
        path.write_text(
            text[:pos] + section * (1 if pos == 0 else 2) + text[pos:], encoding="utf-8"
        )
    encoding = "latin1" if variant == "codec" else None
    errors = "replace" if variant == "handler" else "surrogateescape"
    expected = ezdxf.readfile(path, encoding, errors)
    if variant == "new_ezdxf":
        monkeypatch.setattr(ezdxf, "__version__", "1.5.0")
    monkeypatch.setattr(ezdxf, "readfile", fastdxf.readfile)
    actual = fastdxf.readfile(path, encoding, errors)
    fallback.assert_called_once_with(path, encoding, errors)
    assert actual.filename == expected.filename
    assert actual.encoding == expected.encoding
    assert actual.dxfversion == expected.dxfversion
    assert actual.modelspace()[0].dxf.end == expected.modelspace()[0].dxf.end


@pytest.mark.parametrize(
    "bad",
    [
        None,
        b"not dxf",
        b" 10\nnope\n 20\n2\n",
        b" 10\n1\n 40\n2\n",
        b"310\nxy\n",
        b"missing-eof",
    ],
)
def test_exception_parity(tmp_path, bad):
    path = tmp_path / "異常.dxf"
    if bad == b"missing-eof":
        path.write_bytes(b"0\nSECTION\n2\nENTITIES\n0\nENDSEC\n")
    elif bad is not None:
        path.write_bytes(
            b"0\nSECTION\n2\nENTITIES\n0\nLINE\n" + bad + b"0\nENDSEC\n0\nEOF\n"
        )
    with pytest.raises(Exception) as expected:
        ezdxf.readfile(path)
    with pytest.raises(type(expected.value)) as actual:
        fastdxf.readfile(path)
    assert type(actual.value) is type(expected.value)
    assert actual.value.args == expected.value.args
    assert getattr(actual.value, "filename", None) == getattr(
        expected.value, "filename", None
    )


def test_internal_failures_propagate(tmp_path, fallback, monkeypatch):
    path = tmp_path / "valid.dxf"
    ezdxf.new().saveas(path)
    monkeypatch.setattr(
        fastdxf._native, "_parse_tags", Mock(side_effect=RuntimeError("internal"))
    )
    with pytest.raises(RuntimeError, match="internal"):
        fastdxf.readfile(path)
    fallback.assert_not_called()


def test_opaque_entity_and_thumbnail(tmp_path, fallback):
    from dxf_helpers import records, write_records

    doc = ezdxf.new("R2013")
    line = doc.modelspace().add_line((1, 2), (3, 4))
    data = records(doc)
    i = next(i for i, record in enumerate(data) if record[0] == (0, "LINE"))
    opaque = [
        (0, "VENDOR_ENTITY"),
        (5, "F00"),
        (330, line.dxf.owner),
        (100, "AcDbEntity"),
        (8, "0"),
        (100, "VendorSubclass"),
        (1, "  opaque  "),
        (310, "AB00FF"),
        (90, "17"),
    ]
    data.insert(i + 1, opaque)
    data[-1:-1] = [
        [(0, "SECTION"), (2, "THUMBNAILIMAGE"), (90, "1"), (310, "AB")],
        [(0, "ENDSEC")],
    ]
    path = tmp_path / "input.dxf"
    write_records(path, data)
    original = ezdxf.readfile(path)
    actual = fastdxf.readfile(path)
    fallback.assert_not_called()
    assert type(actual.entitydb["F00"]) is type(original.entitydb["F00"])
    for name, drawing in [("official", original), ("candidate", actual)]:
        drawing.modelspace().query("LINE").first.dxf.end = (4, 5, 6)
        dest = tmp_path / (name + ".dxf")
        drawing.saveas(dest)
        payload = dest.read_bytes()
        assert b"THUMBNAILIMAGE" not in payload
        restored = ezdxf.readfile(dest).entitydb["F00"]
        assert restored.xtags.subclasses == original.entitydb["F00"].xtags.subclasses


def test_headerless_r12_and_trailing_undecodable_bytes(tmp_path, fallback):
    from ezdxf.addons import r12writer

    path = tmp_path / "headerless.dxf"
    with r12writer(path) as writer:
        writer.add_line((0, 1), (2, 3))
    actual = fastdxf.readfile(path)
    fallback.assert_not_called()
    assert actual.loaded_dxfversion == "AC1009"
    with path.open("ab") as stream:
        stream.write(b" " * 16384 + b"\xff")
    expected = ezdxf.readfile(path, "utf-8", "strict")
    actual = fastdxf.readfile(path, "utf-8", "strict")
    fallback.assert_called_once_with(path, "utf-8", "strict")
    assert actual.modelspace()[0].dxf.end == expected.modelspace()[0].dxf.end
