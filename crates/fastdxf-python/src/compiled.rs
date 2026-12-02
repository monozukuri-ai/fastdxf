use fastdxf_core::compiled::{compile, Value};
use pyo3::exceptions::{PyNotImplementedError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyList, PyString};

/// Ranges in the parsed tags are valid as long as this owns the immutable input.
#[pyclass(frozen, module = "fastdxf._native")]
pub(crate) struct CompiledTags {
    source: Py<PyBytes>,
    tags: Vec<(i32, Value)>,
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

#[pymethods]
impl CompiledTags {
    fn to_list<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyList>> {
        let types = py.import("ezdxf.lldxf.types")?;
        let scalar = types.getattr("DXFTag")?;
        let vertex = types.getattr("DXFVertex")?;
        let binary = types.getattr("DXFBinaryTag")?;
        let builtins = py.import("builtins")?;
        let integer = builtins.getattr("int")?;
        let float = builtins.getattr("float")?;
        let data = self.source.as_bytes(py);
        let list = PyList::empty(py);
        for (code, value) in &self.tags {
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

#[pyfunction]
pub(crate) fn _parse_tags(source: Bound<'_, PyBytes>) -> PyResult<CompiledTags> {
    let data = source.as_bytes();
    let tags = source
        .py()
        .detach(|| compile(data))
        .map_err(|_| PyNotImplementedError::new_err("unsupported ASCII DXF tag structure"))?;
    Ok(CompiledTags {
        source: source.unbind(),
        tags,
    })
}
