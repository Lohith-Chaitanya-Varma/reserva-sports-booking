[CmdletBinding()]
param(
    [int]$PostgresTimeoutSeconds = 45,
    [int]$ProcessGraceSeconds = 4
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

# ==============================================================================
# RESERVA Shutdown Script (Windows PowerShell)
# Stops ONLY frontend/backend processes started by start-reserva.ps1 (after
# verifying process identity) and gracefully stops RESERVA PostgreSQL (5433,
# scratch/pgdata) without disturbing the Windows PostgreSQL service on port 5432.
# ==============================================================================

$ProjectRoot = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$PgBinDir = 'C:\Program Files\PostgreSQL\18\bin'
$PgCtl = Join-Path $PgBinDir 'pg_ctl.exe'
$PgDataDir = Join-Path $ProjectRoot 'scratch\pgdata'
$PgPidFile = Join-Path $PgDataDir 'postmaster.pid'
$PgOptsFile = Join-Path $PgDataDir 'postmaster.opts'
$StateFile = Join-Path $ProjectRoot 'scratch\reserva-processes.json'

$PgPort = 5433
$ProtectedPgPort = 5432

function Write-Info([string]$Message) {
    Write-Host "[INFO]  $Message" -ForegroundColor Cyan
}

function Write-Ok([string]$Message) {
    Write-Host "[OK]    $Message" -ForegroundColor Green
}

function Write-Warn([string]$Message) {
    Write-Host "[WARN]  $Message" -ForegroundColor Yellow
}

function Write-Fail([string]$Message) {
    Write-Host "[ERROR] $Message" -ForegroundColor Red
}

function Normalize-PgPath([string]$PathValue) {
    if ([string]::IsNullOrWhiteSpace($PathValue)) {
        return ''
    }
    return ($PathValue.Trim().Trim('"') -replace '\\', '/').TrimEnd('/').ToLowerInvariant()
}

function Invoke-NativeCapture {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$ArgumentList
    )

    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $outputLines = & $FilePath @ArgumentList 2>&1
        $exitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevPref
    }

    $text = ''
    if ($null -ne $outputLines) {
        $text = (($outputLines | ForEach-Object { $_.ToString() }) -join [Environment]::NewLine).Trim()
    }

    return [pscustomobject]@{
        ExitCode = $exitCode
        Output   = $text
    }
}

function Get-ProcessInfoSafe([int]$ProcessId) {
    $proc = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if ($null -eq $proc) {
        return $null
    }

    $startUtc = $null
    try {
        $startUtc = $proc.StartTime.ToUniversalTime().ToString('o')
    } catch {
        $startUtc = $null
    }

    $cmdLine = $null
    try {
        $cim = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $ProcessId" -ErrorAction Stop
        if ($null -ne $cim) {
            $cmdLine = $cim.CommandLine
            if ([string]::IsNullOrWhiteSpace($startUtc) -and $null -ne $cim.CreationDate) {
                $startUtc = ([datetime]$cim.CreationDate).ToUniversalTime().ToString('o')
            }
        }
    } catch {
        $cmdLine = $null
    }

    return [pscustomobject]@{
        ProcessObj   = $proc
        ProcessId    = $ProcessId
        Name         = $proc.ProcessName
        StartTimeUtc = $startUtc
        CommandLine  = $cmdLine
    }
}

function Test-TimestampClose([string]$ExpectedIso, [string]$ActualIso) {
    if ([string]::IsNullOrWhiteSpace($ExpectedIso) -or [string]::IsNullOrWhiteSpace($ActualIso)) {
        return $false
    }
    try {
        $expected = [datetimeoffset]::Parse($ExpectedIso)
        $actual = [datetimeoffset]::Parse($ActualIso)
        return ([math]::Abs(($expected - $actual).TotalSeconds) -le 2.0)
    } catch {
        return $false
    }
}

function Get-DescendantPidsBottomUp([int]$RootPid) {
    try {
        $allProcs = Get-CimInstance -ClassName Win32_Process -ErrorAction Stop
    } catch {
        return @()
    }

    $byParent = @{}
    foreach ($p in $allProcs) {
        $ppidInt = [int]$p.ParentProcessId
        if (-not $byParent.ContainsKey($ppidInt)) {
            $byParent[$ppidInt] = New-Object System.Collections.Generic.List[int]
        }
        $byParent[$ppidInt].Add([int]$p.ProcessId)
    }

    # BFS to collect descendants in parent-before-child order, then reverse for bottom-up shutdown
    $ordered = New-Object System.Collections.Generic.List[int]
    $queue = New-Object System.Collections.Generic.Queue[int]
    $visited = New-Object System.Collections.Generic.HashSet[int]
    $queue.Enqueue($RootPid)
    [void]$visited.Add($RootPid)

    while ($queue.Count -gt 0) {
        $current = $queue.Dequeue()
        if ($byParent.ContainsKey($current)) {
            foreach ($childPid in $byParent[$current]) {
                if ($visited.Add($childPid)) {
                    $ordered.Add($childPid)
                    $queue.Enqueue($childPid)
                }
            }
        }
    }

    $ordered.Reverse()
    return @($ordered.ToArray())
}

