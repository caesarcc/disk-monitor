use super::volumes::volume_info;
use crate::models::{
    DirectoryRecord, FileRecord, RootResult, ScanError, ScanOptions, ScanResult, SmallFileFolder,
};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::fs::{self, Metadata};
use std::io;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ProgressEvent {
    pub event: String,
    pub path: Option<String>,
    pub count: u64,
}

#[derive(Debug, Clone, Default)]
struct DirectoryAggregate {
    bytes_total: u64,
    file_count: u64,
    direct_file_count: u64,
    directory_count: u64,
    small_file_count: u64,
    direct_small_file_count: u64,
    small_bytes: u64,
    direct_small_bytes: u64,
}

enum WorkItem {
    Inspect(PathBuf),
    EnterDirectory(PathBuf),
    ExitDirectory(PathBuf),
}

pub fn scan_roots(options: &ScanOptions) -> ScanResult {
    scan_roots_with_progress(options, |_| true)
}

/// Scan roots without reading file contents. The callback returns `false` to
/// request cancellation at the next safe boundary.
pub fn scan_roots_with_progress<F>(options: &ScanOptions, mut callback: F) -> ScanResult
where
    F: FnMut(&ProgressEvent) -> bool,
{
    let mut result = ScanResult::default();
    for root in &options.paths {
        if !emit(&mut callback, "root_started", Some(root), 0) {
            result.cancelled = true;
            break;
        }

        let root_result = scan_one_root(Path::new(root), options, &mut callback);
        let cancelled = root_result.1;
        let root_result = root_result.0;
        result.errors.extend(root_result.errors.iter().cloned());
        result.roots.push(root_result);
        if cancelled {
            result.cancelled = true;
            break;
        }
        if !emit(
            &mut callback,
            "root_finished",
            Some(root),
            result.roots.len() as u64,
        ) {
            result.cancelled = true;
            break;
        }
    }
    result
}

fn scan_one_root<F>(root: &Path, options: &ScanOptions, callback: &mut F) -> (RootResult, bool)
where
    F: FnMut(&ProgressEvent) -> bool,
{
    let root_path = path_string(root);
    let mut root_result = empty_root(root_path.clone());
    let metadata = match fs::symlink_metadata(root) {
        Ok(metadata) => metadata,
        Err(error) => {
            root_result.root_kind = if error.kind() == io::ErrorKind::NotFound {
                "missing".to_string()
            } else {
                "unreadable".to_string()
            };
            root_result.errors.push(scan_error(root, "stat", &error));
            return (root_result, false);
        }
    };

    if is_link_or_reparse(&metadata) {
        root_result.root_kind = "ignored_link".to_string();
        root_result.ignored_items = 1;
        root_result.errors.push(ScanError {
            path: root_path,
            operation: "scan".to_string(),
            kind: "link_ignored".to_string(),
            message: "symbolic link or reparse point was not followed".to_string(),
        });
        return (root_result, false);
    }

    if metadata.is_file() {
        root_result.root_kind = "file".to_string();
        root_result.files_count = 1;
        root_result.bytes_total = metadata.len();
        if metadata.len() >= options.large_file_threshold_bytes {
            root_result
                .large_files
                .push(file_record(root, &metadata, true));
        }
        if !emit(
            callback,
            "item_seen",
            Some(root.to_string_lossy().as_ref()),
            1,
        ) {
            return (root_result, true);
        }
        add_volume(root.parent().unwrap_or(root), &mut root_result);
        return (root_result, false);
    }

    if !metadata.is_dir() {
        root_result.root_kind = "ignored_other".to_string();
        root_result.ignored_items = 1;
        return (root_result, false);
    }

    root_result.root_kind = "directory".to_string();
    let mut stack = vec![WorkItem::EnterDirectory(root.to_path_buf())];
    let mut aggregates: HashMap<PathBuf, DirectoryAggregate> = HashMap::new();
    let mut directories = Vec::new();
    let mut cancelled = false;
    let mut progress_count = 0u64;

    while let Some(item) = stack.pop() {
        match item {
            WorkItem::Inspect(path) => {
                progress_count += 1;
                let processed = inspect_path(
                    &path,
                    root,
                    options,
                    &mut root_result,
                    &mut aggregates,
                    &mut stack,
                );
                if !processed {
                    if !emit(
                        callback,
                        "item_ignored",
                        Some(path.to_string_lossy().as_ref()),
                        progress_count,
                    ) {
                        cancelled = true;
                        break;
                    }
                } else if !emit(
                    callback,
                    "item_seen",
                    Some(path.to_string_lossy().as_ref()),
                    progress_count,
                ) {
                    cancelled = true;
                    break;
                }
            }
            WorkItem::EnterDirectory(path) => {
                if let Err(error) =
                    enter_directory(&path, &mut aggregates, &mut stack, &mut root_result)
                {
                    root_result
                        .errors
                        .push(scan_error(&path, "enumerate", &error));
                }
                progress_count += 1;
                if !emit(
                    callback,
                    "directory_seen",
                    Some(path.to_string_lossy().as_ref()),
                    progress_count,
                ) {
                    cancelled = true;
                    break;
                }
            }
            WorkItem::ExitDirectory(path) => {
                finish_directory(&path, &mut aggregates, &mut directories);
            }
        }
    }

    root_result.directories = directories;
    root_result.directories.sort_by(|a, b| a.path.cmp(&b.path));
    root_result.directories_count = root_result.directories.len() as u64;
    let root_totals = root_result
        .directories
        .iter()
        .find(|directory| directory.path == root_path)
        .map(|directory| (directory.bytes_total, directory.file_count));
    if let Some((bytes_total, file_count)) = root_totals {
        root_result.bytes_total = bytes_total;
        root_result.files_count = file_count;
        root_result.large_files.sort_by(sort_large_files);
        root_result.small_file_folders = root_result
            .directories
            .iter()
            .filter(|directory| directory.direct_small_file_count >= options.min_small_files)
            .map(|directory| SmallFileFolder {
                path: directory.path.clone(),
                small_file_count: directory.small_file_count,
                small_bytes: directory.small_bytes,
                direct_small_file_count: directory.direct_small_file_count,
                direct_small_bytes: directory.direct_small_bytes,
            })
            .collect();
        root_result.small_file_folders.sort_by(|a, b| {
            b.small_bytes
                .cmp(&a.small_bytes)
                .then_with(|| b.small_file_count.cmp(&a.small_file_count))
                .then_with(|| a.path.cmp(&b.path))
        });
    }
    let volume_path = if root_result.root_kind == "file" {
        root.parent().unwrap_or(root)
    } else {
        root
    };
    add_volume(volume_path, &mut root_result);
    (root_result, cancelled)
}

