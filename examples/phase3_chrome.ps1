param(
    [string]$UserDataDir = "",
    [string]$QuotaReport = ""
)

$env:PYTHONUTF8 = "1"
$arguments = @("examples/phase3_chrome.py")
if (-not [string]::IsNullOrWhiteSpace($UserDataDir)) {
    $arguments += @("--user-data-dir", $UserDataDir)
}
if (-not [string]::IsNullOrWhiteSpace($QuotaReport)) {
    $arguments += @("--quota-report", $QuotaReport)
}
python @arguments
