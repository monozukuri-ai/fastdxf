"""ASCII document loading for the ezdxf 1.4.5 tag and section contracts."""

import ezdxf
from ezdxf.document import Drawing
from ezdxf.filemanagement import dxf_file_info
from ezdxf.lldxf.validator import is_binary_dxf_file, is_dxf_file
from ezdxf.tools.codepage import is_supported_encoding

from . import _native


def _source_bytes(path, encoding, errors):
    # Use the same universal newlines and decoder as upstream. Preserve
    # surrogate-escaped bytes across the Rust/Python boundary.
    with open(path, encoding=encoding, errors=errors) as stream:
        return stream.read().encode("utf-8", "surrogatepass")


def source_bytes(path):
    if ezdxf.__version__ != "1.4.5":
        raise NotImplementedError("the document prototype targets ezdxf 1.4.5")
    if is_binary_dxf_file(path):
        raise NotImplementedError("the document prototype requires ASCII DXF")
    return _source_bytes(path, dxf_file_info(path).encoding, "surrogateescape")


def try_readfile(path, encoding, errors):
    if is_binary_dxf_file(path) or not is_dxf_file(path):
        return None
    info = dxf_file_info(path)
    if info.version not in ("AC1009", "AC1021", "AC1024", "AC1027", "AC1032"):
        return None
    if type(errors) is not str or errors not in ("surrogateescape", "strict", "ignore"):
        return None
    if encoding is not None and type(encoding) is not str:
        return None
    store_encoding = encoding is not None and is_supported_encoding(encoding)
    if (
        encoding is not None
        and not store_encoding
        and encoding.lower().replace("_", "-") not in ("utf-8", "utf8", "ascii")
    ):
        return None
    try:
        data = _source_bytes(
            path, info.encoding if encoding is None else encoding, errors
        )
    except UnicodeDecodeError:
        # TextIO's incremental reader determines the upstream exception offsets
        # and can stop at EOF before a later undecodable block.
        return None
    try:
        buffer = _native._parse_tags(data)
    except NotImplementedError:
        return None
    sections = buffer.to_sections()
    if sections is None:
        return None
    del data, buffer
    # The upstream encoding probe stops early and assumes R12 without a
    # leading HEADER. A late or repeated $ACADVER can name another version.
    if header := sections.get("HEADER"):
        tags = header[0]
        for index, tag in enumerate(tags):
            if tag == (9, "$ACADVER") and (
                index + 1 == len(tags) or tags[index + 1] != (1, info.version)
            ):
                return None
    doc = Drawing()
    doc._load_section_dict(sections)
    doc.filename = path
    if store_encoding:
        doc.encoding = encoding
    return doc


def compiled_tags(path):
    return _native._parse_tags(source_bytes(path)).to_list()


def from_tags(path, tags):
    doc = Drawing.from_tags(tags)
    doc.filename = str(path)
    return doc


def readfile(path):
    return from_tags(path, compiled_tags(path))