fn inspect_path(
    path: &Path,
    root: &Path,
    options: &ScanOptions,
    root_result: &mut RootResult,
    aggregates: &mut HashMap<PathBuf, DirectoryAggregate>,
    stack: &mut Vec<WorkItem>,
) -> bool {
    let metadata = match fs::symlink_metadata(path) {
        Ok(metadata) => metadata,
        Err(error) => {
            root_result.errors.push(scan_error(path, "stat", &error));
            return true;
        }
    };
    if is_link_or_reparse(&metadata) {
        root_result.ignored_items += 1;
        return false;
    }
    if metadata.is_dir() {
        let name = path
            .file_name()
            .map(|value| value.to_string_lossy().into_owned())
            .unwrap_or_default();
        if path != root
            && options
                .exclude_directory_names
                .iter()
                .any(|item| item == &name)
        {
            root_result.ignored_items += 1;
            return false;
        }
        stack.push(WorkItem::EnterDirectory(path.to_path_buf()));
        return true;
    }
    if metadata.is_file() {
        let is_small = metadata.len() < options.small_file_threshold_bytes;
        let is_large = metadata.len() >= options.large_file_threshold_bytes;
        if let Some(parent) = path.parent() {
            if let Some(aggregate) = aggregates.get_mut(parent) {
                aggregate.bytes_total = aggregate.bytes_total.saturating_add(metadata.len());
                aggregate.file_count += 1;
                aggregate.direct_file_count += 1;
                if is_small {
                    aggregate.small_file_count += 1;
                    aggregate.direct_small_file_count += 1;
                    aggregate.small_bytes = aggregate.small_bytes.saturating_add(metadata.len());
                    aggregate.direct_small_bytes =
                        aggregate.direct_small_bytes.saturating_add(metadata.len());
                }
            }
        }
        root_result.files_count += 1;
        root_result.bytes_total = root_result.bytes_total.saturating_add(metadata.len());
        if is_large {
            root_result
                .large_files
                .push(file_record(path, &metadata, true));
        }
        return true;
    }
    root_result.ignored_items += 1;
    false
}

