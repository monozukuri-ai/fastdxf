"""Edit the first direct modelspace LINE and save the whole drawing."""

import sys
from time import perf_counter_ns

import ezdxf


def main(source, destination):
    start = perf_counter_ns()
    doc = ezdxf.readfile(source)
    loaded = perf_counter_ns()
    lines = doc.modelspace().query("LINE")
    if not lines:
        raise ValueError("the edit workload requires a direct modelspace LINE")
    lines.first.dxf.end += (1.25, 2.5, 3.75)
    edited = perf_counter_ns()
    doc.saveas(destination)
    saved = perf_counter_ns()
    print(loaded - start, edited - loaded, saved - edited)


if __name__ == "__main__":
    main(*sys.argv[1:])
