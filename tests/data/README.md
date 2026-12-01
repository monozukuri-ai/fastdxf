# LINE reader compatibility fixtures

CI compares the installed wheel with `ezdxf==1.4.5` using `readfile(path).modelspace().query("LINE")`. The comparison covers array shape, row order and the bits of every WCS coordinate, including signed zero.

| ASCII DXF version | Generated fixtures in CI | Upstream mixed drawing in CI |
|---|---|---|
| R12 (AC1009) | CP932, LF and CRLF, plus a headerless drawing | — |
| R2007 (AC1021) | UTF-8, LF and CRLF | — |
| R2010 (AC1024) | UTF-8, LF and CRLF | — |
| R2013 (AC1027) | UTF-8, LF and CRLF | `wipeout_random.dxf`, 30 modelspace LINEs |
| R2018 (AC1032) | UTF-8, LF and CRLF | `wipeout_door.dxf`, 136 modelspace LINEs |

The two gzip files contain the original bytes from ezdxf's example drawings. The tests verify SHA-256 for both the decompressed input and the ordered little-endian float64 output. [Upstream files at the tested revision](https://github.com/mozman/ezdxf/tree/84ae31976940f99e6d5f4d3b2e9131da02b574fe/examples_dxf) · [Fixture checksums and tests](../test_read_lines.py) · [Upstream license](LICENSE.ezdxf)

The suite also exercises ezdxf fallback for R2004 ASCII and binary DXF. For both paths, it checks that a returned array and its slices still hold their original coordinates after another read and removal of the source file.
