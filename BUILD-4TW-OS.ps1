[CmdletBinding()]
param(
    [ValidateSet('', 'InstallWsl', 'UpdateWsl')]
    [string]$WindowsSetup = '',
    [switch]$NonInteractive,
    [switch]$LaunchedFromCmd
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Distro = 'Ubuntu-26.04'
$StatePath = Join-Path $PSScriptRoot '.4tw-launcher-state.json'
$ModulePath = Join-Path $PSScriptRoot 'build\windows-launcher.psm1'
Import-Module $ModulePath -Force
$ProvenancePath = $null
$TotalBuildWatch = [Diagnostics.Stopwatch]::StartNew()
$FailureContext = $null
$BuildStages = @(
    [pscustomobject]@{
        Number = 1; Title = 'Preparing Ubuntu packages'; Complete = 'Package preparation complete'
        Description = 'Preparing the Ubuntu and Firefox packages used by 4TW-OS.'
        Slow = 'The first build may take a while. Later builds reuse the package cache.'
        Log = 'prepare-packages.log'; ConsoleTitle = 'Preparing packages'
    },
    [pscustomobject]@{
        Number = 2; Title = 'Configuring 4TW-OS'; Complete = '4TW-OS configuration complete'
        Description = 'Configuring and testing the 4TW-OS Linux filesystem.'
        Slow = 'Some configuration checks may be quiet for a few minutes.'
        Log = 'configure-rootfs.log'; ConsoleTitle = 'Configuring system'
    },
    [pscustomobject]@{
        Number = 3; Title = 'Creating USB image'; Complete = 'USB image created'
        Description = 'Preparing the final writable USB disk image.'
        Slow = 'This step may take several minutes. Please do not close this window.'
        Log = 'build-img.log'; ConsoleTitle = 'Creating IMG'
    },
    [pscustomobject]@{
        Number = 4; Title = 'Verifying USB image'; Complete = 'USB image verified'
        Description = 'Checking the exact Release image, boot files and kiosk configuration.'
        Slow = 'Verification can be quiet while the image is inspected.'
        Log = 'verify-img.log'; ConsoleTitle = 'Verifying IMG'
    },
    [pscustomobject]@{
        Number = 5; Title = 'Compressing release'; Complete = 'Zstandard release created'
        Description = 'Compressing the verified IMG for GitHub and direct Rufus use.'
        Slow = 'This may take several minutes. Zstandard shows measured progress when available.'
        Log = 'compress-release.log'; ConsoleTitle = 'Compressing release'
    },
    [pscustomobject]@{
        Number = 6; Title = 'Verifying and exporting release'; Complete = 'Release verification and export complete'
        Description = 'Copying the compressed release to Windows and checking its SHA-256.'
        Slow = 'Copy and checksum percentages are based on the actual file size.'
        Log = 'RELEASE.txt'; ConsoleTitle = 'Exporting release'
    }
)
$BuildStageCount = $BuildStages.Count

function Write-4twBanner {
    param([string[]]$Lines)
    Write-Host ''
    Write-Host '==================================================' -ForegroundColor Cyan
    foreach ($line in $Lines) { Write-Host $line -ForegroundColor Cyan }
    Write-Host '==================================================' -ForegroundColor Cyan
    Write-Host ''
}

function Set-4twConsoleTitle {
    param([string]$Title)
    try { $Host.UI.RawUI.WindowTitle = "4TW-OS Builder - $Title" } catch { }
}

function Get-4twStageDefinition {
    param([int]$Number)
    return $BuildStages | Where-Object Number -eq $Number | Select-Object -First 1
}

function Write-4twStageHeader {
    param([Parameter(Mandatory)]$Stage, [switch]$Reused)
    Set-4twConsoleTitle $Stage.ConsoleTitle
    Write-Host ''
    Write-Host '============================================================' -ForegroundColor Cyan
    Write-Host ("[{0}/{1}] {2}" -f $Stage.Number, $BuildStageCount, $Stage.Title) -ForegroundColor Cyan
    Write-Host '============================================================' -ForegroundColor Cyan
    Write-Host ''
    Write-Host $Stage.Description
    if (-not $Reused -and $Stage.Slow) { Write-Host $Stage.Slow -ForegroundColor Yellow }
    Write-Host 'Elapsed: 00:00'
    Write-Host ''
    return [Diagnostics.Stopwatch]::StartNew()
}

function Write-4twStageComplete {
    param([Parameter(Mandatory)]$Stage, [Parameter(Mandatory)][Diagnostics.Stopwatch]$Watch,
        [switch]$Reused)
    if ($Watch.IsRunning) { $Watch.Stop() }
    $suffix = if ($Reused) { ' (verified result reused)' } else { '' }
    Write-Host ("[OK] {0}{1} - {2}" -f $Stage.Complete, $suffix,
        (Format-4twElapsed $Watch.Elapsed)) -ForegroundColor Green
}

function Set-4twStageFailure {
    param([Parameter(Mandatory)]$Stage, [int]$ExitCode, [string]$LogPath)
    $script:FailureContext = [pscustomobject]@{
        Stage = $Stage.Title
        ExitCode = $ExitCode
        Log = $LogPath
    }
}

function Wait-4twUser {
    param([string]$Message = 'Press Enter to close this window')
    if (-not $NonInteractive) { Read-Host $Message | Out-Null }
}

function Test-4twAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Invoke-4twCapture {
    param([Parameter(Mandatory)][string]$FilePath, [string[]]$Arguments = @())
    $oldPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = @(& $FilePath @Arguments 2>&1 | ForEach-Object { "$_" })
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $oldPreference
    }
    return [pscustomobject]@{ ExitCode = [int]$code; Text = ($output -join "`n") }
}