function Get-JsonProp($Obj, [string]$PropName) {
    if ($null -eq $Obj) {
        return $null
    }
    $prop = $Obj.PSObject.Properties[$PropName]
    if ($null -eq $prop) {
        return $null
    }
    return $prop.Value
}

function Stop-VerifiedTrackedEntry {
    param(
        [Parameter(Mandatory = $true)][string]$Label,
        [Parameter(Mandatory = $false)]$Entry
    )

    if ($null -eq $Entry) {
        Write-Info "No tracked $Label process recorded by start-reserva.ps1; skipping."
        return [pscustomobject]@{ Clean = $true; RemainingEntry = $null }
    }

    $shellStoppedOrAbsent = $true
    $childStoppedOrAbsent = $true
    $hadError = $false

    # 1. Verify and stop the tracked PowerShell host window + its descendant tree
    $shellPidProp = Get-JsonProp $Entry 'shellPid'
    if ($null -ne $shellPidProp) {
        $shellPid = [int]$shellPidProp
        $shellMarker = [string](Get-JsonProp $Entry 'shellMarker')
        $expectedStart = [string](Get-JsonProp $Entry 'shellStartTimeUtc')
        $shellInfo = Get-ProcessInfoSafe -ProcessId $shellPid

        if ($null -eq $shellInfo) {
            Write-Info "Tracked $Label PowerShell window (PID $shellPid) is already stopped."
        } else {
            $isPowerShell = ($shellInfo.Name -in @('powershell', 'pwsh'))
            $timeOk = Test-TimestampClose -ExpectedIso $expectedStart -ActualIso ([string]$shellInfo.StartTimeUtc)
            $cmdOk = ($null -ne $shellInfo.CommandLine -and -not [string]::IsNullOrWhiteSpace($shellMarker) -and $shellInfo.CommandLine.Contains($shellMarker))

            if (-not ($isPowerShell -and $timeOk -and $cmdOk)) {
                Write-Warn "PID $shellPid failed $Label shell identity check (Name=$($shellInfo.Name)); refusing to stop unrelated process."
                $hadError = $true
                $shellStoppedOrAbsent = $false
            } else {
                $descendants = @(Get-DescendantPidsBottomUp -RootPid $shellPid)
                Write-Info "Stopping verified $Label window (PID $shellPid) and $($descendants.Count) child process(es)..."

                # Request graceful console close first
                try {
                    [void]$shellInfo.ProcessObj.CloseMainWindow()
                } catch {
                    # Continue to grace wait / fallback cleanup
                }

                $graceEnd = (Get-Date).AddSeconds($ProcessGraceSeconds)
                while ((Get-Date) -lt $graceEnd) {
                    $stillAlive = Get-Process -Id $shellPid -ErrorAction SilentlyContinue
                    if ($null -eq $stillAlive) {
                        break
                    }
                    Start-Sleep -Milliseconds 300
                }

                # Force-stop only remaining descendants that belong to this verified subtree, bottom-up
                foreach ($dPid in $descendants) {
                    $dProc = Get-Process -Id $dPid -ErrorAction SilentlyContinue
                    if ($null -ne $dProc) {
                        try {
                            Stop-Process -Id $dPid -Force -ErrorAction Stop
                        } catch {
                            # Ignore already-exited race; verify after loop
                        }
                    }
                }

                if ($null -ne (Get-Process -Id $shellPid -ErrorAction SilentlyContinue)) {
                    try {
                        Stop-Process -Id $shellPid -Force -ErrorAction Stop
                    } catch {
                        Write-Fail "Failed to stop tracked $Label window PID ${shellPid}: $($_.Exception.Message)"
                        $hadError = $true
                        $shellStoppedOrAbsent = $false
                    }
                }

                if ($shellStoppedOrAbsent) {
                    Write-Ok "Stopped tracked $Label window (PID $shellPid)."
                }
            }
        }
    }

    # 2. Verify and stop detached child PID only if it survived shell shutdown AND passes full identity check
    $childPidProp = Get-JsonProp $Entry 'childPid'
    if ($null -ne $childPidProp) {
        $childPid = [int]$childPidProp
        $childMatch = [string](Get-JsonProp $Entry 'childMatch')
        $expectedChildStart = [string](Get-JsonProp $Entry 'childStartTimeUtc')
        $childInfo = Get-ProcessInfoSafe -ProcessId $childPid

        if ($null -ne $childInfo) {
            $timeOk = Test-TimestampClose -ExpectedIso $expectedChildStart -ActualIso ([string]$childInfo.StartTimeUtc)
            $cmdOk = ($null -ne $childInfo.CommandLine -and -not [string]::IsNullOrWhiteSpace($childMatch) -and $childInfo.CommandLine.Contains($childMatch) -and $childInfo.CommandLine.Contains($ProjectRoot))
            if (-not ($timeOk -and $cmdOk)) {
                Write-Warn "Child PID $childPid failed $Label process identity verification; leaving untouched."
            } else {
                $childDescendants = @(Get-DescendantPidsBottomUp -RootPid $childPid)
                foreach ($cdPid in $childDescendants) {
                    if ($null -ne (Get-Process -Id $cdPid -ErrorAction SilentlyContinue)) {
                        Stop-Process -Id $cdPid -Force -ErrorAction SilentlyContinue
                    }
                }
                try {
                    Stop-Process -Id $childPid -Force -ErrorAction Stop
                    Write-Ok "Stopped verified $Label child process (PID $childPid)."
                } catch {
                    Write-Fail "Failed to stop verified $Label child PID ${childPid}: $($_.Exception.Message)"
                    $hadError = $true
                    $childStoppedOrAbsent = $false
                }
            }
        }
    }

    return [pscustomobject]@{
        Clean          = (-not $hadError) -and $shellStoppedOrAbsent -and $childStoppedOrAbsent
        RemainingEntry = if ($hadError -or -not $shellStoppedOrAbsent -or -not $childStoppedOrAbsent) { $Entry } else { $null }
    }
}

