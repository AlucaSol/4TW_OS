$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$Project = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Import-Module (Join-Path $Project 'build\windows-launcher.psm1') -Force
$Passed = 0

function Assert-ProgressTest {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw "FAIL: $Message" }
    $script:Passed++
    Write-Host "PASS: $Message"
}

$PowerShellPath = (Get-Process -Id $PID).Path
$Mock = Join-Path $PSScriptRoot 'mock-progress-command.ps1'

$quiet = Invoke-4twMonitoredProcess $PowerShellPath `
    @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $Mock, '-Mode', 'Quiet10') `
    'the 10-second quiet mock' 2 50
Assert-ProgressTest ($quiet.ExitCode -eq 0 -and $quiet.HeartbeatCount -ge 4 -and
    $quiet.Elapsed.TotalSeconds -ge 9.5 -and $quiet.Elapsed.TotalSeconds -lt 13) `
    'a 10-second quiet command shows periodic heartbeats and a usable elapsed time'
$quietCount = $quiet.HeartbeatCount
Start-Sleep -Milliseconds 300
Assert-ProgressTest ($quiet.HeartbeatCount -eq $quietCount) `
    'heartbeats stop when the quiet child exits'

$continuous = Invoke-4twMonitoredProcess $PowerShellPath `
    @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $Mock, '-Mode', 'Continuous') `
    'the continuous-output mock' 1 50
Assert-ProgressTest ($continuous.ExitCode -eq 0 -and $continuous.HeartbeatCount -eq 0) `
    'continuous real output suppresses duplicate heartbeat messages'

$success = Invoke-4twMonitoredProcess $PowerShellPath `
    @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $Mock, '-Mode', 'Success') `
    'the success mock' 1 50
Assert-ProgressTest ($success.ExitCode -eq 0) 'a successful child exit code is captured'

$failure = Invoke-4twMonitoredProcess $PowerShellPath `
    @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $Mock, '-Mode', 'Failure') `
    'the failure mock' 1 50
Assert-ProgressTest ($failure.ExitCode -eq 27) 'a failing child exit code propagates unchanged'

$compression = Invoke-4twMonitoredProcess $PowerShellPath `
    @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $Mock, '-Mode', 'Compression') `
    'mock compression' 1 50
Assert-ProgressTest ($compression.ExitCode -eq 0 -and $compression.HeartbeatCount -ge 2) `
    'a compression-like quiet period remains visibly active'

$temporary = Join-Path ([IO.Path]::GetTempPath()) ("4TW progress tests " + [guid]::NewGuid())
[IO.Directory]::CreateDirectory($temporary) | Out-Null
try {
    $source = Join-Path $temporary 'source file with spaces.bin'
    $destination = Join-Path $temporary 'copied file with spaces.bin'
    $bytes = New-Object byte[] (9MB)
    [Random]::new(42).NextBytes($bytes)
    [IO.File]::WriteAllBytes($source, $bytes)
    $copySamples = [Collections.Generic.List[int]]::new()
    $copyProgress = {
        param($Activity, $Percent, $Completed, $Total, $Finished)
        $copySamples.Add([int]$Percent)
    }.GetNewClosure()
    Copy-4twFileWithProgress $source $destination 'mock copy' $copyProgress
    $hashSamples = [Collections.Generic.List[int]]::new()
    $hashProgress = {
        param($Activity, $Percent, $Completed, $Total, $Finished)
        $hashSamples.Add([int]$Percent)
    }.GetNewClosure()
    $hash = Get-4twFileHashWithProgress $destination 'mock SHA-256' $hashProgress
    $expected = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLowerInvariant()
    Assert-ProgressTest ($copySamples.Contains(100) -and $hashSamples.Contains(100) -and $hash -eq $expected) `
        'copy and SHA-256 percentages are derived from real byte counts'
} finally {
    Remove-Item -LiteralPath $temporary -Recurse -Force
}

Assert-ProgressTest ((Get-4twArtifactConflictAction A) -eq 'Archive' -and
    (Get-4twArtifactConflictAction D) -eq 'Delete' -and
    (Get-4twArtifactConflictAction C) -eq 'Cancel' -and
    (Get-4twArtifactConflictAction X) -eq 'Invalid') `
    'the simulated existing-artifact prompt accepts only Archive, Delete or Cancel'

$launcher = Get-Content -Raw -LiteralPath (Join-Path $Project 'BUILD-4TW-OS.ps1')
$module = Get-Content -Raw -LiteralPath (Join-Path $Project 'build\windows-launcher.psm1')
Assert-ProgressTest ($launcher.Contains('Your package cache and completed earlier stages have been kept.') -and
    $launcher.Contains('Exit code:') -and $launcher.Contains('The Release workflow is resumable.')) `
    'the failure screen identifies recovery state and resumability'
Assert-ProgressTest (($module | Select-String -Pattern '\$process\.Start\(\)' -AllMatches).Matches.Count -eq 1 -and
    $module.Contains('ReadLineAsync()') -and $module.Contains('[int]$process.ExitCode')) `
    'the monitor starts one child, drains both streams and captures its real exit code'

Write-Host "Windows progress tests passed: $Passed"
