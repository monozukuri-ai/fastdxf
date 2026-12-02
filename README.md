# fastdxf

Use ezdxf's document API and extract modelspace line segments into NumPy arrays from the same Python package.

```python
import fastdxf as dxf
from ezdxf.math import Vec3

doc = dxf.readfile("drawing.dxf")
doc.modelspace().add_line(Vec3(0, 0), Vec3(3, 4))
doc.saveas("edited.dxf")

segments = dxf.read_lines("edited.dxf")
starts, ends = segments[:, 0], segments[:, 1]
```

In the development version, `fastdxf.readfile()` uses Rust to read ASCII R12, R2007, R2010, R2013 and R2018 with ezdxf 1.4.5. It returns an editable `ezdxf.document.Drawing`. Binary DXF, other versions, and encodings or structures outside the native reader use the installed ezdxf reader. The published `0.1.0rc1` delegates all document reads to ezdxf. Both versions expose ezdxf's `read`, `new`, and other top-level names. Use the usual `ezdxf.*` imports for submodules.

With the development version installed, you can also run an existing Python script without editing its imports.

```bash
python -m fastdxf edit.py input.dxf output.dxf
```

The runner enables the same reader for `import ezdxf` and `from ezdxf import readfile` inside that process, including imports in the script's helper modules. All arguments after the script name are passed to the script.

`read_lines(path)` returns a read-only, C-contiguous `float64` array with shape `(N, 2, 3)`. Each row holds the WCS start and end of a LINE directly in modelspace, in layout order. An empty selection has shape `(0, 2, 3)`. The native reader targets ASCII R12, R2007, R2010, R2013 and R2018. Binary DXF, other versions, and layouts the native reader cannot resolve use ezdxf's reader. Use `readfile` for editing or inspecting the complete document.

## Installation

Install fastdxf from PyPI with Python 3.11 or later.

```bash
python -m pip install fastdxf
```

Version `0.1.0rc1` provides CPython 3.12 wheels for Linux x86-64 (glibc 2.28+), Windows x86-64 and macOS 11+ on Apple silicon. If pip builds from source, you need a Rust toolchain. To install from a checkout, run `python -m pip install .`. [PyPI release files](https://pypi.org/project/fastdxf/0.1.0rc1/#files)

Maintainers can rehearse a release or publish a tagged build. [Release instructions](https://github.com/monozukuri-ai/fastdxf/blob/main/docs/releasing.md)

## LINE extraction performance

| Mixed drawing | Direct modelspace LINEs | fastdxf | Faster of the two iterdxf readers | Speedup |
|---|---:|---:|---:|---:|
| R2010, 7.54 MB | 11,556 | 45.31 ms | 888.59 ms | 19.61× |
| R2018, 2.17 MB | 2,039 | 8.68 ms | 189.17 ms | 21.80× |

These are the PR3 release-wheel measurements on Linux x86-64, Core i9-13900H, CPython 3.12.3 and ezdxf 1.4.5 with C extensions. Times cover opening the file through returning the NumPy array, using one warm-up and the median of five rotated trials. The indexed iterdxf measurement includes building the index. All methods matched the ordered endpoint bits from ezdxf. [Benchmark details and reproduction](https://github.com/monozukuri-ai/fastdxf/blob/a8898803f6f4635f45ca94247818170bd764fffa/docs/wheel-benchmark.ja.md)
