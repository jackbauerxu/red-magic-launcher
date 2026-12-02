#requires -Version 7.4
[CmdletBinding()]
param(
    [string] $Python = 'python',
    [string] $OutputDirectory = (Join-Path $PSScriptRoot '../dist')
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (-not $IsWindows) { throw 'Build this Windows executable on an x64 Windows machine.' }
$version = '1.0.3'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$source = Join-Path $root 'Source'
$pythonExe = (Get-Command $Python -CommandType Application -ErrorAction Stop).Source
$output = [IO.Directory]::CreateDirectory($OutputDirectory).FullName
$archiveName = "Red-Magic-Launcher-Windows-x64-$version.zip"
$destination = Join-Path $output $archiveName
if (Test-Path -LiteralPath $destination) { throw "Output already exists: $destination" }

function Invoke-Checked([string] $Program, [string[]] $Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$([IO.Path]::GetFileName($Program)) failed with exit code $LASTEXITCODE." }
}

$work = [IO.Directory]::CreateTempSubdirectory('red-magic-windows-').FullName
$payload = [IO.Directory]::CreateDirectory((Join-Path $work 'portable')).FullName
$verifyFrom = [IO.Directory]::CreateDirectory((Join-Path $work 'Smoke Test 工作目录')).FullName
$stagedZip = Join-Path $output ('.' + [guid]::NewGuid().ToString('N') + '.zip')
try {
    Invoke-Checked $pythonExe @('-c', "import struct, sys; assert sys.platform == 'win32' and struct.calcsize('P') == 8")
    # Isolate local builds from packages installed in the user's active Python.
    $venv = Join-Path $work 'venv'
    Invoke-Checked $pythonExe @('-m', 'venv', $venv)
    $buildPython = Join-Path $venv 'Scripts/python.exe'
    Invoke-Checked $buildPython @('-m', 'pip', 'install', '--disable-pip-version-check', '--only-binary=:all:', 'PyInstaller==6.16.0', 'PyYAML==6.0.3')
    Invoke-Checked $buildPython @('-c', 'import tkinter, ssl, yaml, PyInstaller; assert tkinter.TkVersion >= 8.6')

    $testReportPath = Join-Path $work 'test-results.json'
    $testRunner = @'
from pathlib import Path
import json, sys, unittest
source = Path(sys.argv[1])
sys.path.insert(0, str(source))
loader = unittest.TestLoader()
windows = loader.discover(str(source), pattern='test_windows*.py')
if not windows.countTestCases():
    raise SystemExit('No Windows tests found')
# Guest filesystem permissions and the guest T3 worker require a Linux process.
portable = loader.loadTestsFromNames([
    'test_guest_network',
    'test_ccmonitor_menu.MonitorMenuTests.test_windows_ignores_mac_option_even_when_chosen',
    'test_accounts.GuestAccountTests.test_status_output_only_shows_verified_fields',
    'test_t3_gate.T3GateTests.test_challenge_binds_nonce_and_expires',
    'test_t3_gate.T3GateTests.test_menu_rejects_self_report',
])
result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite([windows, portable]))
if not result.wasSuccessful() or result.unexpectedSuccesses:
    raise SystemExit(1)
Path(sys.argv[2]).write_text(json.dumps({
    'run': result.testsRun,
    'skipped': len(result.skipped),
    'errors': len(result.errors),
    'failures': len(result.failures),
}), encoding='utf-8')
'@
    Invoke-Checked $buildPython @('-X', 'utf8', '-B', '-c', $testRunner, $source, $testReportPath)

    $options = @('-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--console',
        '--name', 'Red-Magic-Launcher', '--noupx', '--exclude-module', 'ccmonitor',
        '--hidden-import', 'yaml', '--hidden-import', 'tkinter',
        '--distpath', $payload, '--workpath', (Join-Path $work 'build'), '--specpath', $work)
    $dataFiles = @('guest_accounts.py', 'guest_network.py', 'netcoffee-claude.yaml')
    foreach ($file in $dataFiles) {
        $options += @('--add-data', ((Join-Path $source $file) + ':.'))
    }
    $options += Join-Path $source 'windows_launcher.py'
    Invoke-Checked $buildPython $options

    $exe = Join-Path $payload 'Red-Magic-Launcher.exe'
    $archiveProbe = @'
import sys
from PyInstaller.archive.readers import CArchiveReader
names = set(CArchiveReader(sys.argv[1]).toc)
missing = set(sys.argv[2:]) - names
if missing:
    raise SystemExit('Missing bundled data: ' + repr(missing))
'@
    Invoke-Checked $buildPython @('-c', $archiveProbe, $exe, $dataFiles[0], $dataFiles[1], $dataFiles[2])
    $smoke = & (Join-Path $PSScriptRoot 'smoke-windows.ps1') -Executable $exe -WorkingDirectory $verifyFrom
    $pythonVersion = (Invoke-Checked $buildPython @('--version')) -join ''
    $report = [ordered]@{
        product = 'Red Magic Launcher'
        version = $version
        timestamp_utc = [datetime]::UtcNow.ToString('o')
        os = [Runtime.InteropServices.RuntimeInformation]::OSDescription
        python = $pythonVersion
        pyinstaller = '6.16.0'
        pyyaml = '6.0.3'
        tests = Get-Content -Raw -Encoding utf8 $testReportPath | ConvertFrom-Json
        executable = $smoke
        bundled_resources_verified = $dataFiles
        executable_sha256 = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLowerInvariant()
        signing = 'unsigned'
        outside_smoke_scope = @('Cage VM', 'Claude user login', 'proxy traffic', 'T3 live thread', 'Linux guest permission semantics')
    }
    if ($env:GITHUB_SHA) { $report['commit'] = $env:GITHUB_SHA }
    if ($env:GITHUB_RUN_ID) { $report['workflow_run_id'] = $env:GITHUB_RUN_ID }
    $report | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $payload 'Verification-Windows.json') -Encoding utf8NoBOM
    Copy-Item -LiteralPath (Join-Path $root 'README-Windows.txt') -Destination $payload
    Copy-Item -LiteralPath (Join-Path $source 'netcoffee-claude.yaml') -Destination $payload
    [IO.Compression.ZipFile]::CreateFromDirectory($payload, $stagedZip)
    $expected = @('README-Windows.txt', 'Red-Magic-Launcher.exe', 'Verification-Windows.json', 'netcoffee-claude.yaml')
    $zip = [IO.Compression.ZipFile]::OpenRead($stagedZip)
    try {
        if (Compare-Object $expected @($zip.Entries.FullName)) { throw 'Unexpected ZIP contents.' }
        foreach ($entry in $zip.Entries) {
            $data = $entry.Open()
            try {
                $hash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($data))
                if ($hash -ne (Get-FileHash -LiteralPath (Join-Path $payload $entry.FullName)).Hash) {
                    throw "Wrong bytes in archive: $($entry.FullName)"
                }
            } finally { $data.Dispose() }
        }
    } finally { $zip.Dispose() }
    [IO.File]::Move($stagedZip, $destination)
    Write-Host "Created $destination"
    Get-FileHash -LiteralPath $destination -Algorithm SHA256
} finally {
    if (Test-Path -LiteralPath $stagedZip) { Remove-Item -LiteralPath $stagedZip -Force }
    Remove-Item -LiteralPath $work -Recurse -Force
}
