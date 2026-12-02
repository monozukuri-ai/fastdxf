import gzip
from io import StringIO
from pathlib import Path
from struct import pack

import ezdxf
import fastdxf
import pytest
from ezdxf.document import Drawing
from ezdxf.lldxf import types
from ezdxf.lldxf.tagger import ascii_tags_loader, tag_compiler
from fastdxf import _document, _native


def snapshot(tag):
    value = tag.value
    if isinstance(value, tuple):
        bits = pack(f"<{len(value)}d", *value)
    elif isinstance(value, float):
        bits = pack("<d", value)
    else:
        bits = value
    return type(tag), tag.code, type(value), bits


def test_all_group_codes_match_upstream():
    pairs = []
    for code in range(-2, 1074):
        if code in types.POINT_CODES:
            pairs.extend([(code, "-0"), (999, "comment"), (code + 10, "1.25e-3")])
            if code % 2:
                pairs.append((code + 20, "-5.75"))
        elif code in types.BINARY_DATA:
            pairs.append((code, "00aBfF"))
        elif code in types.TYPE_TABLE:
            pairs.append((code, "-2" if types.TYPE_TABLE[code] is int else "-0.0"))
        else:
            pairs.append((code, "  Abc あ \t"))
    pairs.extend(
        [
            (90, str(2**90 + 1)),
            (70, "-2.75"),
            (40, "１_２.５"),
            (10, "1_0"),
            (20, "-0"),
            (30, "３"),
            (310, ""),
            (1000, "\udc81"),
            (0, "EOF"),
        ]
    )
    raw = "".join(f"{code}\n{value}\n" for code, value in pairs) + "not a group\n"
    expected = tag_compiler(ascii_tags_loader(StringIO(raw)))
    buffer = _native._parse_tags(raw.encode("utf-8", "surrogatepass"))
    assert list(map(snapshot, buffer.to_list())) == list(map(snapshot, expected))


@pytest.mark.parametrize("version", ["R12", "R2007", "R2010", "R2013", "R2018"])
@pytest.mark.parametrize("reader", [_document.readfile, fastdxf.readfile])
def test_editable_document(reader, version, tmp_path, monkeypatch):
    path = tmp_path / "入力.dxf"
    out = tmp_path / "出力.dxf"
    doc = ezdxf.new(version)
    if version == "R12":
        doc.encoding = "cp932"
    doc.layers.add("加工")
    doc.appids.add("APP")
    line = doc.modelspace().add_line((1, 2), (3, 4, 5), dxfattribs={"layer": "加工"})
    line.set_xdata("APP", [(1000, "元の文字列"), (1004, b"\x00\xff")])
    doc.blocks.new("PART").add_circle((3, 4), 2.5)
    doc.modelspace().add_blockref("PART", (10, 20))
    doc.layout().add_line((6, 7), (8, 9))
    doc.saveas(path)
    # Include CR-only inputs to exercise universal newline decoding on all OSes.
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r"))
    monkeypatch.setattr(
        fastdxf, "_upstream_readfile", lambda *a: pytest.fail("unexpected fallback")
    )
    loaded = reader(path)
    assert type(loaded) is Drawing and loaded.filename == str(path)
    entity = loaded.modelspace().query("LINE").first
    assert entity.dxf.layer == "加工"
    entity.dxf.end = (4, 5, 6)
    loaded.saveas(out)
    check = ezdxf.readfile(out)
    modified = check.modelspace().query("LINE").first
    assert modified.dxf.end == (4, 5, 6)
    assert list(modified.get_xdata("APP")) == list(line.get_xdata("APP"))
    assert check.blocks["PART"].query("CIRCLE").first.dxf.radius == 2.5
    assert check.layout().query("LINE").first.dxf.end == (8, 9, 0)


@pytest.mark.parametrize("name", ["wipeout_door", "wipeout_random"])
def test_public_document_tags(name, tmp_path, monkeypatch):
    path = tmp_path / "drawing.dxf"
    fixture = Path(__file__).with_name("data") / f"{name}.dxf.gz"
    path.write_bytes(gzip.decompress(fixture.read_bytes()))
    with path.open(encoding="utf-8", errors="surrogateescape") as stream:
        expected = tag_compiler(ascii_tags_loader(stream))
        assert list(map(snapshot, _document.compiled_tags(path))) == list(
            map(snapshot, expected)
        )
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "benchmarks"))
    from check_readfile_corpus import compare

    monkeypatch.setattr(ezdxf.options, "write_fixed_meta_data_for_testing", True)
    _, outcome = compare(path, tmp_path / "edited.dxf")
    assert outcome == "rust_roundtrip"


def test_prototype_declines_binary_and_other_ezdxf_versions(tmp_path, monkeypatch):
    path = tmp_path / "binary.dxf"
    ezdxf.new().saveas(path, fmt="bin")
    with pytest.raises(NotImplementedError, match="ASCII"):
        _document.readfile(path)
    monkeypatch.setattr(ezdxf, "__version__", "other")
    with pytest.raises(NotImplementedError, match="1.4.5"):
        _document.readfile(path)


@pytest.mark.parametrize("reader", [_document.readfile, fastdxf.readfile])
def test_unmanaged_section_and_extension_dictionary_survive_edit(reader, tmp_path):
    path, out = tmp_path / "in.dxf", tmp_path / "out.dxf"
    doc = ezdxf.new("R2010")
    line = doc.modelspace().add_line((0, 0), (2, 3))
    record = line.new_extension_dict().add_xrecord("PAYLOAD")
    record.reset([(1, "  keep spaces  "), (310, b"\x00\xab\xff")])
    doc.saveas(path)
    source = path.read_text(encoding="utf-8")
    head, eof = source.rsplit("  0\nEOF", 1)
    section = "  0\nSECTION\n  2\nVENDOR\n  0\nEXTRA\n  1\nopaque\n  0\nENDSEC\n"
    path.write_text(head + section + "  0\nEOF" + eof, encoding="utf-8")
    loaded = reader(path)
    loaded.modelspace().query("LINE").first.dxf.end = (8, 9, 10)
    loaded.saveas(out)
    assert section in out.read_text(encoding="utf-8")
    entity = ezdxf.readfile(out).modelspace().query("LINE").first
    assert entity.dxf.end == (8, 9, 10)
    assert list(entity.get_extension_dict()["PAYLOAD"].tags) == list(record.tags)
