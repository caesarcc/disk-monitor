"""TOML configuration and command-line override models."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
import tomllib


@dataclass
class ScanConfig:
    paths: list[Path] = field(default_factory=list)
    large_mb: int = 200
    large_gb: float = 0
    small_limit_kb: int = 500
    min_small_files: int = 1000
    exclude: list[str] = field(default_factory=lambda: [".git", "node_modules", "__pycache__"])
    follow_symlinks: bool = False

    @property
    def large_file_threshold_bytes(self) -> int:
        if self.large_gb and self.large_gb > 0:
            return int(self.large_gb * 1024**3)
        return self.large_mb * 1024**2

    @property
    def small_file_threshold_bytes(self) -> int:
        return self.small_limit_kb * 1024


@dataclass
class ChromeConfig:
    enabled: bool = True
    user_data_dir: Path | None = None
    quota_reports: list[Path] = field(default_factory=list)
    origin_warning_mb: int = 500
    origin_inactive_mb: int = 0
    origin_inactive_days: int = 90
    profile_warning_gb: int = 5
    profile_critical_gb: int = 10
    auto_quota_collection: bool = True
    cdp_url: str | None = None
    quota_fallback_dir: Path = Path("dados-locais/quota-reports")


@dataclass
class EdgeConfig:
    enabled: bool = False
    user_data_dir: Path | None = None


@dataclass
class OutputConfig:
    report_dir: Path = Path("relatorios")
    log_dir: Path = Path("logs")
    html_top: int = 100
    history_top: int = 30
    generate_csv: bool = False
    generate_json: bool = False
    generate_html: bool = True
    theme: str = "light"


@dataclass
class HistoryConfig:
    enabled: bool = True
    database: Path = Path("data/monitor.db")
    read_cleanup_jsonl: bool = True
    cleanup_dir: Path = Path("logs")
    retention_days: int = 30


@dataclass
class PrivacyConfig:
    mask_user_name_in_html: bool = False


@dataclass
class MonitorConfig:
    scan: ScanConfig = field(default_factory=ScanConfig)
    chrome: ChromeConfig = field(default_factory=ChromeConfig)
    edge: EdgeConfig = field(default_factory=EdgeConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    history: HistoryConfig = field(default_factory=HistoryConfig)
    privacy: PrivacyConfig = field(default_factory=PrivacyConfig)
    config_path: Path | None = None


def load_config(path: str | Path | None = None) -> MonitorConfig:
    config_path = Path(path) if path else _default_config_path()
    if config_path is None or not config_path.exists():
        config = MonitorConfig()
        config.config_path = None
        _validate(config)
        return config
    try:
        with config_path.open("rb") as stream:
            raw = tomllib.load(stream)
    except tomllib.TOMLDecodeError as error:
        raise ValueError(
            f"configuração TOML inválida em '{config_path}' "
            f"(linha {error.lineno}, coluna {error.colno}): {error.msg}"
        ) from error
    base = config_path.resolve().parent
    config = _from_mapping(raw, base)
    config.config_path = config_path.resolve()
    _validate(config)
    return config


def config_to_dict(config: MonitorConfig) -> dict[str, Any]:
    value = asdict(config)
    return _stringify_paths(value)


def _default_config_path() -> Path | None:
    candidate = Path.cwd() / "config.toml"
    return candidate if candidate.exists() else None


def _from_mapping(raw: dict[str, Any], base: Path) -> MonitorConfig:
    scan_raw = raw.get("scan", {})
    chrome_raw = raw.get("chrome", {})
    edge_raw = raw.get("edge", {})
    output_raw = raw.get("output", {})
    history_raw = raw.get("history", {})
    privacy_raw = raw.get("privacy", {})

    paths = [_resolve(base, value) for value in scan_raw.get("paths", [])]
    user_data = chrome_raw.get("user_data_dir", "")
    user_data_path = _resolve(base, user_data) if user_data else None
    quota_reports = [_resolve(base, value) for value in chrome_raw.get("quota_reports", [])]
    log_dir = _resolve(base, output_raw.get("log_dir", "./logs"))
    return MonitorConfig(
        scan=ScanConfig(
            paths=paths,
            large_mb=int(scan_raw.get("large_mb", 200)),
            large_gb=float(scan_raw.get("large_gb", 0)),
            small_limit_kb=int(scan_raw.get("small_limit_kb", 500)),
            min_small_files=int(scan_raw.get("min_small_files", 1000)),
            exclude=[str(value) for value in scan_raw.get("exclude", [".git", "node_modules", "__pycache__"])],
            follow_symlinks=bool(scan_raw.get("follow_symlinks", False)),
        ),
        chrome=ChromeConfig(
            enabled=bool(chrome_raw.get("enabled", True)),
            user_data_dir=user_data_path,
            quota_reports=quota_reports,
            origin_warning_mb=int(chrome_raw.get("origin_warning_mb", 500)),
            origin_inactive_mb=int(chrome_raw.get("origin_inactive_mb", 0)),
            origin_inactive_days=int(chrome_raw.get("origin_inactive_days", 90)),
            profile_warning_gb=int(chrome_raw.get("profile_warning_gb", 5)),
            profile_critical_gb=int(chrome_raw.get("profile_critical_gb", 10)),
            auto_quota_collection=bool(chrome_raw.get("auto_quota_collection", True)),
            cdp_url=str(chrome_raw.get("cdp_url")) if chrome_raw.get("cdp_url") else None,
            quota_fallback_dir=_resolve(base, chrome_raw.get("quota_fallback_dir", "./dados-locais/quota-reports")),
        ),
        edge=EdgeConfig(
            enabled=bool(edge_raw.get("enabled", False)),
            user_data_dir=_resolve(base, edge_raw.get("user_data_dir", "")) if edge_raw.get("user_data_dir") else None,
        ),
        output=OutputConfig(
            report_dir=_resolve(base, output_raw.get("report_dir", "./relatorios")),
            log_dir=log_dir,
            html_top=int(output_raw.get("html_top", 100)),
            history_top=int(output_raw.get("history_top", 30)),
            generate_csv=bool(output_raw.get("generate_csv", False)),
            generate_json=bool(output_raw.get("generate_json", False)),
            generate_html=bool(output_raw.get("generate_html", True)),
            theme=str(output_raw.get("theme", "light")),
        ),
        history=HistoryConfig(
            enabled=bool(history_raw.get("enabled", True)),
            database=_resolve(base, history_raw.get("database", "./data/monitor.db")),
            read_cleanup_jsonl=bool(history_raw.get("read_cleanup_jsonl", True)),
            cleanup_dir=_resolve(base, history_raw.get("cleanup_dir", str(log_dir))),
            retention_days=int(history_raw.get("retention_days", 30)),
        ),
        privacy=PrivacyConfig(
            mask_user_name_in_html=bool(privacy_raw.get("mask_user_name_in_html", False))
        ),
    )


def _resolve(base: Path, value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (base / path).resolve()


def _validate(config: MonitorConfig) -> None:
    scan = config.scan
    if scan.large_mb <= 0 or scan.large_gb < 0:
        raise ValueError("scan.large_mb must be positive and scan.large_gb cannot be negative")
    if scan.small_limit_kb <= 0 or scan.min_small_files < 0:
        raise ValueError("scan.small_limit_kb must be positive and min_small_files cannot be negative")
    if scan.follow_symlinks:
        raise ValueError("scan.follow_symlinks must remain false in the first version")
    if config.output.html_top < 0 or config.output.history_top < 0:
        raise ValueError("output limits cannot be negative")
    if config.output.theme not in {"light", "dark"}:
        raise ValueError("output.theme must be 'light' or 'dark'")
    if config.history.retention_days <= 0:
        raise ValueError("history.retention_days must be positive")
    if config.chrome.origin_warning_mb <= 0 or config.chrome.origin_inactive_mb < 0 or config.chrome.origin_inactive_days < 0:
        raise ValueError("Chrome origin thresholds are invalid")
    if config.chrome.profile_warning_gb <= 0 or config.chrome.profile_critical_gb <= 0:
        raise ValueError("Chrome profile thresholds must be positive")


def _stringify_paths(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {key: _stringify_paths(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_stringify_paths(item) for item in value]
    return value
