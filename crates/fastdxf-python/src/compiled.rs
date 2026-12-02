use fastdxf_core::compiled::{compile, sections, Value};
use pyo3::exceptions::{PyNotImplementedError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict, PyList, PyString};
use std::ops::Range;

/// Ranges in the parsed tags are valid as long as this owns the immutable input.
#[pyclass(frozen, module = "fastdxf._native")]
pub(crate) struct CompiledTags {
    source: Py<PyBytes>,
    tags: Vec<(i32, Value)>,
    types: TagTypes,
}

fn text<'py>(py: Python<'py>, data: &[u8]) -> PyResult<Bound<'py, PyString>> {
    match std::str::from_utf8(data) {
        Ok(s) => Ok(PyString::new(py, s)),
        Err(_) => PyString::from_encoded_object(
            &PyBytes::new(py, data),
            Some(c"utf-8"),
            Some(c"surrogatepass"),
        ),
    }
}

struct TagTypes {
    scalar: Py<PyAny>,
    vertex: Py<PyAny>,
    binary: Py<PyAny>,
    integer: Py<PyAny>,
    float: Py<PyAny>,
}

impl TagTypes {
    fn new(py: Python<'_>) -> PyResult<Self> {
        let types = py.import("ezdxf.lldxf.types")?;
        let builtins = py.import("builtins")?;
        Ok(Self {
            scalar: types.getattr("DXFTag")?.unbind(),
            vertex: types.getattr("DXFVertex")?.unbind(),
            binary: types.getattr("DXFBinaryTag")?.unbind(),
            integer: builtins.getattr("int")?.unbind(),
            float: builtins.getattr("float")?.unbind(),
        })
    }
}

impl CompiledTags {
    fn materialize<'py>(
        &self,
        py: Python<'py>,
        range: Range<usize>,
    ) -> PyResult<Bound<'py, PyList>> {
        let scalar = self.types.scalar.bind(py);
        let vertex = self.types.vertex.bind(py);
        let binary = self.types.binary.bind(py);
        let integer = self.types.integer.bind(py);
        let float = self.types.float.bind(py);
        let data = self.source.as_bytes(py);
        let list = PyList::empty(py);
        for (code, value) in &self.tags[range] {
            let code = *code;
            let tag = match value {
                Value::Text(r) => {
                    let s = text(py, &data[r.clone()])?;
                    let s = if code == 0 {
                        s.call_method0("strip")?
                    } else {
                        s.into_any()
                    };
                    scalar.call1((code, s))?
                }
                Value::Integer(v) => scalar.call1((code, *v))?,
                Value::Float(v) => scalar.call1((code, *v))?,
                Value::Vertex2([x, y]) => vertex.call1((code, (*x, *y)))?,
                Value::Vertex3([x, y, z]) => vertex.call1((code, (*x, *y, *z)))?,
                Value::Binary(v) => binary.call1((code, PyBytes::new(py, v)))?,
                Value::IntegerLiteral(r) => {
                    let literal = text(py, &data[r.clone()])?;
                    let value = match integer.call1((&literal,)) {
                        Err(e) if e.is_instance_of::<PyValueError>(py) => {
                            integer.call1((float.call1((literal,))?,))?
                        }
                        other => other?,
                    };
                    scalar.call1((code, value))?
                }
                Value::FloatLiteral(r) => {
                    let v = float.call1((text(py, &data[r.clone()])?,))?;
                    scalar.call1((code, v))?
                }
                Value::VertexLiteral(ranges) => {
                    let coords = PyList::empty(py);
                    for r in ranges {
                        coords.append(float.call1((text(py, &data[r.clone()])?,))?)?;
                    }
                    vertex.call1((code, coords))?
                }
            };
            list.append(tag)?;
        }
        Ok(list)
    }
}

// The ezdxf loader consumes each managed record once and replaces it with the
// real entity. Only the current record needs a Python list of compiled tags.
#[pyclass(frozen, module = "fastdxf._native")]
struct Record {
    buffer: Py<CompiledTags>,
    range: Range<usize>,
}

#[pymethods]
impl Record {
    fn __iter__<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        self.buffer
            .get()
            .materialize(py, self.range.clone())?
            .call_method0("__iter__")
    }
}

#[pymethods]
impl CompiledTags {
    fn to_list<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyList>> {
        self.materialize(py, 0..self.tags.len())
    }

    fn to_sections<'py>(slf: &Bound<'py, Self>) -> PyResult<Option<Bound<'py, PyDict>>> {
        let py = slf.py();
        let buffer = slf.get();
        let data = buffer.source.as_bytes(py);
        let Ok(layout) = sections(data, &buffer.tags) else {
            return Ok(None);
        };
        let tag_list = py.import("ezdxf.lldxf.tags")?.getattr("Tags")?;
        let result = PyDict::new(py);
        for section in layout {
            let name = text(py, section.name)?;
            if result.contains(&name)? {
                return Ok(None);
            }
            if section.name == b"THUMBNAILIMAGE" {
                continue;
            }
            let deferred = matches!(
                section.name,
                b"TABLES" | b"CLASSES" | b"ENTITIES" | b"BLOCKS" | b"OBJECTS"
            );
            let records = PyList::empty(py);
            for range in section.records {
                if deferred {
                    records.append(Py::new(
                        py,
                        Record {
                            buffer: slf.clone().unbind(),
                            range,
                        },
                    )?)?;
                } else {
                    records.append(tag_list.call1((buffer.materialize(py, range)?,))?)?;
                }
            }
            result.set_item(name, records)?;
        }
        Ok(Some(result))
    }
}

#[pyfunction]
pub(crate) fn _parse_tags(source: Bound<'_, PyBytes>) -> PyResult<CompiledTags> {
    let data = source.as_bytes();
    let tags = source
        .py()
        .detach(|| compile(data))
        .map_err(|_| PyNotImplementedError::new_err("unsupported ASCII DXF tag structure"))?;
    Ok(CompiledTags {
        types: TagTypes::new(source.py())?,
        source: source.unbind(),
        tags,
    })
}