# ==============================================================================
# Step 1: Stop tracked Frontend & Backend processes (reverse order)
# ==============================================================================
Write-Info "RESERVA Project Root: $ProjectRoot"

$allAppsClean = $true
$remainingBackend = $null
$remainingFrontend = $null
$stateFileExisted = Test-Path -LiteralPath $StateFile

if ($stateFileExisted) {
    $parsedState = $null
    try {
        $rawState = Get-Content -LiteralPath $StateFile -Raw -Encoding UTF8
        if (-not [string]::IsNullOrWhiteSpace($rawState)) {
            $parsedState = $rawState | ConvertFrom-Json
        }
    } catch {
        Write-Fail "Could not parse tracking file ($StateFile): $($_.Exception.Message). Will not terminate any Python or Node processes blindly."
        $allAppsClean = $false
    }

    if ($null -ne $parsedState) {
        $rawStateRoot = Get-JsonProp $parsedState 'projectRoot'
        if ($null -ne $rawStateRoot) {
            $stateRoot = Normalize-PgPath ([string]$rawStateRoot)
            $currentRoot = Normalize-PgPath $ProjectRoot
            if (-not [string]::IsNullOrWhiteSpace($stateRoot) -and $stateRoot -ne $currentRoot) {
                Write-Fail "Tracking file belongs to a different path ('$rawStateRoot'). Refusing to stop processes."
                exit 1
            }
        }

        $frontendEntry = Get-JsonProp $parsedState 'frontend'
        $backendEntry = Get-JsonProp $parsedState 'backend'

        $frontendResult = Stop-VerifiedTrackedEntry -Label 'frontend' -Entry $frontendEntry
        $backendResult = Stop-VerifiedTrackedEntry -Label 'backend' -Entry $backendEntry

        $remainingFrontend = $frontendResult.RemainingEntry
        $remainingBackend = $backendResult.RemainingEntry
        $allAppsClean = $frontendResult.Clean -and $backendResult.Clean
    }
} else {
    Write-Info "No process-tracking file found at '$StateFile'. No frontend or backend processes started by start-reserva.ps1 to stop."
}

# ==============================================================================
# Step 2: Gracefully stop RESERVA PostgreSQL 18 (scratch/pgdata, port 5433 ONLY)
# Never touch Windows PostgreSQL service on port 5432.
# ==============================================================================
$pgStoppedCleanly = $false

if (-not (Test-Path -LiteralPath $PgCtl)) {
    Write-Fail "PostgreSQL 18 pg_ctl.exe not found at '$PgCtl'."
    exit 1
}
if (-not (Test-Path -LiteralPath $PgDataDir)) {
    Write-Fail "RESERVA data directory not found at '$PgDataDir'."
    exit 1
}

