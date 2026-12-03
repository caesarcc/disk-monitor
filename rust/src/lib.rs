//! Read-only filesystem engine. Python bindings are intentionally deferred to
//! Phase 2; this crate first establishes and tests the filesystem contract.

pub mod chrome;
pub mod models;
mod python;
pub mod scanner;

pub use models::{ScanOptions, ScanResult};
pub use scanner::{scan_roots, scan_roots_with_progress, ProgressEvent};
