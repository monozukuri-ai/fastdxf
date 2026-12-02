"""Compare public readfile, edit/save, and official reload for each DXF in a corpus."""

import argparse
import json
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

import ezdxf
import fastdxf
from ezdxf.document import Drawing
from ezdxf.filemanagement import dxf_file_info
from ezdxf.lldxf.validator import binary_dxf_info, is_binary_dxf_file
from wheel_benchmark import file_sha256


def drawing_state(doc):
    def layout_state(layout):
        return layout.name, [
            (
                entity.dxftype(),
                entity.dxf.handle,
                doc.entitydb.get(entity.dxf.handle) is entity,
            )
            for entity in layout
        ]

    return (
        type(doc),
        doc.encoding,
        doc.filename,
        doc.loaded_dxfversion,
        doc.dxfversion,
        [layout_state(layout) for layout in doc.layouts],
        [layout_state(block) for block in doc.blocks],
        [
            (key, entity.dxftype(), entity.dxf.get("owner"))
            for key, entity in doc.entitydb.items()
        ],
        [(layer.dxf.name, layer.dxf.handle) for layer in doc.layers],
    )


def result_or_error(operation, *args):
    try:
        return operation(*args), None
    except Exception as error:  # noqa: BLE001 - all reader/writer exceptions are compared
        return None, (type(error), error.args, getattr(error, "filename", None))


def edit_and_save(doc, dest):
    line = doc.modelspace().query("LINE").first
    if line is None:
        line = doc.modelspace().add_line((2, 3, 4), (5, 6, 7))
    line.dxf.end += (1.25, 2.5, 3.75)
    dest.unlink(missing_ok=True)
    _, error = result_or_error(doc.saveas, dest)
    if error:
        return file_sha256(dest) if dest.exists() else None, error
    loaded = ezdxf.readfile(dest)
    if loaded.modelspace().query("LINE").first.dxf.end != line.dxf.end:
        raise ValueError("official reload lost the edit")
    return file_sha256(dest), None


def compare(path, dest):
    official, original_error = result_or_error(ezdxf.readfile, path)
    with (
        patch.object(fastdxf, "_upstream_readfile", wraps=ezdxf.readfile) as upstream,
        patch.object(
            fastdxf._native, "_parse_tags", wraps=fastdxf._native._parse_tags
        ) as native,
    ):
        candidate, error = result_or_error(fastdxf.readfile, path)
    if original_error != error:
        raise ValueError(f"read exceptions differ: {original_error!r}, {error!r}")
    if upstream.call_count == 1:
        route = "upstream"
    elif native.call_count == 1:
        route = "rust"
    elif error:
        route = "format_probe"
    else:
        raise ValueError("could not identify the reader")
    if error:
        info, _ = (
            result_or_error(binary_dxf_info, path.read_bytes())
            if is_binary_dxf_file(path)
            else result_or_error(dxf_file_info, path)
        )
        return info.version if info else "unknown", route + "_same_exception"
    if type(candidate) is not Drawing or drawing_state(official) != drawing_state(
        candidate
    ):
        raise ValueError("document state differs before editing")
    # Use the same destination for both writes so even filename metadata agrees.
    saved = edit_and_save(official, dest)
    if saved != edit_and_save(candidate, dest):
        raise ValueError("edited files or save exceptions differ")
    outcome = "_same_save_exception" if saved[1] else "_roundtrip"
    return official.loaded_dxfversion, route + outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "inputs",
        nargs="+",
        type=Path,
        help="DXF files or directories to scan recursively",
    )
    args = parser.parse_args()
    paths = []
    for path in args.inputs:
        if path.is_dir():
            paths.extend(
                sorted(
                    p
                    for p in path.rglob("*")
                    if p.is_file() and p.suffix.lower() == ".dxf"
                )
            )
        else:
            paths.append(path)
    if not paths:
        parser.error("no DXF inputs")
    ezdxf.options.write_fixed_meta_data_for_testing = True
    counts = defaultdict(Counter)
    with tempfile.TemporaryDirectory() as directory:
        for path in paths:
            try:
                version, outcome = compare(path, Path(directory) / "edited.dxf")
            except Exception as error:
                raise RuntimeError(f"{path}: {error}") from error
            counts[version][outcome] += 1
    print(json.dumps(dict(counts), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
