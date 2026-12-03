use crate::models::VolumeInfo;
use std::io;
use std::path::Path;

pub fn volume_info(path: &Path) -> io::Result<VolumeInfo> {
    #[cfg(windows)]
    {
        use std::iter;
        use std::os::windows::ffi::OsStrExt;
        use windows_sys::Win32::Storage::FileSystem::GetDiskFreeSpaceExW;

        let wide_path: Vec<u16> = path
            .as_os_str()
            .encode_wide()
            .chain(iter::once(0))
            .collect();
        let mut free_for_user = 0u64;
        let mut total = 0u64;
        let mut free = 0u64;
        let ok = unsafe {
            GetDiskFreeSpaceExW(
                wide_path.as_ptr(),
                &mut free_for_user,
                &mut total,
                &mut free,
            )
        };
        if ok == 0 {
            return Err(io::Error::last_os_error());
        }
        let used = total.saturating_sub(free);
        let free_percent = if total == 0 {
            0.0
        } else {
            round_percent(free as f64 * 100.0 / total as f64)
        };
        let used_percent = if total == 0 {
            0.0
        } else {
            round_percent(used as f64 * 100.0 / total as f64)
        };
        return Ok(VolumeInfo {
            path: path.to_string_lossy().into_owned(),
            total_bytes: total,
            free_bytes: free,
            used_bytes: used,
            free_percent,
            used_percent,
        });
    }

    #[cfg(not(windows))]
    {
        let _ = path;
        Err(io::Error::new(
            io::ErrorKind::Unsupported,
            "volume statistics are currently implemented for Windows",
        ))
    }
}

fn round_percent(value: f64) -> f64 {
    (value * 100.0).round() / 100.0
}