fn enter_directory(
    path: &Path,
    aggregates: &mut HashMap<PathBuf, DirectoryAggregate>,
    stack: &mut Vec<WorkItem>,
    root_result: &mut RootResult,
) -> io::Result<()> {
    let metadata = fs::symlink_metadata(path)?;
    if !metadata.is_dir() || is_link_or_reparse(&metadata) {
        root_result.ignored_items += 1;
        return Ok(());
    }
    aggregates.insert(path.to_path_buf(), DirectoryAggregate::default());
    stack.push(WorkItem::ExitDirectory(path.to_path_buf()));
    let mut children = Vec::new();
    match fs::read_dir(path) {
        Ok(entries) => {
            for entry in entries {
                match entry {
                    Ok(entry) => children.push(entry.path()),
                    Err(error) => {
                        root_result
                            .errors
                            .push(scan_error(path, "enumerate_entry", &error))
                    }
                }
            }
        }
        Err(error) => return Err(error),
    }
    for child in children.into_iter().rev() {
        stack.push(WorkItem::Inspect(child));
    }
    Ok(())
}

fn finish_directory(
    path: &Path,
    aggregates: &mut HashMap<PathBuf, DirectoryAggregate>,
    directories: &mut Vec<DirectoryRecord>,
) {
    let Some(aggregate) = aggregates.remove(path) else {
        return;
    };
    let record = DirectoryRecord {
        path: path_string(path),
        bytes_total: aggregate.bytes_total,
        file_count: aggregate.file_count,
        direct_file_count: aggregate.direct_file_count,
        directory_count: aggregate.directory_count,
        small_file_count: aggregate.small_file_count,
        direct_small_file_count: aggregate.direct_small_file_count,
        small_bytes: aggregate.small_bytes,
        direct_small_bytes: aggregate.direct_small_bytes,
    };
    if let Some(parent) = path.parent() {
        if let Some(parent_aggregate) = aggregates.get_mut(parent) {
            parent_aggregate.bytes_total = parent_aggregate
                .bytes_total
                .saturating_add(record.bytes_total);
            parent_aggregate.file_count += record.file_count;
            parent_aggregate.directory_count += record.directory_count + 1;
            parent_aggregate.small_file_count += record.small_file_count;
            parent_aggregate.small_bytes = parent_aggregate
                .small_bytes
                .saturating_add(record.small_bytes);
        }
    }
    directories.push(record);
}

fn add_volume(root: &Path, root_result: &mut RootResult) {
    match volume_info(root) {
        Ok(volume) => root_result.volume = Some(volume),
        Err(error) => root_result
            .errors
            .push(scan_error(root, "volume_stats", &error)),
    }
}

fn empty_root(root_path: String) -> RootResult {
    RootResult {
        root_path,
        root_kind: "unknown".to_string(),
        bytes_total: 0,
        files_count: 0,
        directories_count: 0,
        large_files: Vec::new(),
        directories: Vec::new(),
        small_file_folders: Vec::new(),
        volume: None,
        errors: Vec::new(),
        ignored_items: 0,
    }
}

fn file_record(path: &Path, metadata: &Metadata, is_large: bool) -> FileRecord {
    FileRecord {
        path: path_string(path),
        name: path
            .file_name()
            .map(|value| value.to_string_lossy().into_owned())
            .unwrap_or_default(),
        parent: path.parent().map(path_string).unwrap_or_default(),
        size_bytes: metadata.len(),
        mtime_unix: system_time_unix(metadata.modified().ok()),
        atime_unix: system_time_unix(metadata.accessed().ok()),
        is_large,
    }
}

fn system_time_unix(time: Option<SystemTime>) -> Option<i64> {
    time.and_then(|value| value.duration_since(UNIX_EPOCH).ok())
        .and_then(|value| i64::try_from(value.as_secs()).ok())
}

fn is_link_or_reparse(metadata: &Metadata) -> bool {
    if metadata.file_type().is_symlink() {
        return true;
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
        return metadata.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0;
    }
    #[cfg(not(windows))]
    {
        false
    }
}

fn scan_error(path: &Path, operation: &str, error: &io::Error) -> ScanError {
    ScanError {
        path: path_string(path),
        operation: operation.to_string(),
        kind: error_kind(error).to_string(),
        message: error.to_string(),
    }
}

fn error_kind(error: &io::Error) -> &'static str {
    match error.kind() {
        io::ErrorKind::PermissionDenied => "permission_denied",
        io::ErrorKind::NotFound => "not_found",
        io::ErrorKind::InvalidData => "invalid_data",
        io::ErrorKind::Unsupported => "unsupported",
        _ => "io_error",
    }
}

fn path_string(path: &Path) -> String {
    path.to_string_lossy().into_owned()
}

