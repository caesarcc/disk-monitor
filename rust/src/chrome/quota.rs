use crate::models::{QuotaOriginRecord, QuotaReportResult, ScanError};
use std::fs;
use std::io;
use std::path::Path;

pub fn parse_quota_report(path: &Path) -> QuotaReportResult {
    let path_string = path.to_string_lossy().into_owned();
    let html = match fs::read_to_string(path) {
        Ok(content) => content,
        Err(error) => {
            return QuotaReportResult {
                path: path_string.clone(),
                origins: Vec::new(),
                records_seen: 0,
                unparsed_records: 0,
                errors: vec![scan_error(path, "read_quota_report", &error)],
            }
        }
    };
    parse_quota_html(&html, &path_string)
}

fn parse_quota_html(html: &str, source_report: &str) -> QuotaReportResult {
    let rows = extract_rows(html);
    let Some(header) = rows.iter().find(|row| is_usage_header(row)) else {
        return QuotaReportResult {
            path: source_report.to_string(),
            origins: Vec::new(),
            records_seen: 0,
            unparsed_records: 0,
            errors: vec![ScanError {
                path: source_report.to_string(),
                operation: "parse_quota_html".to_string(),
                kind: "invalid_data".to_string(),
                message: "quota usage table header was not found".to_string(),
            }],
        };
    };

    let origin_index = header
        .iter()
        .position(|cell| normalized(cell) == "storage key")
        .unwrap_or(0);
    let bucket_index = header.iter().position(|cell| normalized(cell) == "bucket");
    let usage_index = header.iter().position(|cell| {
        let value = normalized(cell);
        value == "usage (b)" || value == "usage"
    });
    let use_count_index = header
        .iter()
        .position(|cell| normalized(cell) == "use count");
    let accessed_index = header
        .iter()
        .position(|cell| normalized(cell) == "last accessed");
    let modified_index = header
        .iter()
        .position(|cell| normalized(cell) == "last modified");

    let header_position = rows
        .iter()
        .position(|row| std::ptr::eq(row, header))
        .unwrap_or(0);
    let mut origins = Vec::new();
    let mut records_seen = 0;
    let mut unparsed_records = 0;
    for row in rows.iter().skip(header_position + 1) {
        if row.iter().all(|cell| cell.trim().is_empty()) || is_usage_header(row) {
            continue;
        }
        let Some(origin) = row
            .get(origin_index)
            .map(|value| value.trim())
            .filter(|value| !value.is_empty())
        else {
            continue;
        };
        records_seen += 1;
        let mut row_unparsed = false;
        let usage_text = usage_index
            .and_then(|index| row.get(index))
            .map(String::as_str);
        let usage_bytes = match usage_text {
            Some(value) if !value.trim().is_empty() => match parse_human_bytes(value) {
                Some(bytes) => Some(bytes),
                None => {
                    row_unparsed = true;
                    None
                }
            },
            _ => {
                row_unparsed = true;
                None
            }
        };
        let bucket = bucket_index
            .and_then(|index| row.get(index))
            .map(|value| value.trim())
            .filter(|value| !value.is_empty())
            .map(str::to_string);
        let use_count = use_count_index
            .and_then(|index| row.get(index))
            .and_then(|value| {
                let value = value.trim();
                if value.is_empty() {
                    None
                } else {
                    match value.parse::<u64>() {
                        Ok(parsed) => Some(parsed),
                        Err(_) => {
                            row_unparsed = true;
                            None
                        }
                    }
                }
            });
        let last_accessed_unix = parse_optional_date(row, accessed_index, &mut row_unparsed);
        let last_modified_unix = parse_optional_date(row, modified_index, &mut row_unparsed);
        if row_unparsed {
            unparsed_records += 1;
        }
        origins.push(QuotaOriginRecord {
            origin: origin.to_string(),
            usage_bytes,
            last_accessed_unix,
            last_modified_unix,
            storage_type: bucket.clone(),
            bucket,
            use_count,
            source_report: source_report.to_string(),
        });
    }
    QuotaReportResult {
        path: source_report.to_string(),
        origins,
        records_seen,
        unparsed_records,
        errors: Vec::new(),
    }
}

fn parse_optional_date(
    row: &[String],
    index: Option<usize>,
    row_unparsed: &mut bool,
) -> Option<i64> {
    let value = index.and_then(|index| row.get(index)).map(String::as_str)?;
    if value.trim().is_empty() {
        return None;
    }
    match parse_date(value) {
        Some(timestamp) => Some(timestamp),
        None => {
            *row_unparsed = true;
            None
        }
    }
}

fn is_usage_header(row: &[String]) -> bool {
    row.iter().any(|cell| normalized(cell) == "storage key")
        && row.iter().any(|cell| {
            let value = normalized(cell);
            value == "usage (b)" || value == "usage"
        })
}

fn normalized(value: &str) -> String {
    value
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase()
}

