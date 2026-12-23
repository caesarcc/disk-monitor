param(
    [string]$Python = ".\\.venv\\Scripts\\python.exe"
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\")).Path
$pythonPath = (Resolve-Path (Join-Path $root $Python)).Path
$pyinstaller = Join-Path (Split-Path $pythonPath -Parent) "pyinstaller.exe"
$version = (Select-String -Path (Join-Path $root "pyproject.toml") -Pattern '^version = "([^"]+)"$').Matches.Groups[1].Value
$entrypoint = Join-Path $root "packaging\\disk_monitor_entrypoint.py"
$dist = Join-Path $root "dist-portable"
$work = Join-Path $root "build-portable"
$outputDir = Join-Path $dist "disk-monitor"
$zipPath = Join-Path $root "packaging\\scoop\\disk-monitor-$version.zip"

if (-not (Test-Path -LiteralPath $pyinstaller -PathType Leaf)) {
    throw "PyInstaller não encontrado em $pyinstaller. Instale-o no ambiente de build."
}

$env:PYTHONPATH = Join-Path $root "python"
& $pyinstaller --noconfirm --clean --onedir --name disk-monitor --distpath $dist --workpath $work --paths (Join-Path $root "python") --add-binary "$(Join-Path $root 'python\\disk_chrome_monitor\\_engine.cp314-win_amd64.pyd');disk_chrome_monitor" $entrypoint
if ($LASTEXITCODE -ne 0) { throw "PyInstaller retornou código $LASTEXITCODE." }

Copy-Item -LiteralPath (Join-Path $root "config.toml") -Destination (Join-Path $outputDir "config.toml") -Force
Compress-Archive -Path (Join-Path $outputDir "*") -DestinationPath $zipPath -Force
$hash = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash
Write-Host "Executável: $(Join-Path $outputDir 'disk-monitor.exe')"
Write-Host "Pacote Scoop: $zipPath"
Write-Host "SHA256: $hash"
