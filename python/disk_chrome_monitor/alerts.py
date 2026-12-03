"""Non-destructive alert and snapshot comparison rules."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def build_alerts(result: dict[str, Any], config: Any) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    now = int(datetime.now(timezone.utc).timestamp())
    chrome = result.get("chrome", {})
    for profile in chrome.get("profiles", []):
        size_gb = profile.get("bytes_total", 0) / 1024**3
        if size_gb >= config.chrome.profile_critical_gb:
            alerts.append(_alert("critical", "chrome_profile_size", profile["path"], f"Perfil Chrome acima de {config.chrome.profile_critical_gb} GiB"))
        elif size_gb >= config.chrome.profile_warning_gb:
            alerts.append(_alert("warning", "chrome_profile_size", profile["path"], f"Perfil Chrome acima de {config.chrome.profile_warning_gb} GiB"))
        for directory in profile.get("directories", []):
            if directory.get("bytes_total", 0) >= 1024**3:
                alerts.append(_alert("warning", "chrome_directory_size", directory["path"], "Diretório Chrome acima de 1 GiB"))
    for report in chrome.get("quota_reports", []):
        for origin in report.get("origins", []):
            usage = origin.get("usage_bytes")
            if usage is not None and usage >= config.chrome.origin_warning_mb * 1024**2:
                alerts.append(_alert("warning", "chrome_origin_size", origin["origin"], "Origem acima do limite configurado"))
            accessed = origin.get("last_accessed_unix")
            if (
                usage is not None
                and usage >= config.chrome.origin_inactive_mb * 1024**2
                and accessed is not None
                and now - accessed > config.chrome.origin_inactive_days * 86400
            ):
                alerts.append(_alert("review", "chrome_origin_inactive", origin["origin"], "Origem sem acesso recente"))
    for root in result.get("disk", {}).get("roots", []):
        volume = root.get("volume")
        if not volume:
            continue
        if volume.get("free_percent", 100) < 15:
            alerts.append(_alert("critical", "volume_free_space", root["root_path"], "Volume com menos de 15% livre"))
        elif volume.get("free_percent", 100) < 25:
            alerts.append(_alert("warning", "volume_free_space", root["root_path"], "Volume com menos de 25% livre"))
    for root in result.get("disk", {}).get("roots", []):
        for folder in root.get("small_file_folders", []):
            alerts.append(_alert("info", "many_small_files", folder["path"], "Pasta com muitos arquivos pequenos"))
    return alerts


def compare_with_previous(current: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    if not previous:
        return {"available": False, "roots": [], "directories": [], "chrome_profiles": [], "chrome_directories": [], "origins": []}
    previous_roots = {item["root_path"]: item for item in previous.get("disk", {}).get("roots", [])}
    roots = []
    for item in current.get("disk", {}).get("roots", []):
        before = previous_roots.get(item["root_path"])
        roots.append({"path": item["root_path"], "before_bytes": before.get("bytes_total") if before else None, "after_bytes": item.get("bytes_total", 0), "delta_bytes": item.get("bytes_total", 0) - before.get("bytes_total", 0) if before else None})
    previous_directories = {item["path"]: item for item in previous.get("disk", {}).get("directories", [])}
    directories = []
    for root in current.get("disk", {}).get("roots", []):
        for item in root.get("directories", []):
            before = previous_directories.get(item["path"])
            directories.append({"path": item["path"], "before_bytes": before.get("bytes_total") if before else None, "after_bytes": item.get("bytes_total", 0), "delta_bytes": item.get("bytes_total", 0) - before.get("bytes_total", 0) if before else None})
    previous_profiles = {item["path"]: item for item in previous.get("chrome", {}).get("profiles", [])}
    profiles = []
    for item in current.get("chrome", {}).get("profiles", []):
        before = previous_profiles.get(item["path"])
        profiles.append({"path": item["path"], "before_bytes": before.get("bytes_total") if before else None, "after_bytes": item.get("bytes_total", 0), "delta_bytes": item.get("bytes_total", 0) - before.get("bytes_total", 0) if before else None})
    previous_chrome_directories = {(item["profile_path"], item["relative_path"]): item for item in previous.get("chrome", {}).get("directories", [])}
    chrome_directories = []
    for profile in current.get("chrome", {}).get("profiles", []):
        for item in profile.get("directories", []):
            key = (profile["path"], item["relative_path"])
            before = previous_chrome_directories.get(key)
            chrome_directories.append({"profile_path": profile["path"], "relative_path": item["relative_path"], "before_bytes": before.get("bytes_total") if before else None, "after_bytes": item.get("bytes_total", 0), "delta_bytes": item.get("bytes_total", 0) - before.get("bytes_total", 0) if before else None})
    previous_origins = {(item["origin"], item.get("storage_type")): item for item in previous.get("chrome", {}).get("origins", [])}
    origins = []
    for report in current.get("chrome", {}).get("quota_reports", []):
        for item in report.get("origins", []):
            before = previous_origins.get((item["origin"], item.get("storage_type")))
            after_bytes = item.get("usage_bytes")
            before_bytes = before.get("usage_bytes") if before else None
            origins.append({"origin": item["origin"], "storage_type": item.get("storage_type"), "before_bytes": before_bytes, "after_bytes": after_bytes, "delta_bytes": after_bytes - before_bytes if after_bytes is not None and before_bytes is not None else None})
    return {"available": True, "roots": roots, "directories": directories, "chrome_profiles": profiles, "chrome_directories": chrome_directories, "origins": origins}


def _alert(level: str, rule: str, subject: str, message: str) -> dict[str, Any]:
    return {"level": level, "rule": rule, "subject": subject, "message": message}