fn extract_rows(html: &str) -> Vec<Vec<String>> {
    let lower = html.to_ascii_lowercase();
    let mut rows = Vec::new();
    let mut position = 0;
    while let Some(relative_start) = lower[position..].find("<tr") {
        let start = position + relative_start;
        let Some(open_end_relative) = lower[start..].find('>') else {
            break;
        };
        let content_start = start + open_end_relative + 1;
        let Some(close_relative) = lower[content_start..].find("</tr") else {
            break;
        };
        let content_end = content_start + close_relative;
        rows.push(extract_cells(&html[content_start..content_end]));
        position = content_end + 4;
    }
    rows
}

fn extract_cells(row: &str) -> Vec<String> {
    let lower = row.to_ascii_lowercase();
    let mut cells = Vec::new();
    let mut position = 0;
    while position < row.len() {
        let td = lower[position..].find("<td");
        let th = lower[position..].find("<th");
        let Some((relative_start, tag_length, close_tag)) = next_cell_start(td, th) else {
            break;
        };
        let start = position + relative_start;
        let Some(open_end_relative) = lower[start..].find('>') else {
            break;
        };
        let content_start = start + open_end_relative + 1;
        let Some(close_relative) = lower[content_start..].find(close_tag) else {
            break;
        };
        let content_end = content_start + close_relative;
        cells.push(clean_cell(&row[content_start..content_end]));
        position = content_end + close_tag.len();
        let _ = tag_length;
    }
    cells
}

fn next_cell_start(td: Option<usize>, th: Option<usize>) -> Option<(usize, usize, &'static str)> {
    match (td, th) {
        (Some(td), Some(th)) if td <= th => Some((td, 3, "</td>")),
        (Some(td), _) => Some((td, 3, "</td>")),
        (_, Some(th)) => Some((th, 3, "</th>")),
        _ => None,
    }
}

fn clean_cell(value: &str) -> String {
    let mut text = String::with_capacity(value.len());
    let mut inside_tag = false;
    for character in value.chars() {
        match character {
            '<' => inside_tag = true,
            '>' if inside_tag => inside_tag = false,
            _ if !inside_tag => text.push(character),
            _ => {}
        }
    }
    decode_entities(text.trim())
}

fn decode_entities(value: &str) -> String {
    let mut output = String::new();
    let mut remaining = value;
    while let Some(start) = remaining.find('&') {
        output.push_str(&remaining[..start]);
        let Some(end_relative) = remaining[start..].find(';') else {
            output.push_str(&remaining[start..]);
            return output;
        };
        let end = start + end_relative;
        let entity = &remaining[start + 1..end];
        if let Some(decoded) = decode_entity(entity) {
            output.push(decoded);
        } else {
            output.push_str(&remaining[start..=end]);
        }
        remaining = &remaining[end + 1..];
    }
    output.push_str(remaining);
    output
}

fn decode_entity(entity: &str) -> Option<char> {
    match entity {
        "amp" => Some('&'),
        "lt" => Some('<'),
        "gt" => Some('>'),
        "quot" => Some('"'),
        "apos" | "#39" => Some('\''),
        "nbsp" => Some(' '),
        value if value.starts_with("#x") => u32::from_str_radix(&value[2..], 16)
            .ok()
            .and_then(char::from_u32),
        value if value.starts_with('#') => value[1..].parse::<u32>().ok().and_then(char::from_u32),
        _ => None,
    }
}

fn parse_human_bytes(value: &str) -> Option<u64> {
    let mut parts = value.split_whitespace();
    let number = parts.next()?.replace(',', ".");
    let unit = parts.next().unwrap_or("B").to_ascii_uppercase();
    let multiplier = match unit.as_str() {
        "B" => 1.0,
        "KB" | "KIB" => 1024.0,
        "MB" | "MIB" => 1024.0 * 1024.0,
        "GB" | "GIB" => 1024.0 * 1024.0 * 1024.0,
        "TB" | "TIB" => 1024.0 * 1024.0 * 1024.0 * 1024.0,
        _ => return None,
    };
    let parsed = number.parse::<f64>().ok()? * multiplier;
    if parsed.is_finite() && parsed >= 0.0 && parsed <= u64::MAX as f64 {
        Some(parsed.round() as u64)
    } else {
        None
    }
}

fn parse_date(value: &str) -> Option<i64> {
    let value = value.trim();
    if value.contains('/') {
        parse_chrome_date(value)
    } else {
        parse_iso_date(value)
    }
}