# Safety check: verify postmaster.pid / postmaster.opts belong to 5433 and scratch/pgdata, NEVER 5432
$normalizedPgDataDir = Normalize-PgPath $PgDataDir
if (Test-Path -LiteralPath $PgPidFile) {
    $pidLines = @(Get-Content -LiteralPath $PgPidFile -ErrorAction SilentlyContinue)
    if ($pidLines.Count -ge 4) {
        $pidDir = Normalize-PgPath $pidLines[1]
        $pidPort = $pidLines[3].Trim()
        if ($pidPort -eq "$ProtectedPgPort") {
            Write-Fail "Safety abort: '$PgPidFile' references protected port $ProtectedPgPort."
            exit 1
        }
        if (-not [string]::IsNullOrWhiteSpace($pidDir) -and $pidDir -ne $normalizedPgDataDir) {
            Write-Fail "Safety abort: '$PgPidFile' path '$pidDir' does not match '$normalizedPgDataDir'."
            exit 1
        }
    }
}

if (Test-Path -LiteralPath $PgOptsFile) {
    $optsText = Get-Content -LiteralPath $PgOptsFile -Raw -ErrorAction SilentlyContinue
    if ($optsText -match '(?<!\d)5432(?!\d)' -and $optsText -notmatch "(?<!\d)$PgPort(?!\d)") {
        Write-Fail "Safety abort: '$PgOptsFile' references protected port $ProtectedPgPort."
        exit 1
    }
}

Write-Info "Checking RESERVA PostgreSQL cluster status in '$PgDataDir'..."
$pgStatus = Invoke-NativeCapture -FilePath $PgCtl -ArgumentList @('status', '-D', $PgDataDir)

if ($pgStatus.ExitCode -ne 0) {
    Write-Ok "RESERVA PostgreSQL (scratch/pgdata, port $PgPort) is already stopped."
    $pgStoppedCleanly = $true
} else {
    Write-Info "Gracefully stopping RESERVA PostgreSQL (scratch/pgdata, port $PgPort) using pg_ctl fast mode..."
    $stopRes = Invoke-NativeCapture -FilePath $PgCtl -ArgumentList @(
        'stop',
        '-D', $PgDataDir,
        '-m', 'fast',
        '-w',
        '-t', "$PostgresTimeoutSeconds"
    )

    if ($stopRes.ExitCode -ne 0) {
        if (-not [string]::IsNullOrWhiteSpace($stopRes.Output)) {
            Write-Fail "pg_ctl stop output: $($stopRes.Output)"
        }
        Write-Fail "Failed to gracefully stop RESERVA PostgreSQL (exit code $($stopRes.ExitCode))."
        exit 1
    }

    $postStatus = Invoke-NativeCapture -FilePath $PgCtl -ArgumentList @('status', '-D', $PgDataDir)
    if ($postStatus.ExitCode -ne 0) {
        Write-Ok "RESERVA PostgreSQL (scratch/pgdata, port $PgPort) stopped cleanly."
        $pgStoppedCleanly = $true
    } else {
        Write-Fail 'pg_ctl stop returned 0, but pg_ctl status still reports the cluster as running.'
        exit 1
    }
}

# ==============================================================================
# Step 3: Clean up ONLY start-reserva.ps1 tracking file after clean shutdown
# ==============================================================================
if ($stateFileExisted) {
    if ($allAppsClean -and $pgStoppedCleanly) {
        Remove-Item -LiteralPath $StateFile -Force -ErrorAction Stop
        Write-Ok "Removed process-tracking file: $StateFile"
    } elseif ($null -ne $remainingBackend -or $null -ne $remainingFrontend) {
        $updatedPayload = [ordered]@{
            projectRoot = $ProjectRoot
            updatedAt   = [datetime]::UtcNow.ToString('o')
            backend     = $remainingBackend
            frontend    = $remainingFrontend
        } | ConvertTo-Json -Depth 5
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($StateFile, $updatedPayload + [Environment]::NewLine, $utf8NoBom)
        Write-Warn "Kept unstopped tracking entries in: $StateFile"
    }
}

Write-Host ''
if ($allAppsClean -and $pgStoppedCleanly) {
    Write-Ok 'RESERVA shutdown completed cleanly. Windows PostgreSQL service on port 5432 was left untouched.'
    exit 0
} else {
    Write-Fail 'RESERVA shutdown finished with warnings or incomplete process stops. Check messages above.'
    exit 1
}