fn sort_large_files(a: &FileRecord, b: &FileRecord) -> std::cmp::Ordering {
    b.size_bytes
        .cmp(&a.size_bytes)
        .then_with(|| a.path.cmp(&b.path))
}

fn emit<F>(callback: &mut F, event: &str, path: Option<&str>, count: u64) -> bool
where
    F: FnMut(&ProgressEvent) -> bool,
{
    callback(&ProgressEvent {
        event: event.to_string(),
        path: path.map(str::to_string),
        count,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs::{create_dir_all, remove_dir_all, write};

    fn test_dir(name: &str) -> PathBuf {
        let path = std::env::temp_dir().join(format!("disk-monitor-{name}-{}", std::process::id()));
        let _ = remove_dir_all(&path);
        create_dir_all(&path).unwrap();
        path
    }

    #[test]
    fn aggregates_large_and_small_files_in_ancestors() {
        let root = test_dir("aggregation");
        create_dir_all(root.join("nested")).unwrap();
        write(root.join("large.bin"), vec![0u8; 10]).unwrap();
        write(root.join("nested").join("small-a.txt"), vec![0u8; 2]).unwrap();
        write(root.join("nested").join("small-b.txt"), vec![0u8; 3]).unwrap();
        let options = ScanOptions {
            paths: vec![root.to_string_lossy().into_owned()],
            large_file_threshold_bytes: 10,
            small_file_threshold_bytes: 5,
            min_small_files: 2,
            exclude_directory_names: vec![],
            follow_symlinks: false,
        };
        let result = scan_roots(&options);
        let scanned = &result.roots[0];
        assert_eq!(scanned.bytes_total, 15);
        assert_eq!(scanned.files_count, 3);
        assert_eq!(scanned.large_files[0].size_bytes, 10);
        assert_eq!(scanned.small_file_folders.len(), 1);
        assert_eq!(scanned.small_file_folders[0].small_bytes, 5);
        assert!(
            scanned.volume.is_some()
                || scanned
                    .errors
                    .iter()
                    .any(|error| error.operation == "volume_stats")
        );
        let _ = remove_dir_all(root);
    }

    #[test]
    fn applies_directory_exclusions() {
        let root = test_dir("exclusion");
        create_dir_all(root.join("node_modules")).unwrap();
        write(root.join("node_modules").join("hidden.bin"), vec![0u8; 20]).unwrap();
        write(root.join("visible.bin"), vec![0u8; 2]).unwrap();
        let options = ScanOptions {
            paths: vec![root.to_string_lossy().into_owned()],
            large_file_threshold_bytes: 10,
            small_file_threshold_bytes: 5,
            min_small_files: 1,
            exclude_directory_names: vec!["node_modules".to_string()],
            follow_symlinks: false,
        };
        let result = scan_roots(&options);
        assert_eq!(result.roots[0].files_count, 1);
        assert_eq!(result.roots[0].ignored_items, 1);
        assert!(result.roots[0].large_files.is_empty());
        let _ = remove_dir_all(root);
    }

    #[test]
    fn handles_file_and_missing_roots() {
        let root = test_dir("roots");
        let file = root.join("single.txt");
        write(&file, vec![0u8; 4]).unwrap();
        let missing = root.join("missing");
        let options = ScanOptions {
            paths: vec![
                file.to_string_lossy().into_owned(),
                missing.to_string_lossy().into_owned(),
            ],
            large_file_threshold_bytes: 4,
            small_file_threshold_bytes: 5,
            min_small_files: 1,
            exclude_directory_names: vec![],
            follow_symlinks: false,
        };
        let result = scan_roots(&options);
        assert_eq!(result.roots[0].root_kind, "file");
        assert_eq!(result.roots[0].large_files.len(), 1);
        assert_eq!(result.roots[1].root_kind, "missing");
        assert_eq!(result.roots[1].errors[0].kind, "not_found");
        let _ = remove_dir_all(root);
    }

    #[test]
    fn reports_progress_and_honors_cancellation() {
        let root = test_dir("cancel");
        write(root.join("one.txt"), vec![0u8; 1]).unwrap();
        let options = ScanOptions {
            paths: vec![root.to_string_lossy().into_owned()],
            large_file_threshold_bytes: 10,
            small_file_threshold_bytes: 5,
            min_small_files: 1,
            exclude_directory_names: vec![],
            follow_symlinks: false,
        };
        let mut events = 0;
        let result = scan_roots_with_progress(&options, |_| {
            events += 1;
            events < 3
        });
        assert!(result.cancelled);
        assert!(events >= 3);
        let _ = remove_dir_all(root);
    }
}
