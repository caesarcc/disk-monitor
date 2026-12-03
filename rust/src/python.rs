use crate::chrome::scan_chrome;
use crate::models::ScanOptions;
use crate::scanner::scan_roots;
use pyo3::prelude::*;

/// Run the filesystem engine and return the stable contract as JSON.
///
/// The Python facade converts this JSON into ordinary dictionaries/lists, so
/// the Rust boundary stays independent from Python presentation models.
#[pyfunction]
#[pyo3(signature = (
    paths,
    large_file_threshold_bytes,
    small_file_threshold_bytes,
    min_small_files,
    exclude_directory_names,
    follow_symlinks = false
))]
fn scan_roots_json(
    paths: Vec<String>,
    large_file_threshold_bytes: u64,
    small_file_threshold_bytes: u64,
    min_small_files: u64,
    exclude_directory_names: Vec<String>,
    follow_symlinks: bool,
) -> PyResult<String> {
    if follow_symlinks {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "follow_symlinks must remain false in the first version",
        ));
    }
    let options = ScanOptions {
        paths,
        large_file_threshold_bytes,
        small_file_threshold_bytes,
        min_small_files,
        exclude_directory_names,
        follow_symlinks,
    };
    serde_json::to_string(&scan_roots(&options)).map_err(|error| {
        pyo3::exceptions::PyRuntimeError::new_err(format!(
            "could not serialize scan result: {error}"
        ))
    })
}

#[pyfunction]
#[pyo3(signature = (user_data_dir = None, quota_reports = None))]
fn scan_chrome_json(
    user_data_dir: Option<String>,
    quota_reports: Option<Vec<String>>,
) -> PyResult<String> {
    let path = user_data_dir.as_deref().map(std::path::Path::new);
    serde_json::to_string(&scan_chrome(path, &quota_reports.unwrap_or_default())).map_err(|error| {
        pyo3::exceptions::PyRuntimeError::new_err(format!(
            "could not serialize Chrome scan result: {error}"
        ))
    })
}

#[pymodule]
fn _engine(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(scan_roots_json, module)?)?;
    module.add_function(wrap_pyfunction!(scan_chrome_json, module)?)?;
    Ok(())
}
