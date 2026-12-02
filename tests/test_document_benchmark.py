import json
import subprocess
import sys
from pathlib import Path

import ezdxf
import pytest

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"


def test_mixed_document_and_delegated_route(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    from compare_documents import file_sha256, mixed_document

    path = tmp_path / "基準.dxf"
    mixed_document(path, groups=1)
    assert (
        file_sha256(path)
        == "875521d7f39bddc73d332eab1a265d88f07783c8aa08634e81fcd23e6b3d6508"
    )
    doc = ezdxf.readfile(path)
    assert doc.modelspace().query("INSERT").first.dxf.name == "PART"
    assert len(doc.layout().query("LINE")) == 1
    assert doc.modelspace().query("LINE").first.get_xdata("BENCHMARK")[0].value == 0

    for binary in (False, True):
        if binary:
            mixed_document(path, groups=1, binary=True)
        for method, flags in (("fastdxf", []), ("runner", ["-m", "fastdxf"])):
            output = subprocess.check_output(
                [
                    sys.executable,
                    *flags,
                    BENCHMARKS / "compare_documents.py",
                    "--probe",
                    method,
                    path,
                ],
                cwd=tmp_path,
            )
            report = json.loads(output)
            assert report["route"] == ("upstream" if binary else "rust_sections")
            assert report["upstream_readfile_calls"] == int(binary)
            assert report["stage_ms"]["load_and_bind_dxf_content"] > 0


def test_saved_drawing_requires_edit_and_unchanged_geometry(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(BENCHMARKS))
    from compare_documents import mixed_document, verify_output
    from edit_drawing import main as edit

    path = tmp_path / "input.dxf"
    result = tmp_path / "result.dxf"
    mixed_document(path, groups=1)
    original = ezdxf.readfile(path).modelspace().query("LINE").first
    handle = original.dxf.handle
    end = original.dxf.end + (1.25, 2.5, 3.75)
    with pytest.raises(ValueError, match="expected edit"):
        verify_output(path, None, handle, end)

    edit(path, result)
    digest = verify_output(result, None, handle, end)
    # Change only the paper-space LINE in the saved bytes. The edited
    # modelspace LINE, handles and writer metadata remain identical.
    content = result.read_bytes()
    newline = b"\r\n" if b"\r\n" in content else b"\n"
    marker = newline.join([b"", b" 21", b"40.0", b""])
    assert content.count(marker) == 1
    result.write_bytes(content.replace(marker, marker.replace(b"40.0", b"41.0")))
    assert verify_output(result, None, handle, end) != digest
    with pytest.raises(ValueError, match="differs"):
        verify_output(result, digest, handle, end)
