mod compiled;
use numpy::{ndarray::Array3, IntoPyArray, PyArray3, PyArrayMethods};
use pyo3::{exceptions::PyRuntimeError, prelude::*};
use std::{fs, path::PathBuf};

fn decode_lines(py: Python<'_>, path: PathBuf) -> PyResult<Option<Vec<f64>>> {
    py.detach(|| Ok(fastdxf_core::read_lines(&fs::read(path)?).ok()))
}

fn into_array(py: Python<'_>, data: Vec<f64>) -> PyResult<Bound<'_, PyArray3<f64>>> {
    let coords = Array3::from_shape_vec((data.len() / 6, 2, 3), data)
        .map_err(|err| PyRuntimeError::new_err(err.to_string()))?
        .into_pyarray(py);
    coords.readwrite().make_nonwriteable();
    Ok(coords)
}

/// None asks the Python layer to read this file with ezdxf.
#[pyfunction]
fn try_read_lines(py: Python<'_>, path: PathBuf) -> PyResult<Option<Bound<'_, PyArray3<f64>>>> {
    decode_lines(py, path)?
        .map(|v| into_array(py, v))
        .transpose()
}

/// Untimed benchmark probe using the same decoder and NumPy ownership transfer.
#[pyfunction]
fn _line_buffer_info(py: Python<'_>, path: PathBuf) -> PyResult<Option<(usize, bool)>> {
    let Some(data) = decode_lines(py, path)? else {
        return Ok(None);
    };
    let capacity_bytes = data.capacity() * size_of::<f64>();
    let ptr = data.as_ptr();
    let array = into_array(py, data)?;
    Ok(Some((capacity_bytes, std::ptr::eq(ptr, array.data()))))
}

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(compiled::_parse_tags, module)?)?;
    module.add_function(wrap_pyfunction!(try_read_lines, module)?)?;
    module.add_function(wrap_pyfunction!(_line_buffer_info, module)?)?;
    Ok(())
}
