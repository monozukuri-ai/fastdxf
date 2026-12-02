"""Install one candidate wheel in a fresh venv and run the compatibility suite."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory containing one wheel")
    parser.add_argument(
        "--benchmark",
        metavar="DXF",
        nargs="*",
        type=Path,
        help="run the LINE and document speed checks, optionally on additional drawings",
    )
    parser.add_argument(
        "--report-dir", type=Path, help="save the two public benchmark JSON reports"
    )
    args = parser.parse_args()
    if args.report_dir and args.benchmark is None:
        parser.error("--report-dir requires --benchmark")
    if args.report_dir:
        args.report_dir.mkdir(parents=True, exist_ok=True)
    wheels = list(args.directory.resolve().glob("*.whl"))
    if len(wheels) != 1:
        parser.error(f"expected one wheel in {args.directory}, found {len(wheels)}")
    wheel = wheels[0]
    with wheel.open("rb") as stream:
        wheel_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    print(wheel.name, "SHA-256", wheel_hash, flush=True)

    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        venv = work / "venv"
        subprocess.run([sys.executable, "-m", "venv", venv], cwd=work, check=True)
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

        def run(*arguments, report=None):
            command = [python, "-E", "-s", *arguments]
            if args.report_dir is None or report is None:
                subprocess.run(command, cwd=work, check=True)
                return
            result = subprocess.run(
                command, cwd=work, stdout=subprocess.PIPE, check=False
            )
            (args.report_dir / report).write_bytes(result.stdout)
            sys.stdout.buffer.write(result.stdout)
            sys.stdout.buffer.flush()
            result.check_returncode()
            if json.loads(result.stdout)["environment"]["wheel_sha256"] != wheel_hash:
                raise ValueError(f"{report} does not identify the installed wheel")

        # Resolve the same runtime dependencies as a user installing the wheel.
        run("-m", "pip", "install", wheel)
        run("-m", "pip", "check")
        run(
            "-c",
            "import sys, platform, ezdxf, fastdxf; from pathlib import Path; from fastdxf import _native\n"
            "assert fastdxf.__version__ == sys.argv[1]\n"
            "for module in (fastdxf, _native):\n"
            "    assert Path(module.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())\n"
            "print(platform.machine(), 'fastdxf', fastdxf.__version__, 'ezdxf', ezdxf.__version__, _native.__file__)",
            wheel.name.split("-")[1],
        )
        run("-m", "pip", "install", "pytest")
        run("-m", "pytest", "-q", "-p", "no:cacheprovider", ROOT / "tests")
        if args.benchmark is not None:
            run(
                "-c",
                "from ezdxf.acc import USE_C_EXT\nif not USE_C_EXT: raise SystemExit('benchmark baseline requires ezdxf C extensions')",
            )
            drawings = [path.absolute() for path in args.benchmark]
            run(
                ROOT / "benchmarks/compare_lines.py",
                "--wheel",
                "--min-speedup",
                "5",
                *drawings,
                report="lines.json",
            )
            run(
                ROOT / "benchmarks/compare_documents.py",
                "--runner",
                "--repeats",
                "6",
                "--min-read-speedup",
                "1.30",
                "--min-process-speedup",
                "1.10",
                *drawings,
                report="documents.json",
            )
            run(
                ROOT / "benchmarks/compare_documents.py",
                "--prototype",
                "--repeats",
                "1",
            )


if __name__ == "__main__":
    main()
