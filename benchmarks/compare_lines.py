"""Compare file-to-NumPy extraction of modelspace LINE endpoints on ASCII DXF."""

import argparse
import gc
import hashlib
import json
import os
import subprocess
import tempfile
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import ezdxf
import numpy as np
from ezdxf.acc import USE_C_EXT
from ezdxf.addons import r12writer
from ezdxf.lldxf import loader
from readers import endpoints, indexed_lines, stream_lines


@contextmanager
def load_stage_timings():
    """Record disjoint loader calls in seconds, including lazy tag consumption."""
    stages = {}

    def timed(fn):
        def call(*args, **kwargs):
            start = perf_counter()
            value = fn(*args, **kwargs)
            stages[fn.__name__] = perf_counter() - start
            return value

        return call

    with (
        patch.object(loader, "load_dxf_structure", timed(loader.load_dxf_structure)),
        patch.object(
            loader, "load_and_bind_dxf_content", timed(loader.load_and_bind_dxf_content)
        ),
    ):
        yield stages


def full_read(path):
    with load_stage_timings() as stages:
        start = perf_counter()
        doc = ezdxf.readfile(path)
        loaded = perf_counter()
        coords = endpoints(doc.modelspace().query("LINE"))
        done = perf_counter()
    stages["readfile"] = loaded - start
    stages["query_and_array"] = done - loaded
    stages["total"] = done - start
    return coords, stages


def compare(path, probes, repeats):
    def run(method):
        if method == "readfile":
            return full_read(path)
        start = perf_counter()
        if method == "iterdxf":
            coords = stream_lines(path)
        elif method == "iterdxf_index":
            coords = indexed_lines(path)
        else:
            raw = subprocess.check_output([probes[method], path])
            coords = np.frombuffer(raw, dtype="<f8").reshape(-1, 2, 3)
        return coords, {"total": perf_counter() - start}

    methods = ["readfile", "iterdxf", "iterdxf_index", *probes]
    timings = {name: defaultdict(list) for name in methods}
    reference = None
    for iteration in range(repeats + 1):
        shift = iteration % len(methods)
        for method in methods[shift:] + methods[:shift]:
            gc.collect()
            coords, stages = run(method)
            if reference is None:
                reference = coords
            np.testing.assert_array_equal(
                coords.view("<u8"),
                reference.view("<u8"),
                err_msg=f"{path.name} / {method}",
            )
            if iteration > 0:
                for stage, seconds in stages.items():
                    timings[method][stage].append(seconds * 1000)
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "file": path.name,
        "bytes": path.stat().st_size,
        "sha256": digest,
        "lines": len(reference),
        "array_sha256": hashlib.sha256(reference.tobytes()).hexdigest(),
        "median_ms": {
            name: {stage: round(median(values), 3) for stage, values in stages.items()}
            for name, stages in timings.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "paths", nargs="*", type=Path, help="additional ASCII DXFs to compare"
    )
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument(
        "--wheel", action="store_true", help="benchmark installed fastdxf against ezdxf"
    )
    parser.add_argument(
        "--scale",
        action="store_true",
        help="include three generated mixed DXF sizes in wheel mode",
    )
    parser.add_argument(
        "--min-speedup", type=float, help="require this wheel speedup on each drawing"
    )
    parser.add_argument(
        "--with-dxf-rs",
        action="store_true",
        help="include dxf 0.6.2 Drawing::load_file",
    )
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    if args.wheel:
        if args.with_dxf_rs:
            parser.error("--with-dxf-rs is for the prototype benchmark")
        if args.min_speedup is not None and not 0 < args.min_speedup < float("inf"):
            parser.error("--min-speedup must be finite and positive")
        from wheel_benchmark import benchmark

        report = benchmark(args.paths, args.repeats, args.scale)
        print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
        if args.min_speedup is not None and any(
            entry["speedup"] is None or entry["speedup"] < args.min_speedup
            for entry in report["drawings"]
        ):
            raise SystemExit("At least one drawing lacks a qualifying speedup")
        return
    if args.scale or args.min_speedup is not None:
        parser.error("--scale and --min-speedup require --wheel")
    print(
        f"ezdxf={ezdxf.__version__} c_ext={USE_C_EXT} numpy={np.__version__}",
        flush=True,
    )
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        bench = Path(__file__).resolve().parent
        exe = ".exe" if os.name == "nt" else ""
        probe = tmp / ("line_scan" + exe)
        subprocess.run(
            ["rustc", "--edition=2021", "-O", bench / "line_scan.rs", "-o", probe],
            check=True,
        )
        probes = {"rust_scan": probe}
        if args.with_dxf_rs:
            target = tmp / "target"
            subprocess.run(
                [
                    "cargo",
                    "build",
                    "--release",
                    "--locked",
                    "--target-dir",
                    target,
                    "--manifest-path",
                    bench / "dxf-rs-check/Cargo.toml",
                ],
                check=True,
            )
            probes["dxf_rs"] = target / "release" / ("dxf-rs-check" + exe)
        synthetic = tmp / "lines_50k_r12.dxf"
        with r12writer(synthetic) as writer:
            for i in range(50_000):
                writer.add_line((i, i % 91, -2.5), (i + 0.25, i % 73, 4.75))
        for path in [synthetic, *args.paths]:
            print(
                json.dumps(
                    compare(path, probes, args.repeats), ensure_ascii=False, indent=2
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
