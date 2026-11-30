#Requires -Version 7.0
param(
    [ValidateRange(1, 65535)][int]$Port = 18765,
    [switch]$SkipBuild
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location -LiteralPath $PSScriptRoot

$collectorPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $collectorPython)) {
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
        throw '请先安装 Python 3.11 或以上版本，并加入 PATH。'
    }
    $collectorLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($collectorLauncher -and (& py --list | Select-String '\b3\.11\b')) {
        & py -3.11 -m venv .venv
    } else {
        & python -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ required"'
        & python -m venv .venv
    }
}

& $collectorPython -m pip install --disable-pip-version-check -q -r requirements.txt
if (-not $SkipBuild) {
    Push-Location -LiteralPath (Join-Path $PSScriptRoot 'frontend')
    try {
        & npm.cmd ci --no-audit --no-fund
        & npm.cmd run build
    } finally {
        Pop-Location
    }
} elseif (-not (Test-Path -LiteralPath 'frontend/dist/index.html')) {
    throw '前端还没有构建，请去掉 -SkipBuild 再运行。'
}

Write-Host "猫咪素材工坊 http://127.0.0.1:$Port"
& $collectorPython -m uvicorn backend.main:app --host 127.0.0.1 --port $Port --timeout-graceful-shutdown 4
