use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ScanOptions {
    pub paths: Vec<String>,
    pub large_file_threshold_bytes: u64,
    pub small_file_threshold_bytes: u64,
    pub min_small_files: u64,
    pub exclude_directory_names: Vec<String>,
    #[serde(default)]
    pub follow_symlinks: bool,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct ScanResult {
    pub roots: Vec<RootResult>,
    pub errors: Vec<ScanError>,
    pub cancelled: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RootResult {
    pub root_path: String,
    pub root_kind: String,
    pub bytes_total: u64,
    pub files_count: u64,
    pub directories_count: u64,
    pub large_files: Vec<FileRecord>,
    pub directories: Vec<DirectoryRecord>,
    pub small_file_folders: Vec<SmallFileFolder>,
    pub volume: Option<VolumeInfo>,
    pub errors: Vec<ScanError>,
    pub ignored_items: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FileRecord {
    pub path: String,
    pub name: String,
    pub parent: String,
    pub size_bytes: u64,
    pub mtime_unix: Option<i64>,
    pub atime_unix: Option<i64>,
    pub is_large: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DirectoryRecord {
    pub path: String,
    pub bytes_total: u64,
    pub file_count: u64,
    pub direct_file_count: u64,
    pub directory_count: u64,
    pub small_file_count: u64,
    pub direct_small_file_count: u64,
    pub small_bytes: u64,
    pub direct_small_bytes: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SmallFileFolder {
    pub path: String,
    pub small_file_count: u64,
    pub small_bytes: u64,
    pub direct_small_file_count: u64,
    pub direct_small_bytes: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct VolumeInfo {
    pub path: String,
    pub total_bytes: u64,
    pub free_bytes: u64,
    pub used_bytes: u64,
    pub free_percent: f64,
    pub used_percent: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ScanError {
    pub path: String,
    pub operation: String,
    pub kind: String,
    pub message: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ChromeScanResult {
    pub browser: String,
    pub user_data_dir: Option<String>,
    pub profiles: Vec<ChromeProfileResult>,
    pub quota_reports: Vec<QuotaReportResult>,
    pub errors: Vec<ScanError>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ChromeProfileResult {
    pub name: String,
    pub path: String,
    pub bytes_total: u64,
    pub files_count: u64,
    pub directories_count: u64,
    pub collected_at_unix: i64,
    pub directories: Vec<ChromeDirectoryRecord>,
    pub errors: Vec<ScanError>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ChromeDirectoryRecord {
    pub relative_path: String,
    pub path: String,
    pub bytes_total: u64,
    pub files_count: u64,
    pub directories_count: u64,
    pub category: Option<String>,
    pub last_accessed_unix: Option<i64>,
    pub last_modified_unix: Option<i64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct QuotaReportResult {
    pub path: String,
    pub origins: Vec<QuotaOriginRecord>,
    pub records_seen: u64,
    pub unparsed_records: u64,
    pub errors: Vec<ScanError>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct QuotaOriginRecord {
    pub origin: String,
    pub usage_bytes: Option<u64>,
    pub last_accessed_unix: Option<i64>,
    pub last_modified_unix: Option<i64>,
    pub storage_type: Option<String>,
    pub bucket: Option<String>,
    pub use_count: Option<u64>,
    pub source_report: String,
}
