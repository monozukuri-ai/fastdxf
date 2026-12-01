use numpy::{ndarray::Array3, IntoPyArray, PyArray3, PyArrayMethods};
use pyo3::{exceptions::PyRuntimeError, prelude::*};
use std::{fs, path::PathBuf};

/// None asks the Python layer to read this file with ezdxf.
#[pyfunction]
fn try_read_lines(py: Python<'_>, path: PathBuf) -> PyResult<Option<Bound<'_, PyArray3<f64>>>> {
    let data = py.detach(|| {
        let bytes = fs::read(&path)?;
        Ok::<_, std::io::Error>(fastdxf_core::read_lines(&bytes).ok())
    })?;
    let Some(data) = data else { return Ok(None) };
    let coords = Array3::from_shape_vec((data.len() / 6, 2, 3), data)
        .map_err(|err| PyRuntimeError::new_err(err.to_string()))?
        .into_pyarray(py);
    coords.readwrite().make_nonwriteable();
    Ok(Some(coords))
}

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(try_read_lines, module)?)?;
    Ok(())
}
