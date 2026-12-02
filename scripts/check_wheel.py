"""Install one candidate wheel in a fresh venv and run the compatibility suite."""

import argparse
import hashlib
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
        action="store_true",
        help="run the LINE speed check and document baseline",
    )
    args = parser.parse_args()
    wheels = list(args.directory.resolve().glob("*.whl"))
    if len(wheels) != 1:
        parser.error(f"expected one wheel in {args.directory}, found {len(wheels)}")
    wheel = wheels[0]
    with wheel.open("rb") as stream:
        print(
            wheel.name,
            "SHA-256",
            hashlib.file_digest(stream, "sha256").hexdigest(),
            flush=True,
        )

    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        venv = work / "venv"
        subprocess.run([sys.executable, "-m", "venv", venv], cwd=work, check=True)
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

        def run(*arguments):
            subprocess.run([python, "-E", "-s", *arguments], cwd=work, check=True)

        run("-m", "pip", "install", wheel, "ezdxf==1.4.5", "pytest")
        run("-m", "pip", "check")
        run(
            "-c",
            "import sys, platform, fastdxf; from pathlib import Path; from fastdxf import _native\n"
            "assert fastdxf.__version__ == sys.argv[1]\n"
            "for module in (fastdxf, _native):\n"
            "    assert Path(module.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())\n"
            "print(platform.machine(), fastdxf.__version__, _native.__file__)",
            wheel.name.split("-")[1],
        )
        run("-m", "pytest", "-q", "-p", "no:cacheprovider", ROOT / "tests")
        if args.benchmark:
            run(ROOT / "benchmarks/compare_lines.py", "--wheel", "--min-speedup", "5")
            run(
                ROOT / "benchmarks/compare_documents.py",
                "--runner",
                "--repeats",
                "6",
                "--min-read-speedup",
                "1.30",
                "--min-process-speedup",
                "1.10",
            )
            run(
                ROOT / "benchmarks/compare_documents.py",
                "--prototype",
                "--repeats",
                "1",
            )


if __name__ == "__main__":
    main()
