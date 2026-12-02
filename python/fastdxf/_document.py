"""Private ASCII document prototype targeting the ezdxf 1.4.5 tag compiler."""

import ezdxf
from ezdxf.document import Drawing
from ezdxf.filemanagement import dxf_file_info
from ezdxf.lldxf.validator import is_binary_dxf_file

from . import _native


def source_bytes(path):
    if ezdxf.__version__ != "1.4.5":
        raise NotImplementedError("the document prototype targets ezdxf 1.4.5")
    if is_binary_dxf_file(path):
        raise NotImplementedError("the document prototype requires ASCII DXF")
    encoding = dxf_file_info(path).encoding
    # TextIO handles code pages and universal newlines just as upstream does.
    # Preserve surrogate-escaped bytes through the Rust/Python boundary.
    with open(path, encoding=encoding, errors="surrogateescape") as stream:
        return stream.read().encode("utf-8", "surrogatepass")


def compiled_tags(path):
    return _native._parse_tags(source_bytes(path)).to_list()


def from_tags(path, tags):
    doc = Drawing.from_tags(tags)
    doc.filename = str(path)
    return doc


def readfile(path):
    return from_tags(path, compiled_tags(path))
