# Run from a clean checkout in 64-bit PowerShell 7 on Windows.
param([string]$CompareV10)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if (-not $IsWindows -or -not [Environment]::Is64BitProcess) {
    throw 'Use PowerShell 7 x64 on Windows.'
}
$root = Split-Path -Parent $PSScriptRoot
$env:PYTHONUTF8 = '1'
$env:PYTHONNOUSERSITE = '1'
$env:PYTHONPATH = ''
$env:PYTHONHOME = ''
$env:PYTHONHASHSEED = '0'
$tools = Join-Path $root ('work/py-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $tools | Out-Null
$zip = Join-Path $tools 'python.nupkg'
$url = 'https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg'
Invoke-WebRequest -Uri $url -OutFile $zip -MaximumRetryCount 3
if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne
    '0EB85C2DFCCCCF1B17352DE4C397F69194035B7D37149EACC16F1147D93DE3B8') {
    throw 'Unexpected Python package hash.'
}
[IO.Compression.ZipFile]::ExtractToDirectory($zip, $tools)
$python = Join-Path $tools 'tools/python.exe'
Push-Location $root
try {
    & $python -I -m pip --isolated install --disable-pip-version-check --no-cache-dir --no-warn-script-location --only-binary=:all: --require-hashes -r release/requirements.txt
    if ($LASTEXITCODE) { throw 'Toolchain setup failed.' }
    & $python release/build_v11.py
    if ($LASTEXITCODE) { throw 'V11 build or verification failed.' }
    if ($CompareV10) {
        & $python release/build_v11.py --compare-v10 $CompareV10
        if ($LASTEXITCODE) { throw 'V10 comparison failed.' }
    }
} finally {
    Pop-Location
}
