param([string]$ArchivePath)
$ErrorActionPreference = 'Stop'
$vendor = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\vendor'))
$destination = Join-Path $vendor 'python'
if (Test-Path -LiteralPath (Join-Path $destination 'python.exe') -PathType Leaf) { return }

$version = '3.14.10'
$expected = '90905E64A840557D8C1BC4F5B74DB3D7EE85E3FFB217611CAC1C7813ACEA4159'
$url = "https://www.python.org/ftp/python/$version/python-$version-embed-amd64.zip"
$work = Join-Path $vendor ('.lqa-python-' + [guid]::NewGuid().ToString('N'))
$prepared = Join-Path $work 'python'
[IO.Directory]::CreateDirectory($work) | Out-Null
try {
    if (!$ArchivePath) {
        $ArchivePath = Join-Path $work 'runtime.zip'
        Write-Host 'Downloading the official portable Python runtime for LQA Helper...'
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $ProgressPreference = 'SilentlyContinue'
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $ArchivePath
    }
    if ((Get-FileHash -LiteralPath $ArchivePath -Algorithm SHA256).Hash -ne $expected) {
        throw 'Python SHA-256 did not match its official release. Please run Start.cmd again.'
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($ArchivePath, $prepared)
    # The embedded interpreter uses this file to find the app beside Start.cmd.
    [IO.File]::AppendAllText((Join-Path $prepared 'python314._pth'), ([Environment]::NewLine + '..\..' + [Environment]::NewLine), [Text.Encoding]::ASCII)
    try {
        [IO.Directory]::Move($prepared, $destination)
    } catch [IO.IOException] {
        # Another launcher may have finished installing while this one downloaded.
        if (!(Test-Path -LiteralPath (Join-Path $destination 'python.exe') -PathType Leaf)) { throw }
    }
} finally {
    if ([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($work)) -eq $vendor -and
        [IO.Path]::GetFileName($work) -match '^\.lqa-python-[0-9a-f]{32}$') {
        Remove-Item -LiteralPath $work -Recurse -Force
    }
}
