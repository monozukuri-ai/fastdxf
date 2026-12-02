"""Run an existing ezdxf script with fastdxf's document reader."""

import builtins
import os
import sys
from importlib.machinery import SourceFileLoader
from io import open_code
from types import ModuleType

import ezdxf

from . import readfile


def main():
    usage = "usage: python -m fastdxf SCRIPT [ARG ...]"
    if len(sys.argv) == 1:
        print(usage, file=sys.stderr)
        sys.exit(2)
    if sys.argv[1] in ("-h", "--help"):
        print(usage)
        return

    del sys.argv[0]
    script = sys.argv[0]
    filename = (
        os.path.abspath(script)
        if os.name == "nt"
        else os.path.join(os.getcwd(), script)
    )
    try:
        with open_code(filename) as stream:
            code = compile(stream.read(), filename, "exec", dont_inherit=True)
    except OSError as exc:
        print(
            f"{sys.executable}: can't open file {filename!r}: [Errno {exc.errno}] {exc.strerror}",
            file=sys.stderr,
        )
        sys.exit(2)
    if not sys.flags.safe_path:
        sys.path[0] = os.path.dirname(os.path.realpath(filename))
    ezdxf.readfile = ezdxf.filemanagement.readfile = readfile

    # Keep the real script module available to import __main__ and atexit
    # callbacks, including after its top-level code has finished.
    module = ModuleType("__main__")
    module.__file__ = filename
    module.__cached__ = None
    module.__loader__ = SourceFileLoader("__main__", filename)
    module.__builtins__ = builtins
    module.__annotations__ = {}
    sys.modules["__main__"] = module
    exec(code, module.__dict__)  # noqa: S102 - execute the script selected on the command line


if __name__ == "__main__":
    main()
