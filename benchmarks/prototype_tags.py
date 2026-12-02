"""Untimed correctness and separate stage measurements for the private reader."""

from itertools import zip_longest
from struct import pack
from time import perf_counter_ns

from ezdxf.document import Drawing
from ezdxf.filemanagement import dxf_file_info
from ezdxf.lldxf.tagger import ascii_tags_loader, tag_compiler
from fastdxf import _document, _native
from wheel_benchmark import process_memory


def verify_tags(path):
    actual = _document.compiled_tags(path)
    with open(
        path, encoding=dxf_file_info(path).encoding, errors="surrogateescape"
    ) as stream:
        expected = tag_compiler(ascii_tags_loader(stream))
        for i, (a, b) in enumerate(zip_longest(actual, expected)):
            if a is None or b is None or type(a) is not type(b) or a.code != b.code:
                raise ValueError(f"{path.name}: tag {i} class, code or count differs")
            v, w = a.value, b.value
            if type(v) is not type(w):
                raise ValueError(f"{path.name}: tag {i} value type differs")
            if isinstance(w, float):
                equal = pack("<d", v) == pack("<d", w)
            elif isinstance(w, tuple):
                equal = len(v) == len(w) and pack(f"<{len(v)}d", *v) == pack(
                    f"<{len(w)}d", *w
                )
            else:
                equal = v == w
            if not equal:
                raise ValueError(f"{path.name}: tag {i} (group {b.code}) differs")
    return len(actual)


def probe(path):
    stages = {}
    memory = {}

    def measure(name, fn, *args):
        start = perf_counter_ns()
        value = fn(*args)
        stages[name] = (perf_counter_ns() - start) / 1e6
        rss, peak = process_memory()
        memory[name] = {"rss_bytes": rss, "peak_bytes": peak}
        return value

    rss, _ = process_memory()
    data = measure("read_decode_text", _document.source_bytes, path)
    buffer = measure("rust_parse", _native._parse_tags, data)
    del data
    tags = measure("python_tags", buffer.to_list)
    del buffer
    doc = measure("drawing", _document.from_tags, path, tags)
    if type(doc) is not Drawing:
        raise ValueError("the prototype must return an ezdxf Drawing")
    return {
        "route": "rust_compiled_tags",
        "stage_ms": stages,
        "stage_memory": memory,
        "rss_before_read_bytes": rss,
        "peak_after_read_bytes": memory["drawing"]["peak_bytes"],
    }
