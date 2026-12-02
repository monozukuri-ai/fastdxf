"""ezdxf's document API with a batch reader for modelspace LINE endpoints."""

from functools import wraps as _wraps
from importlib import import_module as _import_module
from os import PathLike as _PathLike
from os import fspath as _fspath

import ezdxf as _ezdxf
import numpy as _np
import numpy.typing as _npt

from . import _native

__all__ = [name for name in dir(_ezdxf) if not name.startswith("_")] + ["read_lines"]
_upstream_readfile = _ezdxf.readfile


@_wraps(_upstream_readfile, assigned=("__doc__", "__annotations__"))
def readfile(filename, encoding=None, errors="surrogateescape"):
    if _ezdxf.__version__ == "1.4.5":
        from ._document import try_readfile

        drawing = try_readfile(str(filename), encoding, errors)
        if drawing is not None:
            return drawing
    return _upstream_readfile(filename, encoding, errors)


def __getattr__(name):
    if name == "__version__":
        from importlib.metadata import version

        globals()[name] = version("fastdxf")
        return globals()[name]
    if not name.startswith("_"):
        if hasattr(_ezdxf, name):
            return getattr(_ezdxf, name)
        # Also support "from fastdxf import recover" without importing add-ons
        # or their optional dependencies when the package is first loaded.
        module = f"ezdxf.{name}"
        try:
            return _import_module(module)
        except ModuleNotFoundError as exc:
            if exc.name != module:
                raise
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(__all__) | {"__version__"})


def read_lines(path: str | _PathLike[str]) -> _npt.NDArray[_np.float64]:
    """Return modelspace LINE endpoints as a read-only float64 array (N, 2, 3).

    Rows follow modelspace order, with the WCS start point followed by the end
    point. Ordinary block definitions and nested INSERT geometry are excluded.
    DXF variants outside the native reader are loaded by ezdxf.
    """
    path = _fspath(path)
    try:
        result = _native.try_read_lines(path)
    except OSError:
        # Let ezdxf report the OS error with the original errno and filename.
        result = None
    if result is None:
        lines = _ezdxf.readfile(path).modelspace().query("LINE")
        points = ((*line.dxf.start, *line.dxf.end) for line in lines)
        result = _np.fromiter(points, dtype=(_np.float64, 6), count=len(lines))
        result = result.reshape(-1, 2, 3)
        result.setflags(write=False)
    return result