function Invoke-4twLive {
    param(
        [Parameter(Mandatory)][string]$FilePath,
        [string[]]$Arguments = @(),
        [string]$Activity = 'the current setup step'
    )
    $result = Invoke-4twMonitoredProcess -FilePath $FilePath -Arguments $Arguments `
        -Activity $Activity -HeartbeatSeconds 25
    return [int]$result.ExitCode
}

function Resolve-4twExistingImageConflict {
    param(
        [Parameter(Mandatory)][string]$WslPath,
        [Parameter(Mandatory)][string]$RepositoryWslPath,
        [Parameter(Mandatory)][string]$NativeBuildPath,
        [Parameter(Mandatory)][string]$StatusText
    )
    $actionable = $StatusText -match '(?i)existing IMG|IMG has no valid adjacent checksum'
    if (-not $actionable) { throw $StatusText.Trim() }
    if ($NonInteractive) {
        throw ('Existing Release IMG found at ' + $NativeBuildPath +
            '/artifacts/4TW-OS_RELEASE.img. Run BUILD-4TW-OS.cmd interactively to archive or delete it safely.')
    }
    while ($true) {
        Write-4twBanner @(
            'EXISTING RELEASE IMG FOUND',
            '',
            'The builder will not overwrite an unverified existing image.',
            '',
            '[A] Archive the old release and continue (recommended)',
            '[D] Delete the old release and continue',
            '[C] Cancel',
            '',
            "Native file: $NativeBuildPath/artifacts/4TW-OS_RELEASE.img"
        )
        $action = Get-4twArtifactConflictAction (Read-Host 'Choose A, D or C')
        if ($action -eq 'Invalid') {
            Write-Host 'Please enter A, D or C.' -ForegroundColor Yellow
            continue
        }
        if ($action -eq 'Cancel') { throw 'Build cancelled. The existing IMG was left unchanged.' }
        if ($action -eq 'Delete') {
            Write-Host 'Delete removes only the conflicting 4TW-OS release files shown above.' -ForegroundColor Yellow
            if ((Read-Host 'Type DELETE to confirm') -cne 'DELETE') {
                Write-Host 'Delete was not confirmed. No file was changed.' -ForegroundColor Yellow
                continue
            }
        }
        $command = if ($action -eq 'Archive') { 'conflict-archive' } else { 'conflict-delete' }
        $label = if ($action -eq 'Archive') { 'archiving the existing Release IMG' } else {
            'deleting the existing Release IMG'
        }
        $result = Invoke-4twMonitoredProcess -FilePath $WslPath -Arguments @(
            '-d', $Distro, '-u', 'root', '--cd', $RepositoryWslPath,
            '--', 'bash', 'build/run-wsl.sh', $command
        ) -Activity $label -HeartbeatSeconds 25
        if ($result.ExitCode -ne 0) {
            throw "The existing IMG could not be handled safely (exit code $($result.ExitCode)). No new image was started."
        }
        Write-Host '[OK] Existing Release IMG handled safely. The build can continue.' -ForegroundColor Green
        return
    }
}

function Save-4twState {
    param([string]$Phase)
    try {
        @{ phase = $Phase; updated_utc = (Get-Date).ToUniversalTime().ToString('o') } |
            ConvertTo-Json | Set-Content -LiteralPath $StatePath -Encoding ASCII
    } catch {
        Write-Warning 'Could not save optional launcher state; capability detection will still resume safely.'
    }
}

function Invoke-4twElevatedStep {
    param([ValidateSet('InstallWsl', 'UpdateWsl')][string]$Step)
    $scriptArgument = '"' + $PSCommandPath.Replace('"', '""') + '"'
    $arguments = "-NoProfile -ExecutionPolicy Bypass -File $scriptArgument -WindowsSetup $Step -NonInteractive"
    $process = Start-Process -FilePath 'powershell.exe' -Verb RunAs -Wait -PassThru -ArgumentList $arguments
    return [int]$process.ExitCode
}

function Show-4twRestartRequired {
    Write-4twBanner @(
        '4TW-OS SETUP - WINDOWS RESTART REQUIRED',
        '',
        'WSL has been installed/enabled successfully.',
        '',
        '1. Restart Windows.',
        '2. Return to this 4TW-OS folder.',
        '3. Double-click BUILD-4TW-OS.cmd again.',
        '',
        'Your progress is safe.'
    )
    Wait-4twUser
}

function Show-4twUbuntuSetup {
    param([string]$WslPath)
    Save-4twState 'ubuntu-first-run'
    Write-4twBanner @(
        'ONE-TIME UBUNTU SETUP',
        '',
        'Ubuntu will now ask you to create:',
        '- a Linux username',
        '- a Linux password',
        '',
        'These do not need to match Windows.',
        'No password characters or dots will appear while typing; this is normal.',
        '',
        'Complete setup and close Ubuntu. Then double-click',
        'BUILD-4TW-OS.cmd again.'
    )
    if (-not $NonInteractive) {
        Start-Process -FilePath $WslPath -ArgumentList @('-d', $Distro) -Wait
        Wait-4twUser 'After Ubuntu setup is complete, press Enter to close this launcher'
    }
}

function Test-4twWindowsEndpoint {
    try {
        Invoke-WebRequest -Uri 'https://archive.ubuntu.com/ubuntu/dists/resolute/InRelease' `
            -Method Head -UseBasicParsing -TimeoutSec 15 | Out-Null
        return $true
    } catch { return $false }
}