fn parse_chrome_date(value: &str) -> Option<i64> {
    let (date_part, rest) = value.split_once(',')?;
    let date_parts: Vec<_> = date_part.trim().split('/').collect();
    if date_parts.len() != 3 {
        return None;
    }
    let month = date_parts[0].parse::<u32>().ok()?;
    let day = date_parts[1].parse::<u32>().ok()?;
    let year = date_parts[2].parse::<i64>().ok()?;
    let mut time_parts = rest.trim().split_whitespace();
    let clock: Vec<_> = time_parts.next()?.split(':').collect();
    if clock.len() != 3 {
        return None;
    }
    let mut hour = clock[0].parse::<i64>().ok()?;
    let minute = clock[1].parse::<i64>().ok()?;
    let second = clock[2].parse::<i64>().ok()?;
    let period = time_parts.next()?.to_ascii_uppercase();
    if period == "AM" && hour == 12 {
        hour = 0;
    } else if period == "PM" && hour < 12 {
        hour += 12;
    }
    let timezone = time_parts.next().unwrap_or("UTC");
    timestamp(
        year,
        month,
        day,
        hour,
        minute,
        second,
        parse_timezone(timezone)?,
    )
}

fn parse_iso_date(value: &str) -> Option<i64> {
    let (date, time_and_zone) = value.split_once('T')?;
    let date_parts: Vec<_> = date.split('-').collect();
    if date_parts.len() != 3 {
        return None;
    }
    let time_zone = time_and_zone.trim_end_matches('Z');
    let (clock, offset) = if let Some(index) = time_zone.rfind(['+', '-']) {
        (&time_zone[..index], parse_timezone(&time_zone[index..])?)
    } else {
        (time_zone, 0)
    };
    let clock_parts: Vec<_> = clock.split(':').collect();
    if clock_parts.len() < 3 {
        return None;
    }
    timestamp(
        date_parts[0].parse().ok()?,
        date_parts[1].parse().ok()?,
        date_parts[2].parse().ok()?,
        clock_parts[0].parse().ok()?,
        clock_parts[1].parse().ok()?,
        clock_parts[2].split('.').next()?.parse().ok()?,
        offset,
    )
}

fn parse_timezone(value: &str) -> Option<i64> {
    let value = value
        .strip_prefix("GMT")
        .or_else(|| value.strip_prefix("UTC"))
        .unwrap_or(value);
    if value.is_empty() {
        return Some(0);
    }
    let sign = if value.starts_with('-') { -1 } else { 1 };
    let value = value.trim_start_matches(['+', '-']);
    let parts: Vec<_> = value.split(':').collect();
    let hours = parts.first()?.parse::<i64>().ok()?;
    let minutes = parts.get(1).unwrap_or(&"0").parse::<i64>().ok()?;
    Some(sign * (hours * 3600 + minutes * 60))
}

fn timestamp(
    year: i64,
    month: u32,
    day: u32,
    hour: i64,
    minute: i64,
    second: i64,
    timezone_offset: i64,
) -> Option<i64> {
    if !(1..=12).contains(&month)
        || !(1..=31).contains(&day)
        || !(0..=23).contains(&hour)
        || !(0..=59).contains(&minute)
        || !(0..=60).contains(&second)
    {
        return None;
    }
    Some(
        days_from_civil(year, month, day) * 86_400 + hour * 3600 + minute * 60 + second
            - timezone_offset,
    )
}

fn days_from_civil(year: i64, month: u32, day: u32) -> i64 {
    let year = year - i64::from(month <= 2);
    let era = (if year >= 0 { year } else { year - 399 }) / 400;
    let year_of_era = year - era * 400;
    let month_adjusted = i64::from(month) + if month > 2 { -3 } else { 9 };
    let day_of_year = (153 * month_adjusted + 2) / 5 + i64::from(day) - 1;
    let day_of_era = year_of_era * 365 + year_of_era / 4 - year_of_era / 100 + day_of_year;
    era * 146_097 + day_of_era - 719_468
}

fn scan_error(path: &Path, operation: &str, error: &io::Error) -> ScanError {
    ScanError {
        path: path.to_string_lossy().into_owned(),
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

    #[test]
    fn parses_anonymized_quota_shape_and_missing_fields() {
        let html = r#"
            <table><tr><th>Storage Key</th><th>Bucket</th><th>Usage (B)</th>
            <th>Use Count</th><th>Last Accessed</th><th>Last Modified</th></tr>
            <tr><td>https://example.invalid/</td><td>_default</td><td>1.50 MB</td>
            <td>7</td><td>01/15/2026, 10:20:30 AM GMT-3</td><td></td></tr>
            <tr><td>https://broken.invalid/</td><td>temp</td><td>bad-size</td>
            <td>nope</td><td>not-a-date</td><td></td></tr></table>
        "#;
        let result = parse_quota_html(html, "fixture.html");
        assert_eq!(result.records_seen, 2);
        assert_eq!(result.origins.len(), 2);
        assert_eq!(result.origins[0].usage_bytes, Some(1_572_864));
        assert!(result.origins[0].last_accessed_unix.is_some());
        assert_eq!(result.unparsed_records, 1);
    }

    #[test]
    fn supports_iso_dates_and_binary_units() {
        assert_eq!(parse_human_bytes("2 GiB"), Some(2 * 1024 * 1024 * 1024));
        assert!(parse_date("2026-01-15T13:20:30Z").is_some());
        assert!(parse_date("2026-01-15T13:20:30-03:00").is_some());
    }
}
