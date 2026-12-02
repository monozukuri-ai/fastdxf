"""Compare installed-wheel readfile and edit/save performance with official ezdxf."""

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from importlib.metadata import distribution, version
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from unittest.mock import patch
from urllib.parse import urlsplit

import ezdxf
from compare_lines import load_stage_timings
from ezdxf.acc import USE_C_EXT
from ezdxf.document import Drawing
from wheel_benchmark import file_sha256, process_memory

HERE = Path(__file__).resolve().parent


def mixed_document(path, groups=9216, binary=False):
    """Generate the same R2010 drawing with layers, blocks, paper space and XDATA."""
    fixed = ezdxf.options.write_fixed_meta_data_for_testing
    ezdxf.options.write_fixed_meta_data_for_testing = True
    try:
        doc = ezdxf.new("R2010")
        for layer in ("CUT", "HOLES", "PARTS"):
            doc.layers.add(layer)
        doc.appids.add("BENCHMARK")
        part = doc.blocks.new("PART")
        part.add_line((0, 0), (1, 2))
        part.add_arc((0, 0), 3, 30, 90)
        model = doc.modelspace()
        for i in range(groups):
            center = (i, i % 91)
            line = model.add_line(
                center, (i + 0.25, i % 73, 4.75), dxfattribs={"layer": "CUT"}
            )
            model.add_circle(center, 2.5, dxfattribs={"layer": "HOLES"})
            if i % 16 == 0:
                model.add_blockref("PART", center, dxfattribs={"layer": "PARTS"})
                line.set_xdata("BENCHMARK", [(1071, i)])
        doc.layout().add_line((10, 20), (30, 40))
        # ezdxf otherwise registers classes from an unordered set when saving.
        for kind in sorted(doc.entitydb.dxf_types_in_use()):
            doc.classes.add_class(kind)
        if binary:
            with path.open("wb") as stream:
                doc.write(stream, fmt="bin")
        else:
            with path.open("w", encoding="utf-8", newline="\n") as stream:
                doc.write(stream)
    finally:
        ezdxf.options.write_fixed_meta_data_for_testing = fixed


def probe(method, path):
    if method == "prototype":
        from prototype_tags import probe as profile_compiler

        return profile_compiler(path)
    # Run only in a fresh diagnostic process. Capture fallback even when the
    # candidate caches an alias to the upstream function at import time.
    upstream = ezdxf.filemanagement.readfile
    upstream_calls = 0

    def observed(*args, **kwargs):
        nonlocal upstream_calls
        upstream_calls += 1
        return upstream(*args, **kwargs)

    with (
        patch.object(ezdxf, "readfile", observed),
        patch.object(ezdxf.filemanagement, "readfile", observed),
        load_stage_timings() as stages,
        ExitStack() as probes,
    ):
        native_calls = 0
        if method == "fastdxf":
            import fastdxf as api

            if hasattr(api._native, "_parse_tags"):
                native_parse = api._native._parse_tags

                def observed_parse(data):
                    nonlocal native_calls
                    native_calls += 1
                    return native_parse(data)

                probes.enter_context(
                    patch.object(api._native, "_parse_tags", observed_parse)
                )
        else:
            api = ezdxf
        rss, _ = process_memory()
        doc = api.readfile(path)
        _, peak = process_memory()
    if type(doc) is not Drawing:
        raise ValueError(f"{method} did not return ezdxf.document.Drawing")
    route = "upstream" if upstream_calls else "unverified"
    if not upstream_calls and native_calls == 1:
        route = "rust_sections"
    return {
        "route": route,
        "upstream_readfile_calls": upstream_calls,
        "stage_ms": {name: seconds * 1000 for name, seconds in stages.items()},
        "rss_before_read_bytes": rss,
        "peak_after_read_bytes": peak,
    }


def verify_output(path, expected_digest, handle, end):
    digest = file_sha256(path)
    if expected_digest is not None and digest != expected_digest:
        raise ValueError(
            f"saved drawing differs from the ezdxf output ({digest} != {expected_digest})"
        )
    line = ezdxf.readfile(path).modelspace().query("LINE").first
    if line is None or line.dxf.handle != handle or line.dxf.end != end:
        raise ValueError("official ezdxf could not recover the expected edit")
    return digest


