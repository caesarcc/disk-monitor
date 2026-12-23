param(
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..\")).Path
$templatePath = Join-Path $PSScriptRoot "disk-monitor.template.json"
$version = (Select-String -Path (Join-Path $root "pyproject.toml") -Pattern '^version = "([^"]+)"$').Matches.Groups[1].Value
$zipPath = Join-Path $PSScriptRoot "disk-monitor-$version.zip"
$manifestDir = Join-Path ([IO.Path]::GetTempPath()) ("disk-monitor-manifest-" + [guid]::NewGuid().ToString("N"))
$manifestPath = Join-Path $manifestDir "disk-monitor.json"

if (-not (Get-Command scoop -ErrorAction SilentlyContinue)) {
    throw "Scoop não foi encontrado no PATH. Instale o Scoop antes de continuar."
}
if (-not (Test-Path -LiteralPath $zipPath -PathType Leaf)) {
    throw "Pacote não encontrado: $zipPath. Execute packaging\\build-windows.ps1 primeiro."
}

$hash = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
$packageUrl = $zipPath.Replace('\', '\\')
$manifest = Get-Content -LiteralPath $templatePath -Raw
$manifest = $manifest.Replace("__VERSION__", $version).Replace("__PACKAGE_ZIP__", $packageUrl).Replace("__PACKAGE_HASH__", $hash)
New-Item -ItemType Directory -Path $manifestDir -Force | Out-Null
Set-Content -LiteralPath $manifestPath -Value $manifest -Encoding utf8

try {
    if ($Force) {
        & scoop uninstall disk-monitor
        if ($LASTEXITCODE -ne 0) { $LASTEXITCODE = 0 }
    }
    $arguments = @("install", $manifestPath)
    & scoop @arguments
    if ($LASTEXITCODE -ne 0) { throw "O Scoop retornou código $LASTEXITCODE." }
} finally {
    Remove-Item -LiteralPath $manifestDir -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "Instalado. Execute: disk-monitor --config `"$env:USERPROFILE\\scoop\\apps\\disk-monitor\\current\\config.toml`""
