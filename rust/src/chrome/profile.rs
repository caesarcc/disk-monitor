use super::quota::parse_quota_report;
use crate::models::{
    ChromeDirectoryRecord, ChromeProfileResult, ChromeScanResult, ScanError, ScanOptions,
};
use crate::scanner::scan_roots;
use std::env;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

const INTERESTING_DIRECTORIES: &[&str] = &[
    "Cache",
    "Code Cache",
    "GPUCache",
    "Service Worker",
    "IndexedDB",
    "Local Storage",
    "Session Storage",
    "Storage",
    "File System",
];

pub fn scan_chrome(user_data_dir: Option<&Path>, quota_reports: &[String]) -> ChromeScanResult {
    scan_browser(user_data_dir, quota_reports, "chrome")
}

pub fn scan_edge(user_data_dir: Option<&Path>) -> ChromeScanResult {
    scan_browser(user_data_dir, &[], "edge")
}

fn scan_browser(
    user_data_dir: Option<&Path>,
    quota_reports: &[String],
    browser: &str,
) -> ChromeScanResult {
    let selected_dir = user_data_dir
        .map(Path::to_path_buf)
        .or_else(|| default_user_data_dir(browser));
    let user_data_string = selected_dir.as_ref().map(|path| path_string(path));
    let mut result = ChromeScanResult {
        browser: browser.to_string(),
        user_data_dir: user_data_string,
        profiles: Vec::new(),
        quota_reports: Vec::new(),
        errors: Vec::new(),
    };

    if let Some(path) = selected_dir.as_ref() {
        match discover_profiles(path) {
            Ok(profile_paths) => {
                for profile_path in profile_paths {
                    result.profiles.push(scan_profile(&profile_path));
                }
            }
            Err(error) => result
                .errors
                .push(scan_error(path, "discover_profiles", &error)),
        }
    } else {
        result.errors.push(ScanError {
            path: String::new(),
            operation: "detect_user_data_dir".to_string(),
            kind: "not_found".to_string(),
            message: "Chrome user data directory could not be detected".to_string(),
        });
    }

    for report in quota_reports {
        result
            .quota_reports
            .push(parse_quota_report(Path::new(report)));
    }
    result
}

fn default_user_data_dir(browser: &str) -> Option<PathBuf> {
    #[cfg(windows)]
    {
        let base = env::var_os("LOCALAPPDATA").map(PathBuf::from)?;
        return Some(if browser == "edge" {
            base.join("Microsoft").join("Edge").join("User Data")
        } else {
            base.join("Google").join("Chrome").join("User Data")
        });
    }
    #[cfg(target_os = "macos")]
    {
        return env::var_os("HOME").map(PathBuf::from).map(|path| {
            if browser == "edge" {
                path.join("Library/Application Support/Microsoft Edge")
            } else {
                path.join("Library/Application Support/Google/Chrome")
            }
        });
    }
    #[cfg(all(unix, not(target_os = "macos")))]
    {
        return env::var_os("HOME").map(PathBuf::from).map(|path| {
            if browser == "edge" {
                path.join(".config/microsoft-edge")
            } else {
                path.join(".config/google-chrome")
            }
        });
    }
    #[allow(unreachable_code)]
    None
}

fn discover_profiles(user_data_dir: &Path) -> io::Result<Vec<PathBuf>> {
    let mut profiles = Vec::new();
    for entry in fs::read_dir(user_data_dir)? {
        let entry = entry?;
        let path = entry.path();
        let metadata = fs::symlink_metadata(&path)?;
        if metadata.is_dir() && !metadata.file_type().is_symlink() {
            if let Some(name) = path.file_name().and_then(|value| value.to_str()) {
                if is_profile_name(name) {
                    profiles.push(path);
                }
            }
        }
    }
    profiles.sort_by(|a, b| path_string(a).cmp(&path_string(b)));
    Ok(profiles)
}

fn is_profile_name(name: &str) -> bool {
    name == "Default"
        || name
            .strip_prefix("Profile ")
            .map(|suffix| {
                !suffix.is_empty() && suffix.chars().all(|character| character.is_ascii_digit())
            })
            .unwrap_or(false)
}

