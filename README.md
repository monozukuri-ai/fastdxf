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

`readfile`, `read`, `new`, and the other public top-level ezdxf names come from the installed ezdxf package. These functions retain ezdxf's signatures, document and entity classes, and exceptions. Use the usual `ezdxf.*` imports for submodules.

`read_lines(path)` returns a read-only, C-contiguous `float64` array with shape `(N, 2, 3)`. Each row holds the WCS start and end of a LINE directly in modelspace, in layout order. An empty selection has shape `(0, 2, 3)`. The native reader targets ASCII R12, R2007, R2010, R2013 and R2018. Binary DXF, other versions, and layouts the native reader cannot resolve use ezdxf's reader. Use `readfile` for editing or inspecting the complete document.

## Build from source

With a Rust toolchain and Python 3.11+ installed, run `python -m pip install .` at the repository root.