def measure(path, work, scripts, repeats):
    original = ezdxf.readfile(path).modelspace().query("LINE").first
    if original is None:
        raise ValueError(f"{path.name}: the edit workload requires a modelspace LINE")
    handle = original.dxf.handle
    end = original.dxf.end + (1.25, 2.5, 3.75)
    if end == original.dxf.end:
        raise ValueError(f"{path.name}: the edit would not change the endpoint")
    del original
    env = {
        **os.environ,
        "PYTHONHASHSEED": "0",
        "EZDXF_CONFIG_FILE": str(work / "ezdxf.ini"),
    }
    methods = {}
    for name in scripts:
        output = subprocess.check_output(
            [sys.executable, __file__, "--probe", name, path], env=env, cwd=work
        )
        methods[name] = {**json.loads(output), "trials_ms": []}

    expected_digest = None
    for trial in range(repeats + 1):
        order = scripts if trial % 2 == 0 else reversed(scripts)
        for name in order:
            with tempfile.TemporaryDirectory(dir=work) as directory:
                output = Path(directory) / "edited.dxf"
                start = perf_counter_ns()
                times = subprocess.check_output(
                    [sys.executable, scripts[name], path, output],
                    cwd=directory,
                    env=env,
                )
                elapsed = perf_counter_ns() - start
                read, edit, save = map(int, times.split())
                sample = {
                    "read": read / 1e6,
                    "query_edit": edit / 1e6,
                    "save": save / 1e6,
                    "process": elapsed / 1e6,
                }
                try:
                    expected_digest = verify_output(
                        output, expected_digest, handle, end
                    )
                except ValueError as error:
                    raise ValueError(
                        f"{path.name}, {name}, trial {trial}: {error}"
                    ) from error
                if trial == 0:
                    methods[name]["warmup_ms"] = sample
                else:
                    methods[name]["trials_ms"].append(sample)
    for stats in methods.values():
        samples = stats["trials_ms"]
        stats["median_ms"] = {
            stage: median(sample[stage] for sample in samples) for stage in samples[0]
        }
    candidate = next(name for name in scripts if name != "ezdxf")
    return {
        "file": path.name,
        "input_sha256": file_sha256(path),
        "input_bytes": path.stat().st_size,
        "saved_sha256": expected_digest,
        "methods": methods,
        "observed_ratio": {
            stage: methods["ezdxf"]["median_ms"][stage]
            / methods[candidate]["median_ms"][stage]
            for stage in ("read", "process")
        },
    }


def benchmark(paths, repeats, prototype=False):
    from fastdxf import _native

    dist = distribution("fastdxf")
    provenance = json.loads(dist.read_text("direct_url.json") or "{}")
    wheel_hash = None
    if urlsplit(provenance.get("url", "")).path.endswith(".whl"):
        wheel_hash = provenance["archive_info"].get("hashes", {}).get("sha256")
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        (work / "ezdxf.ini").write_text(
            "[core]\nWRITE_FIXED_META_DATA_FOR_TESTING = true\n"
        )
        source = (HERE / "edit_drawing.py").read_text()
        if source.count("import ezdxf\n") != 1:
            raise ValueError("expected exactly one ezdxf import in the workload")
        candidate = "prototype" if prototype else "fastdxf"
        candidate_import = (
            "from fastdxf import _document as ezdxf"
            if prototype
            else "import fastdxf as ezdxf"
        )
        scripts = {
            name: work / name / "edit_drawing.py" for name in ("ezdxf", candidate)
        }
        for name, script in scripts.items():
            script.parent.mkdir()
            text = (
                source
                if name == "ezdxf"
                else source.replace("import ezdxf\n", candidate_import + "\n")
            )
            script.write_text(text)
        public = work / "mixed_r2010.dxf"
        small = work / "small_r2010.dxf"
        binary = work / "binary_r2010.dxf"
        mixed_document(public)
        mixed_document(small, groups=1)
        drawings = [public, small]
        if not prototype:
            mixed_document(binary, groups=1, binary=True)
            drawings.append(binary)
        results = []
        for path in [*drawings, *paths]:
            result = measure(path, work, scripts, repeats)
            if prototype:
                from prototype_tags import verify_tags

                result["matching_compiled_tags"] = verify_tags(path)
            results.append(result)
        return {
            "environment": {
                "system": platform.system(),
                "machine": platform.machine(),
                "python": platform.python_version(),
                "ezdxf": ezdxf.__version__,
                "ezdxf_c_extensions": USE_C_EXT,
                "fastdxf": dist.version,
                "numpy": version("numpy"),
                "wheel_sha256": wheel_hash,
                "native_extension_sha256": file_sha256(Path(_native.__file__)),
            },
            "repeats": repeats,
            "drawings": results,
        }


if __name__ == "__main__":
    if sys.argv[1:2] == ["--probe"]:
        print(json.dumps(probe(sys.argv[2], sys.argv[3])))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument(
            "paths", type=Path, nargs="*", help="additional DXFs with a modelspace LINE"
        )
        parser.add_argument("--repeats", type=int, default=5)
        parser.add_argument(
            "--min-read-speedup",
            type=float,
            help="require the public Rust reader and this speedup on the mixed and additional drawings",
        )
        parser.add_argument(
            "--prototype",
            action="store_true",
            help="compare the private ASCII compiled-tag reader",
        )
        args = parser.parse_args()
        if args.repeats < 1:
            parser.error("--repeats must be positive")
        if args.min_read_speedup is not None and (
            args.prototype or not 0 < args.min_read_speedup < float("inf")
        ):
            parser.error(
                "--min-read-speedup requires a finite positive public-reader threshold"
            )
        report = benchmark(
            [p.absolute() for p in args.paths], args.repeats, args.prototype
        )
        print(json.dumps(report, indent=2))
        if args.min_read_speedup is not None:
            mixed, small, binary, *extra = report["drawings"]
            for drawing in (mixed, *extra):
                if (
                    drawing["methods"]["fastdxf"]["route"] != "rust_sections"
                    or drawing["observed_ratio"]["read"] < args.min_read_speedup
                ):
                    raise SystemExit(
                        f"{drawing['file']}: native read speedup below requirement"
                    )
            if (
                small["methods"]["fastdxf"]["route"] != "rust_sections"
                or binary["methods"]["fastdxf"]["route"] != "upstream"
            ):
                raise SystemExit("Unexpected reader for small ASCII or binary control")