fn scan_profile(profile_path: &Path) -> ChromeProfileResult {
    let profile_name = profile_path
        .file_name()
        .map(|value| value.to_string_lossy().into_owned())
        .unwrap_or_default();
    let scan = scan_roots(&ScanOptions {
        paths: vec![path_string(profile_path)],
        large_file_threshold_bytes: u64::MAX,
        small_file_threshold_bytes: 0,
        min_small_files: u64::MAX,
        exclude_directory_names: Vec::new(),
        follow_symlinks: false,
    });
    let root = scan.roots.into_iter().next();
    let mut errors = scan.errors;
    let (bytes_total, files_count, directories_count, directories) = if let Some(root) = root {
        errors.extend(root.errors.clone());
        let directories = root
            .directories
            .iter()
            .filter_map(|directory| chrome_directory_record(profile_path, directory))
            .collect();
        (
            root.bytes_total,
            root.files_count,
            root.directories_count,
            directories,
        )
    } else {
        (0, 0, 0, Vec::new())
    };
    let mut directories: Vec<ChromeDirectoryRecord> = directories;
    directories.sort_by(|a, b| {
        b.bytes_total
            .cmp(&a.bytes_total)
            .then_with(|| a.relative_path.cmp(&b.relative_path))
    });
    ChromeProfileResult {
        name: profile_name,
        path: path_string(profile_path),
        bytes_total,
        files_count,
        directories_count,
        collected_at_unix: now_unix(),
        directories,
        errors,
    }
}

fn chrome_directory_record(
    profile_path: &Path,
    directory: &crate::models::DirectoryRecord,
) -> Option<ChromeDirectoryRecord> {
    let path = Path::new(&directory.path);
    let relative = path.strip_prefix(profile_path).ok()?;
    let mut components = relative.components();
    let first = components
        .next()?
        .as_os_str()
        .to_string_lossy()
        .into_owned();
    if components.next().is_some() {
        return None;
    }
    Some(ChromeDirectoryRecord {
        relative_path: relative.to_string_lossy().into_owned(),
        path: directory.path.clone(),
        bytes_total: directory.bytes_total,
        files_count: directory.file_count,
        directories_count: directory.directory_count,
        category: category_for(&first),
        last_accessed_unix: fs::metadata(path)
            .ok()
            .and_then(|metadata| metadata.accessed().ok())
            .and_then(system_time_to_unix),
        last_modified_unix: fs::metadata(path)
            .ok()
            .and_then(|metadata| metadata.modified().ok())
            .and_then(system_time_to_unix),
    })
}

fn category_for(name: &str) -> Option<String> {
    INTERESTING_DIRECTORIES
        .iter()
        .find(|candidate| **candidate == name)
        .map(|value| (*value).to_string())
}

fn now_unix() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .ok()
        .and_then(|duration| i64::try_from(duration.as_secs()).ok())
        .unwrap_or(0)
}

fn system_time_to_unix(value: SystemTime) -> Option<i64> {
    value
        .duration_since(UNIX_EPOCH)
        .ok()
        .and_then(|duration| i64::try_from(duration.as_secs()).ok())
}

fn path_string(path: &Path) -> String {
    path.to_string_lossy().into_owned()
}

fn scan_error(path: &Path, operation: &str, error: &io::Error) -> ScanError {
    ScanError {
        path: path_string(path),
        operation: operation.to_string(),
        kind: match error.kind() {
            io::ErrorKind::NotFound => "not_found",
            io::ErrorKind::PermissionDenied => "permission_denied",
            _ => "io_error",
        }
        .to_string(),
        message: error.to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs::{create_dir_all, remove_dir_all, write};

    #[test]
    fn detects_profiles_and_ranks_interesting_directories() {
        let root = env::temp_dir().join(format!("chrome-phase3-{}", std::process::id()));
        let _ = remove_dir_all(&root);
        create_dir_all(root.join("Default").join("Cache")).unwrap();
        create_dir_all(root.join("Profile 1").join("IndexedDB")).unwrap();
        create_dir_all(root.join("Not a profile")).unwrap();
        write(
            root.join("Default").join("Cache").join("cache.bin"),
            vec![0u8; 10],
        )
        .unwrap();
        write(
            root.join("Profile 1").join("IndexedDB").join("db"),
            vec![0u8; 4],
        )
        .unwrap();
        let result = scan_chrome(Some(&root), &[]);
        assert_eq!(result.profiles.len(), 2);
        assert_eq!(result.profiles[0].name, "Default");
        assert_eq!(
            result.profiles[0].directories[0].category.as_deref(),
            Some("Cache")
        );
        let _ = remove_dir_all(root);
    }
}
