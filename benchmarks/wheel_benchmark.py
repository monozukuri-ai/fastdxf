"""Installed-wheel measurements for compare_lines.py --wheel."""

import gc
import hashlib
import json
import platform
import subprocess
import sys
import tempfile
from importlib.metadata import distribution
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from urllib.parse import urlsplit

import ezdxf
import numpy as np
from ezdxf.acc import USE_C_EXT
from ezdxf.addons import r12writer
from readers import indexed_lines, readfile, stream_lines

ITERDXF = ("iterdxf", "iterdxf_index")
METHODS = ("readfile", "fastdxf", *ITERDXF)


def reader(name):
    if name == "fastdxf":
        from fastdxf import read_lines

        return read_lines
    return {
        "readfile": readfile,
        "iterdxf": stream_lines,
        "iterdxf_index": indexed_lines,
    }[name]


def file_sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def installed_wheel_sha256():
    provenance = json.loads(
        distribution("fastdxf").read_text("direct_url.json") or "{}"
    )
    if urlsplit(provenance.get("url", "")).path.endswith(".whl"):
        return provenance["archive_info"].get("hashes", {}).get("sha256")
    return None


def array_sha256(coords):
    # Canonical little-endian bits in modelspace order, without copying on x86.
    return hashlib.sha256(coords.astype("<f8", copy=False).ravel()).hexdigest()


def process_memory():
    status = Path("/proc/self/status")
    if not status.exists():
        return None, None
    rows = dict(line.split(":", 1) for line in status.read_text().splitlines())
    return tuple(int(rows[key].split()[0]) * 1024 for key in ("VmRSS", "VmHWM"))


def first_read(name, path):
    read = reader(name)
    rss, import_peak = process_memory()
    start = perf_counter_ns()
    try:
        coords = read(path)
    except (ezdxf.DXFError, ValueError, OSError) as exc:
        if name not in ITERDXF:
            raise
        return {"error": f"{type(exc).__name__}: {exc}"}
    elapsed = perf_counter_ns() - start
    _, peak = process_memory()
    if coords.dtype != np.float64 or coords.ndim != 3 or coords.shape[1:] != (2, 3):
        raise ValueError(f"{name} returned {coords.dtype} {coords.shape}")
    if name == "fastdxf" and (coords.flags.writeable or not coords.flags.c_contiguous):
        raise ValueError("fastdxf returned an array with unexpected flags")
    return {
        "first_ms": elapsed / 1e6,
        "rss_after_import_bytes": rss,
        "peak_after_import_bytes": import_peak,
        "peak_rss_bytes": peak,
        "lines": len(coords),
        "array_sha256": array_sha256(coords),
    }


def measure(path, repeats):
    # Each interpreter imports its reader before the first call and RSS sample.
    results = {
        name: json.loads(
            subprocess.check_output([sys.executable, __file__, name, path])
        )
        for name in METHODS
    }
    reference = results["readfile"]
    expected = reference["array_sha256"]
    for stats in results.values():
        stats["matches_ezdxf"] = (
            stats.get("lines") == reference["lines"]
            and stats.get("array_sha256") == expected
        )
    if not results["fastdxf"]["matches_ezdxf"]:
        raise ValueError(f"{path}: fastdxf endpoints differ from ezdxf")

    from fastdxf import _native

    # A separate, untimed read observes the Vec before and after NumPy takes ownership.
    buffer = _native._line_buffer_info(path)
    active = [name for name in METHODS if results[name]["matches_ezdxf"]]
    readers = {name: reader(name) for name in active}
    samples = {name: [] for name in active}
    for iteration in range(repeats + 1):
        offset = iteration % len(active)
        for name in active[offset:] + active[:offset]:
            gc.collect()
            start = perf_counter_ns()
            coords = readers[name](path)
            elapsed = perf_counter_ns() - start
            if array_sha256(coords) != expected or len(coords) != reference["lines"]:
                raise ValueError(f"{path}: {name} output changed during timing")
            del coords
            if iteration:
                samples[name].append(elapsed / 1e6)
    for name, values in samples.items():
        results[name].update(warm_ms=values, median_ms=median(values))

    speedup = None
    if all(name in active for name in ITERDXF):
        speedup = (
            min(results[name]["median_ms"] for name in ITERDXF)
            / results["fastdxf"]["median_ms"]
        )
    return {
        "file": path.name,
        "input_bytes": path.stat().st_size,
        "input_sha256": file_sha256(path),
        "output_bytes": reference["lines"] * 48,
        "rust_capacity_bytes": buffer[0] if buffer is not None else None,
        "numpy_uses_rust_pointer": buffer[1] if buffer is not None else None,
        "methods": results,
        "speedup": speedup,
    }


def mixed_drawing(directory, groups):
    path = directory / f"mixed_r12_{groups}.dxf"
    with (
        path.open("w", encoding="ascii", newline="\n") as stream,
        r12writer(stream) as writer,
    ):
        for i in range(groups):
            center = (i, i % 91)
            writer.add_line((*center, -2.5), (i + 0.25, i % 73, 4.75), layer="CUT")
            writer.add_circle(center, 2.5, layer="HOLES")
            writer.add_arc(center, 3.25, 15, 120, layer="ARCS")
    return path


def benchmark(paths, repeats, scale):
    import fastdxf
    from fastdxf import _native

    with tempfile.TemporaryDirectory() as tmp:
        drawings = list(paths)
        if scale or not paths:
            sizes = (4096, 16384, 65536) if scale else (16384,)
            drawings.extend(mixed_drawing(Path(tmp), size) for size in sizes)
        return {
            "environment": {
                "system": platform.system(),
                "kernel": platform.release(),
                "machine": platform.machine(),
                "python": platform.python_version(),
                "ezdxf": ezdxf.__version__,
                "ezdxf_c_extensions": USE_C_EXT,
                "numpy": np.__version__,
                "fastdxf": fastdxf.__version__,
                "wheel_sha256": installed_wheel_sha256(),
                "native_extension_sha256": file_sha256(Path(_native.__file__)),
            },
            "repeats": repeats,
            "drawings": [measure(path, repeats) for path in drawings],
        }


if __name__ == "__main__":
    # Private worker entry point. The parent uses the same Python executable.
    print(json.dumps(first_read(sys.argv[1], Path(sys.argv[2]))))
