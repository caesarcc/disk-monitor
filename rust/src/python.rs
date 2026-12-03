use crate::chrome::{scan_chrome, scan_edge};
use crate::models::ScanOptions;
use pyo3::prelude::*;
use std::io::Write;
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc, OnceLock,
};
use std::time::{Duration, Instant};

static INTERRUPTED: OnceLock<Arc<AtomicBool>> = OnceLock::new();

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
    follow_symlinks = false,
    progress = false
))]
fn scan_roots_json(
    paths: Vec<String>,
    large_file_threshold_bytes: u64,
    small_file_threshold_bytes: u64,
    min_small_files: u64,
    exclude_directory_names: Vec<String>,
    follow_symlinks: bool,
    progress: bool,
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
    let interrupted = INTERRUPTED.get_or_init(|| {
        let flag = Arc::new(AtomicBool::new(false));
        let handler_flag = Arc::clone(&flag);
        let _ = ctrlc::set_handler(move || {
            handler_flag.store(true, Ordering::SeqCst);
        });
        flag
    });
    interrupted.store(false, Ordering::SeqCst);
    let mut last_progress = Instant::now() - Duration::from_secs(1);
    let result = crate::scanner::scan_roots_with_progress(&options, |event| {
        if interrupted.load(Ordering::SeqCst) {
            return false;
        }
        if progress
            && event.event == "directory_seen"
            && last_progress.elapsed() >= Duration::from_millis(250)
        {
            if let Some(path) = &event.path {
                let display_path = if path.chars().count() > 100 {
                    let tail: String = path
                        .chars()
                        .rev()
                        .take(96)
                        .collect::<String>()
                        .chars()
                        .rev()
                        .collect();
                    format!("...{tail}")
                } else {
                    path.clone()
                };
                let message = format!("\r\x1b[2K[disco] lendo pasta: {display_path}");
                let mut stderr = std::io::stderr();
                let _ = stderr.write_all(message.as_bytes());
                let _ = stderr.flush();
                last_progress = Instant::now();
            }
        }
        true
    });
    if progress {
        eprintln!("\r\x1b[2K");
    }
    serde_json::to_string(&result).map_err(|error| {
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

#[pyfunction]
#[pyo3(signature = (user_data_dir = None))]
fn scan_edge_json(user_data_dir: Option<String>) -> PyResult<String> {
    let path = user_data_dir.as_deref().map(std::path::Path::new);
    serde_json::to_string(&scan_edge(path)).map_err(|error| {
        pyo3::exceptions::PyRuntimeError::new_err(format!(
            "could not serialize Edge scan result: {error}"
        ))
    })
}

#[pymodule]
fn _engine(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(scan_roots_json, module)?)?;
    module.add_function(wrap_pyfunction!(scan_chrome_json, module)?)?;
    module.add_function(wrap_pyfunction!(scan_edge_json, module)?)?;
    Ok(())
}
