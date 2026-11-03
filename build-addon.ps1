# Builds the NVDA add-on (.nvda-addon) from the addon/ source folder.
# Usage:  powershell -ExecutionPolicy Bypass -File build-addon.ps1
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$src  = Join-Path $root "addon"
$out  = Join-Path $root "build"

if (-not (Test-Path (Join-Path $src "manifest.ini"))) {
    throw "manifest.ini not found in $src"
}
if (-not (Test-Path $out)) {
    New-Item -ItemType Directory -Path $out | Out-Null
}

# Pull name and version out of the manifest so the filename stays in sync.
$manifest = Get-Content (Join-Path $src "manifest.ini")
function Get-ManifestValue([string]$key) {
    $line = $manifest | Where-Object { $_ -match "^\s*$key\s*=" } | Select-Object -First 1
    if (-not $line) { throw "manifest key '$key' not found" }
    return ($line -replace "^\s*$key\s*=\s*", "").Trim().Trim('"')
}
$name    = Get-ManifestValue "name"
$version = Get-ManifestValue "version"

$dst = Join-Path $out "$name-$version.nvda-addon"
if (Test-Path $dst) { Remove-Item $dst -Force }

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
# Build the archive entry by entry so paths use forward slashes (the ZIP spec
# separator). CreateFromDirectory on Windows PowerShell emits backslashes, which
# NVDA's unzip can mishandle - the add-on would install but the locale
# dictionary would silently never load. So we add each file explicitly.
$srcFull = (Resolve-Path $src).Path.TrimEnd('\')
$zip = [System.IO.Compression.ZipFile]::Open($dst, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    Get-ChildItem -Path $src -Recurse -File |
        Where-Object { $_.FullName -notmatch '\\__pycache__\\' -and $_.Extension -ne '.pyc' } |
        ForEach-Object {
        $rel = $_.FullName.Substring($srcFull.Length + 1).Replace('\', '/')
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $_.FullName, $rel) | Out-Null
        Write-Output "  + $rel"
    }
} finally {
    $zip.Dispose()
}

Write-Output "Built: $dst"
Write-Output ("Size:  {0:N0} bytes" -f (Get-Item $dst).Length)
