import json
import os
import subprocess
import sys
from textwrap import dedent

import ezdxf
import pytest


def invoke(cwd, *args):
    return subprocess.run(
        [sys.executable, *args],
        check=False,
        cwd=cwd,
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "OPENBLAS_NUM_THREADS": "1"},
        encoding="utf-8",
    )


def test_script_environment_and_reader_imports(tmp_path):
    folder = tmp_path / "図面 scripts"
    folder.mkdir()
    (folder / "helper.py").write_text(
        "from ezdxf.filemanagement import readfile as load\n"
        "def on_exit():\n"
        "    import __main__\n"
        "    print(__main__.label)\n"
    )
    script = folder / "edit.py"
    script.write_bytes(
        dedent("""\
        # coding: latin-1
        import atexit
        import json
        import os
        import sys
        import ezdxf
        from ezdxf import readfile
        import helper

        assert __name__ == "__main__"
        assert readfile is helper.load is ezdxf.readfile
        label = "café"
        atexit.register(helper.on_exit)
        print(json.dumps([__name__, __file__, __cached__, __spec__, __package__,
                          __loader__.path, sys.argv, sys.path[0], os.getcwd()]))
        for reader in (ezdxf.readfile, readfile, helper.load):
            doc = reader(sys.argv[1])
            print(doc.modelspace()[0].dxf.end)
        print(readfile.__module__)
        raise SystemExit(23)
    """).encode("latin1")
    )
    path = tmp_path / "drawing.dxf"
    doc = ezdxf.new("R2013")
    doc.modelspace().add_line((1, 2), (4, 5, 6))
    doc.saveas(path)
    args = [str(script.relative_to(tmp_path)), path.name, "--help", "", "two words"]
    runner = invoke(tmp_path, "-m", "fastdxf", *args)
    # A subsequent plain interpreter still imports the original reader.
    official = invoke(tmp_path, *args)
    for result in (official, runner):
        assert result.returncode == 23, result.stderr
        assert result.stderr == ""
    baseline, candidate = official.stdout.splitlines(), runner.stdout.splitlines()
    assert candidate[:-2] == baseline[:-2]
    assert candidate[-2:] == ["fastdxf", "café"]
    assert baseline[-2:] == ["ezdxf.filemanagement", "café"]
    assert json.loads(candidate[0])[6] == args


@pytest.mark.parametrize(
    "statement",
    ["raise RuntimeError('script error')", "raise SystemExit('script exit')"],
)
def test_script_failures(tmp_path, statement):
    script = tmp_path / "failure.py"
    script.write_text(statement)
    official = invoke(tmp_path, script)
    runner = invoke(tmp_path, "-m", "fastdxf", script)
    assert runner.returncode == official.returncode == 1
    assert runner.stderr.splitlines()[-1] == official.stderr.splitlines()[-1]
    if "RuntimeError" in statement:
        assert str(script) in runner.stderr


@pytest.mark.parametrize(
    "args, status", [([], 2), (["--help"], 0), (["missing.py"], 2)]
)
def test_runner_usage(tmp_path, args, status):
    result = invoke(tmp_path, "-m", "fastdxf", *args)
    assert result.returncode == status
    message = result.stderr if status else result.stdout
    assert (
        "missing.py" if args == ["missing.py"] else "python -m fastdxf SCRIPT"
    ) in message


def test_isolated_interpreter_keeps_script_directory_off_module_path(tmp_path):
    script = tmp_path / "isolated.py"
    script.write_text("import json, sys\nprint(json.dumps(sys.path))\n")
    official = invoke(tmp_path, "-I", script)
    runner = invoke(tmp_path, "-I", "-m", "fastdxf", script)
    assert runner.returncode == official.returncode == 0, runner.stderr
    assert runner.stdout == official.stdout
