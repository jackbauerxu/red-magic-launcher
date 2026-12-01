#requires -Version 7.2
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $Executable,
    [Parameter(Mandatory)][string] $WorkingDirectory
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-PackagedCommand([string[]] $Arguments, [int] $TimeoutSeconds = 90) {
    $commandLabel = $Arguments -join ' '
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $Executable
    foreach ($item in $Arguments) { $info.ArgumentList.Add($item) }
    $info.WorkingDirectory = $WorkingDirectory
    $info.UseShellExecute = $false
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = [Text.Encoding]::UTF8
    $info.StandardErrorEncoding = [Text.Encoding]::UTF8
    $info.Environment.Remove('PYTHONPATH') | Out-Null
    $info.Environment.Remove('PYTHONHOME') | Out-Null
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $info
    try {
        if (-not $process.Start()) { throw "EXE failed to start for $commandLabel" }
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        $process.StandardInput.Close()
        if (-not $process.WaitForExit($TimeoutSeconds * 1000)) {
            $process.Kill($true)
            $process.WaitForExit()
            throw "EXE timed out for $commandLabel"
        }
        $output = $stdout.GetAwaiter().GetResult()
        $errorText = $stderr.GetAwaiter().GetResult()
        if ($process.ExitCode -ne 0) { throw "EXE $commandLabel exited $($process.ExitCode): $errorText" }
        return $output
    } finally {
        $process.Dispose()
    }
}

# PE32+ and IMAGE_FILE_MACHINE_AMD64 identify native x64, not just a 64-bit runner.
$stream = [IO.File]::OpenRead($Executable)
$reader = [IO.BinaryReader]::new($stream)
try {
    if ($reader.ReadUInt16() -ne 0x5A4D) { throw 'Missing MZ header.' }
    $stream.Position = 0x3C
    $stream.Position = $reader.ReadInt32()
    if ($reader.ReadUInt32() -ne 0x00004550 -or $reader.ReadUInt16() -ne 0x8664) {
        throw 'Expected an AMD64 PE executable.'
    }
    $stream.Position += 18
    if ($reader.ReadUInt16() -ne 0x20B) { throw 'Expected a PE32+ optional header.' }
} finally {
    $reader.Dispose()
}
$helpOutput = Invoke-PackagedCommand '--help'
if ($helpOutput -notmatch '--section') { throw 'Packaged CLI has no section entry point.' }
$inspection = Invoke-PackagedCommand '--inspect-json' | ConvertFrom-Json -AsHashtable -NoEnumerate
if ($inspection -isnot [System.Collections.IDictionary] -or
    $inspection['version'] -ne '1.0.3' -or $inspection['architecture'] -notin @('AMD64', 'x86_64') -or
    $inspection['windows'] -notlike 'Windows*') {
    throw 'Packaged inspection did not identify version 1.0.3 on Windows x64.'
}
$sectionOutput = Invoke-PackagedCommand @('--section', 'inspect')
if ($sectionOutput -notmatch 'Windows') { throw 'Packaged inspect section did not return the environment report.' }
$smokeOutput = Invoke-PackagedCommand '--smoke-gui'
if ($smokeOutput.Trim() -ne 'Red Magic GUI smoke OK') { throw 'Unexpected GUI smoke-test result.' }
[ordered]@{
    machine = 'AMD64'
    format = 'PE32+'
    bundled_executable_help = 'passed'
    bundled_inspect_json = 'passed'
    bundled_section_inspect = 'passed'
    bundled_gui_smoke = 'passed'
}