function Get-4twDownloadsFolder {
    try {
        $shell = New-Object -ComObject Shell.Application
        $folder = $shell.NameSpace('shell:Downloads')
        if ($null -ne $folder -and $folder.Self.Path) { return [string]$folder.Self.Path }
    } catch { }
    return ''
}

function Get-4twWindowsFreeBytes {
    param([string]$Path)
    $root = [IO.Path]::GetPathRoot([IO.Path]::GetFullPath($Path))
    if (-not $root) { throw 'Could not determine the Windows output drive.' }
    return [IO.DriveInfo]::new($root).AvailableFreeSpace
}

try {
    $RepositoryRoot = Assert-4twRepository $PSScriptRoot
    $ProvenancePath = Get-4twProvenancePath
    $wslCommand = Get-Command 'wsl.exe' -ErrorAction SilentlyContinue

    if ($WindowsSetup) {
        if (-not (Test-4twAdministrator)) { throw 'The requested Windows setup step requires Administrator approval.' }
        if ($null -eq $wslCommand) { $wslPath = Join-Path $env:SystemRoot 'System32\wsl.exe' }
        else { $wslPath = $wslCommand.Source }
        if ($WindowsSetup -eq 'InstallWsl') {
            $featuresBefore = Get-4twOptionalFeatureStates
            Set-4twProvenanceFields $ProvenancePath @{
                wsl_install_invoked_by_4tw = $true
                windows_features_before = $featuresBefore
            } | Out-Null
            Write-Host 'Installing the official Windows Subsystem for Linux components...'
            $code = Invoke-4twLive $wslPath @('--install', '--no-distribution')
            $featuresAfter = Get-4twOptionalFeatureStates
            $featuresChanged = @()
            foreach ($featureName in @('MicrosoftWindowsSubsystemLinux', 'VirtualMachinePlatform')) {
                $beforeState = [string]$featuresBefore.$featureName
                $afterState = [string]$featuresAfter.$featureName
                if ($beforeState -match '^Disabled' -and $afterState -match '^(Enabled|EnablePending)') {
                    $featuresChanged += $featureName
                }
            }
            Set-4twProvenanceFields $ProvenancePath @{
                wsl_install_completed = ($code -in @(0, 3010))
                windows_features_after = $featuresAfter
                windows_features_changed_by_4tw = $featuresChanged
            } | Out-Null
            if ($code -eq 0) {
                $childVersion = Invoke-4twCapture $wslPath @('--version')
                $childStatus = Invoke-4twCapture $wslPath @('--status')
                $ready = (Get-4twWslAction $true $childVersion.ExitCode $childStatus.ExitCode) -eq 'Ready'
            } else { $ready = $false }
            $outcome = Get-4twWindowsSetupOutcome InstallWsl $code $ready
            if ($outcome -eq 'RestartRequired') {
                Save-4twState 'windows-restart-required'
                exit 10
            }
            if ($outcome -eq 'Ready') { exit 0 }
            exit 1
        }
        Set-4twProvenanceFields $ProvenancePath @{ wsl_update_invoked_by_4tw = $true } | Out-Null
        Write-Host 'Updating the official Windows Subsystem for Linux components...'
        $code = Invoke-4twLive $wslPath @('--update')
        if ((Get-4twWindowsSetupOutcome UpdateWsl $code) -eq 'Ready') { exit 0 }
        exit 1
    }

    $version = if ($null -eq $wslCommand) { [pscustomobject]@{ ExitCode = 1; Text = '' } }
        else { Invoke-4twCapture $wslCommand.Source @('--version') }
    $status = if ($null -eq $wslCommand) { [pscustomobject]@{ ExitCode = 1; Text = '' } }
        else { Invoke-4twCapture $wslCommand.Source @('--status') }
    $wslAction = Get-4twWslAction ($null -ne $wslCommand) $version.ExitCode $status.ExitCode
    $wslBefore = if ($wslAction -eq 'Install') { 'Absent' } else { 'Present' }
    $ubuntuBefore = if ($wslAction -eq 'Install') { 'Absent' } else { 'Unknown' }
    $distrosBefore = @()
    if ($wslAction -ne 'Install') {
        $beforeList = Invoke-4twCapture $wslCommand.Source @('--list', '--verbose')
        if ($beforeList.ExitCode -eq 0) {
            $beforeDistros = @(ConvertFrom-4twWslList $beforeList.Text)
            $distrosBefore = @($beforeDistros | ForEach-Object { $_.Name })
            $ubuntuBefore = if ($distrosBefore -contains $Distro) { 'Present' } else { 'Absent' }
        }
    }
    Initialize-4twProvenance $ProvenancePath $wslBefore $ubuntuBefore $distrosBefore $RepositoryRoot | Out-Null
    if ($wslAction -eq 'Install') {
        if (Test-Path -LiteralPath $StatePath -PathType Leaf) {
            try {
                $saved = Get-Content -Raw -LiteralPath $StatePath | ConvertFrom-Json
                if ($saved.PSObject.Properties.Name -contains 'phase' -and
                        $saved.phase -eq 'windows-restart-required') {
                    Show-4twRestartRequired
                    exit 0
                }
            } catch {
                Write-Warning 'Ignoring an unreadable optional launcher state file.'
            }
        }
        Write-Host 'WSL2 must be enabled. Windows will show one Administrator approval prompt.'
        $code = Invoke-4twElevatedStep InstallWsl
        if ($code -eq 10) { Show-4twRestartRequired; exit 0 }
        if ($code -ne 0) { throw 'WSL installation did not complete.' }
    } elseif ($wslAction -eq 'Update') {
        Write-Host 'The installed WSL components need an update. Windows will show one Administrator approval prompt.'
        if ((Invoke-4twElevatedStep UpdateWsl) -ne 0) { throw 'WSL update failed.' }
    }

    $wslCommand = Get-Command 'wsl.exe' -ErrorAction Stop
    $wslPath = $wslCommand.Source
    $list = Invoke-4twCapture $wslPath @('--list', '--verbose')
    if ($list.ExitCode -ne 0) { throw 'WSL is installed but not ready. Restart Windows, then run BUILD-4TW-OS.cmd again.' }
    $installed = @(ConvertFrom-4twWslList $list.Text)
    $ubuntu = $installed | Where-Object { $_.Name -eq $Distro } | Select-Object -First 1
    if ($null -eq $ubuntu) {
        $online = Invoke-4twCapture $wslPath @('--list', '--online')
        if ($online.ExitCode -ne 0 -or -not (Test-4twOnlineDistroAvailable $online.Text $Distro)) {
            throw 'Ubuntu-26.04 is not currently listed by the official WSL catalogue.'
        }
        Set-4twProvenanceFields $ProvenancePath @{
            ubuntu_install_invoked_by_4tw = $true
        } | Out-Null
        Write-Host 'Installing Ubuntu 26.04 for WSL2. Existing distributions are not changed.'
        $code = Invoke-4twLive $wslPath @('--install', '--distribution', $Distro, '--no-launch')
        if ($code -ne 0) { throw 'Ubuntu-26.04 installation failed.' }
        Set-4twProvenanceFields $ProvenancePath @{
            ubuntu_installed_by_4tw = $true
        } | Out-Null
        Show-4twUbuntuSetup $wslPath
        exit 0
    }
    if ($ubuntu.Version -eq 1) {
        Set-4twProvenanceFields $ProvenancePath @{
            ubuntu_version_before = 1
        } | Out-Null
        Write-Host 'Converting only Ubuntu-26.04 from WSL1 to the required WSL2 format...'
        if ((Invoke-4twLive $wslPath @('--set-version', $Distro, '2')) -ne 0) {
            throw 'Ubuntu-26.04 could not be converted to WSL2.'
        }
        Set-4twProvenanceFields $ProvenancePath @{
            ubuntu_converted_to_wsl2_by_4tw = $true
        } | Out-Null
    }

    $repoPath = Invoke-4twCapture $wslPath @('-d', $Distro, '-u', 'root', '--',
        'wslpath', '-a', '-u', $RepositoryRoot)
    if ($repoPath.ExitCode -ne 0) {
        throw 'Could not translate this repository path into Ubuntu.'
    }
    try { $repoWsl = Get-4twPathFromWslOutput $repoPath.Text Unix }
    catch { throw 'Could not isolate the translated repository path from WSL diagnostics.' }
    $initialization = Invoke-4twCapture $wslPath @('-d', $Distro, '-u', 'root', '--cd', $repoWsl,
        '--', 'bash', 'build/check-wsl-initialized.sh')
    $initializationAction = Get-4twUbuntuInitializationAction $initialization.ExitCode
    if ($initializationAction -eq 'SetupRequired') {
        Show-4twUbuntuSetup $wslPath
        exit 0
    }
    if ($initializationAction -ne 'Ready') { throw 'Could not determine whether Ubuntu first-run setup is complete.' }

    $downloads = Get-4twDownloadsFolder
    $outputDirectory = Resolve-4twOutputDirectory $RepositoryRoot $downloads $env:USERPROFILE
    Set-4twProvenanceFields $ProvenancePath @{ output_directory = $outputDirectory } | Out-Null
    $windowsMinimumBytes = 4GB
    $nativeMinimumBytes = 18GB
    $windowsFree = Get-4twWindowsFreeBytes $outputDirectory
    if (-not (Test-4twFreeSpace $windowsFree $windowsMinimumBytes)) {
        throw ("The Windows output drive needs approximately 4 GiB free; available: {0:N1} GiB." -f ($windowsFree / 1GB))
    }
    $wslSpace = Invoke-4twCapture $wslPath @('-d', $Distro, '-u', 'root', '--', 'df', '-Pk', '/')
    if ($wslSpace.ExitCode -ne 0) { throw 'Could not check native WSL disk space.' }
    $nativeFree = ConvertFrom-4twDfAvailable $wslSpace.Text
    if (-not (Test-4twFreeSpace $nativeFree $nativeMinimumBytes)) {
        throw ("The native Ubuntu filesystem needs approximately 18 GiB free; available: {0:N1} GiB." -f ($nativeFree / 1GB))
    }

    $hostCheck = Invoke-4twCapture $wslPath @('-d', $Distro, '-u', 'root', '--cd', $repoWsl,
        '--', 'bash', 'build/setup-host.sh', '--check')
    if ($hostCheck.ExitCode -ne 0) {
        if (-not (Test-4twWindowsEndpoint)) {
            throw 'Ubuntu package sources are not reachable; build-host dependencies were not downloaded.'
        }
        Set-4twProvenanceFields $ProvenancePath @{
            host_dependencies_install_invoked = $true
        } | Out-Null
        Write-Host 'Installing the required Ubuntu build tools (QEMU is not included)...'
        if ((Invoke-4twLive $wslPath @('-d', $Distro, '-u', 'root', '--cd', $repoWsl,
            '--', 'bash', 'build/run-wsl.sh', 'host-deps')) -ne 0) {
            throw 'Ubuntu build-host dependency setup failed.'
        }
        Set-4twProvenanceFields $ProvenancePath @{
            host_dependencies_install_completed = $true
        } | Out-Null
    }

    $nativeResult = Invoke-4twCapture $wslPath @('-d', $Distro, '-u', 'root', '--cd', $repoWsl,
        '--', 'python3', 'build/resolve-native-build.py')
    if ($nativeResult.ExitCode -ne 0) {
        throw ("The portable WSL build-user resolver stopped: " + $nativeResult.Text.Trim())
    }
    try { $nativeBuild = Get-4twPathFromWslOutput $nativeResult.Text Unix }
    catch { throw 'The portable WSL build-user resolver did not return one safe native path.' }
    if (-not (Test-4twNativeBuildPathFormat $nativeBuild)) {
        throw 'The portable WSL build-user resolver returned a path outside the supported user-home layout.'
    }
    $selectedUserResult = Invoke-4twCapture $wslPath @('-d', $Distro, '-u', 'root', '--cd', $repoWsl,
        '--', 'python3', 'build/resolve-native-build.py', '--user')
    if ($selectedUserResult.ExitCode -ne 0) {
        throw 'The portable WSL build-user resolver did not return one safe account name.'
    }
    try { $selectedWslUser = Get-4twUserFromWslOutput $selectedUserResult.Text }
    catch { throw 'The portable WSL build-user resolver did not return one safe account name.' }
    Set-4twProvenanceFields $ProvenancePath @{
        selected_wsl_user = $selectedWslUser
        native_build_directory = $nativeBuild
    } | Out-Null
    $buildStatus = Invoke-4twCapture $wslPath @('-d', $Distro, '-u', 'root', '--cd', $repoWsl,
        '--', 'bash', 'build/run-wsl.sh', 'status')
    if ($buildStatus.ExitCode -eq 20) {
        Resolve-4twExistingImageConflict $wslPath $repoWsl $nativeBuild $buildStatus.Text
        $buildStatus = Invoke-4twCapture $wslPath @('-d', $Distro, '-u', 'root', '--cd', $repoWsl,
            '--', 'bash', 'build/run-wsl.sh', 'status')
    }
    if ($buildStatus.ExitCode -notin @(0, 10)) { throw 'Could not determine the resumable build state.' }
    if ($buildStatus.ExitCode -eq 10) {
        Write-Host 'Checking the authenticated Ubuntu and Mozilla package sources...'
        if ((Invoke-4twLive $wslPath @('-d', $Distro, '-u', 'root', '--cd', $repoWsl,
            '--', 'bash', 'build/check-internet.sh') 'the package-source check') -ne 0) {
            throw 'Required Ubuntu or Mozilla package sources are not reachable. No image build was started.'
        }
        Write-Host ("Starting the resumable {0}-stage Release workflow." -f $BuildStageCount) -ForegroundColor Green
        Write-Host 'The first package preparation is normally the longest stage.'
        $nativeProgress = [pscustomobject]@{ Stage = $null; Watch = $null }
        $outputAction = {
            param([string]$Line, [bool]$IsError)
            $plain = Remove-4twWslFormatting $Line
            if ($plain -match '^\[(?<Number>\d+)/(?<Total>\d+)\]\s+') {
                $number = [int]$Matches.Number
                $stage = Get-4twStageDefinition $number
                if ($null -ne $stage -and [int]$Matches.Total -eq $BuildStageCount) {
                    if ($null -ne $nativeProgress.Stage) {
                        Write-4twStageComplete $nativeProgress.Stage $nativeProgress.Watch
                    }
                    $nativeProgress.Stage = $stage
                    $nativeProgress.Watch = Write-4twStageHeader $stage
                    return
                }
            }
            if ($IsError) { Write-Host $Line -ForegroundColor DarkYellow }
            else { Write-Host $Line }
        }.GetNewClosure()
        $heartbeatAction = {
            param([string]$Activity, [TimeSpan]$ProcessElapsed)
            if ($null -ne $nativeProgress.Stage -and $null -ne $nativeProgress.Watch) {
                $name = $nativeProgress.Stage.Title
                $elapsed = $nativeProgress.Watch.Elapsed
            } else {
                $name = 'the Release workflow'
                $elapsed = $ProcessElapsed
            }
            Write-Host ("Still working on {0}... {1} elapsed" -f
                $name, (Format-4twElapsed $elapsed)) -ForegroundColor DarkCyan
        }.GetNewClosure()
        $nativeResult = Invoke-4twMonitoredProcess -FilePath $wslPath -Arguments @(
            '-d', $Distro, '-u', 'root', '--cd', $repoWsl,
            '--', 'bash', 'build/run-wsl.sh', 'all'
        ) -Activity 'the Release workflow' -HeartbeatSeconds 25 `
            -OutputAction $outputAction -HeartbeatAction $heartbeatAction
        if ($nativeResult.ExitCode -ne 0) {
            $failedStage = if ($null -ne $nativeProgress.Stage) { $nativeProgress.Stage } else { $BuildStages[0] }
            Set-4twStageFailure $failedStage $nativeResult.ExitCode `
                (Join-Path $RepositoryRoot ('artifacts\' + $failedStage.Log))
            throw "The $($failedStage.Title) stage failed."
        }
        if ($null -ne $nativeProgress.Stage) {
            Write-4twStageComplete $nativeProgress.Stage $nativeProgress.Watch
        }
    } else {
        foreach ($stage in $BuildStages | Where-Object Number -le 4) {
            $stageWatch = Write-4twStageHeader $stage -Reused
            Write-4twStageComplete $stage $stageWatch -Reused
        }
    }

    $releaseStatus = Invoke-4twCapture $wslPath @('-d', $Distro, '-u', 'root', '--cd', $repoWsl,
        '--', 'bash', 'build/run-wsl.sh', 'release-status')
    if ($releaseStatus.ExitCode -eq 10) {
        $stage = Get-4twStageDefinition 5
        $stageWatch = Write-4twStageHeader $stage
        Save-4twState 'release-compression'
        $releaseHeartbeat = {
            param([string]$Activity, [TimeSpan]$Elapsed)
            Write-Host ("Still working on {0}... {1} elapsed" -f
                $Activity, (Format-4twElapsed $stageWatch.Elapsed)) -ForegroundColor DarkCyan
        }.GetNewClosure()
        $releaseResult = Invoke-4twMonitoredProcess -FilePath $wslPath -Arguments @(
            '-d', $Distro, '-u', 'root', '--cd', $repoWsl,
            '--', 'bash', 'build/run-wsl.sh', 'release'
        ) -Activity $stage.Title -HeartbeatSeconds 25 -HeartbeatAction $releaseHeartbeat
        if ($releaseResult.ExitCode -ne 0) {
            Set-4twStageFailure $stage $releaseResult.ExitCode `
                (Join-Path $RepositoryRoot 'artifacts\compress-release.log')
            throw 'Release compression failed. The verified raw IMG and cache were preserved; rerun this launcher to resume.'
        }
        Write-4twStageComplete $stage $stageWatch
    } elseif ($releaseStatus.ExitCode -eq 0) {
        if ($buildStatus.ExitCode -eq 0) {
            $stage = Get-4twStageDefinition 5
            $stageWatch = Write-4twStageHeader $stage -Reused
            Write-4twStageComplete $stage $stageWatch -Reused
        }
    } elseif ($releaseStatus.ExitCode -eq 3) {
        $stage = Get-4twStageDefinition 5
        Set-4twStageFailure $stage $releaseStatus.ExitCode `
            (Join-Path $RepositoryRoot 'artifacts\compress-release.log')
        throw 'GitHub Release size check failed: the compressed artifact is not below 2 GiB.'
    } else {
        $stage = Get-4twStageDefinition 5
        Set-4twStageFailure $stage $releaseStatus.ExitCode `
            (Join-Path $RepositoryRoot 'artifacts\compress-release.log')
        throw 'The compressed Release status could not be validated.'
    }

    $nativeRelease = "$nativeBuild/artifacts/4TW-OS_RELEASE.img.zst"
    $nativeChecksum = "$nativeBuild/artifacts/4TW-OS_RELEASE.img.zst.sha256"
    $releasePath = Invoke-4twCapture $wslPath @('-d', $Distro, '-u', 'root', '--', 'wslpath', '-w', $nativeRelease)
    $checksumPath = Invoke-4twCapture $wslPath @('-d', $Distro, '-u', 'root', '--', 'wslpath', '-w', $nativeChecksum)
    if ($releasePath.ExitCode -ne 0 -or $checksumPath.ExitCode -ne 0) {
        throw 'The verified compressed output could not be exposed to Windows.'
    }
    try {
        $releaseWindows = Get-4twPathFromWslOutput $releasePath.Text Windows
        $checksumWindows = Get-4twPathFromWslOutput $checksumPath.Text Windows
    } catch { throw 'Could not isolate the verified compressed Windows paths from WSL diagnostics.' }
    $stage = Get-4twStageDefinition 6
    $stageWatch = Write-4twStageHeader $stage
    Save-4twState 'release-export'
    try {
        $export = Export-4twVerifiedRelease $releaseWindows $checksumWindows $outputDirectory -ShowProgress
    } catch {
        Set-4twStageFailure $stage 1 (Join-Path $RepositoryRoot 'artifacts\RELEASE.txt')
        throw
    }
    Write-4twStageComplete $stage $stageWatch
    Set-4twProvenanceFields $ProvenancePath @{
        output_directory = $outputDirectory
        release_file = $export.Release
        release_sha256 = $export.Hash
    } | Out-Null
    if (Test-Path -LiteralPath $StatePath) { Remove-Item -LiteralPath $StatePath -Force }

    $TotalBuildWatch.Stop()
    Set-4twConsoleTitle 'COMPLETE'
    Write-4twBanner @(
        '             4TW-OS BUILD COMPLETE',
        '',
        'Your distributable 4TW-OS image is ready:',
        $export.Release,
        '',
        ("Compressed size: {0:N2} GiB" -f $export.SizeGiB),
        'GitHub Release size check: PASS',
        ("Headroom: approximately {0:N0} MiB" -f $export.HeadroomMiB),
        '',
        'SHA-256:',
        $export.Hash,
        '',
        ("Total build time: {0}" -f (Format-4twElapsed $TotalBuildWatch.Elapsed)),
        '',
        'The release file has been verified after copying to Windows.',
        'Ready to flash with Rufus.',
        '',
        'FOR NORMAL USERS:',
        'Use Rufus 4.7 or newer.',
        '1. Open Rufus.',
        '2. Select your USB drive.',
        '3. Select 4TW-OS_RELEASE.img.zst directly.',
        '4. Click Start. Rufus decompresses it while flashing.',
        '',
        'WARNING: The selected USB will be erased.',
        '',
        'FOR PROJECT MAINTAINERS:',
        'Upload 4TW-OS_RELEASE.img.zst and its .sha256 file',
        'as GitHub Release assets, not as ordinary Git files.'
    )
    if (-not $NonInteractive) {
        Read-Host 'Press Enter to open the output folder' | Out-Null
        Start-Process -FilePath 'explorer.exe' -ArgumentList @($outputDirectory)
    }
    exit 0
} catch {
    if ($TotalBuildWatch.IsRunning) { $TotalBuildWatch.Stop() }
    Set-4twConsoleTitle 'STOPPED'
    Write-Host ''
    Write-Host '============================================================' -ForegroundColor Red
    Write-Host '4TW-OS BUILD STOPPED' -ForegroundColor Red
    Write-Host '============================================================' -ForegroundColor Red
    if ($null -ne $FailureContext) {
        Write-Host ''
        Write-Host 'Stage:'
        Write-Host $FailureContext.Stage -ForegroundColor Red
        Write-Host ''
        Write-Host 'Exit code:'
        Write-Host $FailureContext.ExitCode -ForegroundColor Red
        Write-Host ''
        Write-Host 'Log:'
        Write-Host $FailureContext.Log
    } else {
        Write-Host ''
        Write-Host $_.Exception.Message -ForegroundColor Red
        Write-Host ''
        Write-Host "Logs: $PSScriptRoot\artifacts"
    }
    Write-Host ''
    Write-Host 'Your package cache and completed earlier stages have been kept.'
    Write-Host 'After correcting the reported problem, run BUILD-4TW-OS.cmd again.'
    Write-Host 'The Release workflow is resumable.'
    Write-Host '============================================================' -ForegroundColor Red
    if (-not $LaunchedFromCmd) { Wait-4twUser }
    exit 1
}
