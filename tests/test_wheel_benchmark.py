import json
import subprocess
import sys
from pathlib import Path

import ezdxf
import fastdxf
from dxf_helpers import records, write_records
from fastdxf import _native

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"


def test_public_mixed_workload(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    from wheel_benchmark import array_sha256, file_sha256, mixed_drawing

    path = mixed_drawing(tmp_path, 16384)
    assert path.stat().st_size == 2_405_534
    assert (
        file_sha256(path)
        == "cd9f5b3acd3ea06cc9abf0ac07aca18e3d95ef014e1e2fd5cc5cce5fc19e0efb"
    )
    coords = fastdxf.read_lines(path)
    assert coords.shape == (16384, 2, 3)
    assert (
        array_sha256(coords)
        == "6f25edeb2d306c1755d3b554cc3d3e9457ff55b9adc411a7dfa485f577d1a735"
    )
    capacity_bytes, shared = _native._line_buffer_info(path)
    assert capacity_bytes >= coords.nbytes
    assert shared


def test_incorrect_iterdxf_result_disqualifies_speedup(tmp_path):
    doc = ezdxf.new("R2010")
    doc.modelspace().add_line((0, 0), (1, 1))
    paper = doc.layout().add_line((2, 2), (3, 3))
    data = records(doc)
    next(r for r in data if (5, paper.dxf.handle) in r).remove((67, "1"))
    path = tmp_path / "owner.dxf"
    write_records(path, data)

    run = subprocess.run(
        [
            sys.executable,
            BENCHMARKS / "compare_lines.py",
            "--wheel",
            "--repeats",
            "1",
            "--min-speedup",
            "5",
            path,
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    result = json.loads(run.stdout)["drawings"][0]
    assert run.returncode != 0 and result["speedup"] is None
    assert result["methods"]["fastdxf"]["matches_ezdxf"]
    assert result["methods"]["fastdxf"]["lines"] == 1
    for name in ("iterdxf", "iterdxf_index"):
        assert not result["methods"][name]["matches_ezdxf"]
        assert result["methods"][name]["lines"] == 2
        assert "median_ms" not in result["methods"][name]
