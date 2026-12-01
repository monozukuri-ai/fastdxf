"""File-to-array operations shared by the prototype and wheel benchmarks."""

from contextlib import closing

import ezdxf
import numpy as np
from ezdxf.addons import iterdxf


def endpoints(lines):
    rows = ((*line.dxf.start, *line.dxf.end) for line in lines)
    coords = np.fromiter(rows, dtype=("<f8", 6)).reshape(-1, 2, 3)
    coords.setflags(write=False)
    return coords


def readfile(path):
    return endpoints(ezdxf.readfile(path).modelspace().query("LINE"))


def stream_lines(path):
    return endpoints(iterdxf.modelspace(path, types=["LINE"]))


def indexed_lines(path):
    with closing(iterdxf.opendxf(path)) as doc:
        return endpoints(doc.modelspace(types=["LINE"]))
