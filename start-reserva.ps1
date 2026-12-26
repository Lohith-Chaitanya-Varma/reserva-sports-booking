[CmdletBinding()]
param(
    [int]$PostgresTimeoutSeconds = 45,
    [int]$BackendTimeoutSeconds = 45,
    [int]$FrontendTimeoutSeconds = 30
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

# ==============================================================================
# RESERVA Startup Script (Windows PowerShell)
# Starts PostgreSQL 18 (port 5433, scratch/pgdata), FastAPI backend (port 8000),
# and Vite React frontend (port 5173) safely without disturbing port 5432.
# ==============================================================================

$ProjectRoot = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$BackendDir = Join-Path $ProjectRoot 'backend'
$BackendPython = Join-Path $BackendDir '.venv\Scripts\python.exe'
$BackendEntryFile = Join-Path $BackendDir 'app\main.py'
$FrontendDir = Join-Path $ProjectRoot 'frontend'
$FrontendPackageJson = Join-Path $FrontendDir 'package.json'

$PgBinDir = 'C:\Program Files\PostgreSQL\18\bin'
$PgCtl = Join-Path $PgBinDir 'pg_ctl.exe'
$PgIsReady = Join-Path $PgBinDir 'pg_isready.exe'
$PgDataDir = Join-Path $ProjectRoot 'scratch\pgdata'
$PgVersionFile = Join-Path $PgDataDir 'PG_VERSION'
$PgPidFile = Join-Path $PgDataDir 'postmaster.pid'
$PgOptsFile = Join-Path $PgDataDir 'postmaster.opts'

$ScratchDir = Join-Path $ProjectRoot 'scratch'
$LogDir = Join-Path $ScratchDir 'logs'
$PgLogFile = Join-Path $LogDir 'postgres-5433.log'
$LegacyPgLogFile = Join-Path $PgDataDir 'startup.log'
$StateFile = Join-Path $ScratchDir 'reserva-processes.json'

$PgPort = 5433
$ProtectedPgPort = 5432
$PgUser = 'reserva_user'
$PgDatabase = 'reserva_db'

$BackendPort = 8000
$BackendHost = '127.0.0.1'
$BackendHealthUrl = "http://${BackendHost}:${BackendPort}/api/v1/health"
$BackendWindowTitle = 'RESERVA Backend (FastAPI :8000)'

$FrontendPort = 5173
$FrontendUrl = "http://localhost:${FrontendPort}"
$FrontendProbeUrl = "http://127.0.0.1:${FrontendPort}"
$FrontendWindowTitle = 'RESERVA Frontend (Vite :5173)'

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

function Get-ListeningPidsOnPort([int]$Port) {
    $pids = New-Object System.Collections.Generic.List[int]

    if (Get-Command -Name 'Get-NetTCPConnection' -ErrorAction SilentlyContinue) {
        try {
            $conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop
            foreach ($c in $conns) {
                if ($c.OwningProcess -gt 0 -and -not $pids.Contains([int]$c.OwningProcess)) {
                    $pids.Add([int]$c.OwningProcess)
                }
            }
            return @($pids.ToArray())
        } catch {
            # Fall through to netstat fallback if Get-NetTCPConnection fails
        }
    }

    $netstatResult = Invoke-NativeCapture -FilePath 'netstat.exe' -ArgumentList @('-ano', '-p', 'TCP')
    if ($netstatResult.ExitCode -eq 0 -and -not [string]::IsNullOrWhiteSpace($netstatResult.Output)) {
        $lines = $netstatResult.Output -split "`r?`n"
        foreach ($line in $lines) {
            if ($line -match '^\s*TCP\s+(\S+):(\d+)\s+\S+\s+LISTENING\s+(\d+)\s*$') {
                if ([int]$Matches[2] -eq $Port) {
                    $ownerPid = [int]$Matches[3]
                    if ($ownerPid -gt 0 -and -not $pids.Contains($ownerPid)) {
                        $pids.Add($ownerPid)
                    }
                }
            }
        }
    }

    return @($pids.ToArray())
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
        ProcessId     = $ProcessId
        Name          = $proc.ProcessName
        StartTimeUtc  = $startUtc
        CommandLine   = $cmdLine
    }
}

function Get-PostgresProcessesUsingDataDir([string]$NormalizedTargetDir) {
    try {
        $pgProcs = Get-CimInstance -ClassName Win32_Process -Filter "Name = 'postgres.exe'" -ErrorAction Stop
    } catch {
        return [pscustomobject]@{
            QuerySucceeded = $false
            Matches        = @()
            Error          = $_.Exception.Message
        }
    }

    $foundProcs = New-Object System.Collections.Generic.List[object]
    foreach ($p in $pgProcs) {
        $cmd = [string]$p.CommandLine
        if ([string]::IsNullOrWhiteSpace($cmd)) {
            # Elevated Windows services (such as the port 5432 service) may have an unreadable CommandLine;
            # never assume they belong to scratch/pgdata or disturb them.
            continue
        }
        $normalizedCmd = Normalize-PgPath $cmd
        if ($normalizedCmd.Contains($NormalizedTargetDir)) {
            $foundProcs.Add([pscustomobject]@{
                ProcessId   = [int]$p.ProcessId
                CommandLine = $cmd
            })
        }
    }

    return [pscustomobject]@{
        QuerySucceeded = $true
        Matches        = $foundProcs.ToArray()
        Error          = $null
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

function Read-TrackingState {
    if (-not (Test-Path -LiteralPath $StateFile)) {
        return $null
    }
    try {
        $raw = Get-Content -LiteralPath $StateFile -Raw -Encoding UTF8
        if ([string]::IsNullOrWhiteSpace($raw)) {
            return $null
        }
        return ($raw | ConvertFrom-Json)
    } catch {
        Write-Warn "Existing tracking file ($StateFile) could not be parsed cleanly; ignoring stale tracking metadata."
        return $null
    }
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

function Test-TrackedEntryAlive($Entry) {
    if ($null -eq $Entry) {
        return $false
    }

    $shellPid = Get-JsonProp $Entry 'shellPid'
    if ($null -ne $shellPid) {
        $shellPidInt = [int]$shellPid
        $shellStart = [string](Get-JsonProp $Entry 'shellStartTimeUtc')
        $shellMarker = [string](Get-JsonProp $Entry 'shellMarker')
        $info = Get-ProcessInfoSafe -ProcessId $shellPidInt
        if ($null -ne $info -and ($info.Name -in @('powershell', 'pwsh'))) {
            $timeMatches = Test-TimestampClose -ExpectedIso $shellStart -ActualIso ([string]$info.StartTimeUtc)
            $cmdMatches = ($null -ne $info.CommandLine -and -not [string]::IsNullOrWhiteSpace($shellMarker) -and $info.CommandLine.Contains($shellMarker))
            if ($timeMatches -and $cmdMatches) {
                return $true
            }
        }
    }

    $childPid = Get-JsonProp $Entry 'childPid'
    if ($null -ne $childPid) {
        $childPidInt = [int]$childPid
        $childStart = [string](Get-JsonProp $Entry 'childStartTimeUtc')
        $childMatch = [string](Get-JsonProp $Entry 'childMatch')
        $childInfo = Get-ProcessInfoSafe -ProcessId $childPidInt
        if ($null -ne $childInfo) {
            $timeMatches = Test-TimestampClose -ExpectedIso $childStart -ActualIso ([string]$childInfo.StartTimeUtc)
            $cmdMatches = ($null -ne $childInfo.CommandLine -and -not [string]::IsNullOrWhiteSpace($childMatch) -and $childInfo.CommandLine.Contains($childMatch) -and $childInfo.CommandLine.Contains($ProjectRoot))
            if ($timeMatches -and $cmdMatches) {
                return $true
            }
        }
    }

    return $false
}

function Save-TrackingState($BackendRecord, $FrontendRecord) {
    if ($null -eq $BackendRecord -and $null -eq $FrontendRecord) {
        if (Test-Path -LiteralPath $StateFile) {
            Remove-Item -LiteralPath $StateFile -Force -ErrorAction SilentlyContinue
        }
        return
    }

    if (-not (Test-Path -LiteralPath $ScratchDir)) {
        New-Item -ItemType Directory -Path $ScratchDir -Force | Out-Null
    }

    $payload = [ordered]@{
        projectRoot = $ProjectRoot
        updatedAt   = [datetime]::UtcNow.ToString('o')
        backend     = $BackendRecord
        frontend    = $FrontendRecord
    }

    $json = $payload | ConvertTo-Json -Depth 5
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($StateFile, $json + [Environment]::NewLine, $utf8NoBom)
}

function Test-PgAcceptingConnections {
    $res = Invoke-NativeCapture -FilePath $PgIsReady -ArgumentList @(
        '-h', '127.0.0.1',
        '-p', "$PgPort",
        '-U', $PgUser,
        '-d', $PgDatabase
    )
    return ($res.ExitCode -eq 0)
}

function Show-PostgresLogHint {
    Write-Fail "Check the RESERVA PostgreSQL log at: $PgLogFile"
    if (Test-Path -LiteralPath $LegacyPgLogFile) {
        Write-Info "Previous cluster startup log is also at: $LegacyPgLogFile"
    }
    if (Test-Path -LiteralPath $PgLogFile) {
        Write-Host '--- Last 15 lines of postgres-5433.log ---' -ForegroundColor DarkGray
        Get-Content -LiteralPath $PgLogFile -Tail 15 -ErrorAction SilentlyContinue | ForEach-Object {
            Write-Host "  $_" -ForegroundColor DarkGray
        }
        Write-Host '-----------------------------------------' -ForegroundColor DarkGray
    }
}

function Test-BackendHealth {
    try {
        $resp = Invoke-RestMethod -Uri $BackendHealthUrl -Method Get -TimeoutSec 3 -ErrorAction Stop
        if ($null -eq $resp) {
            return [pscustomobject]@{ Reachable = $false; Healthy = $false; Payload = $null; Reason = 'Empty response' }
        }
        $statusVal = [string](Get-JsonProp $resp 'status')
        $dbObj = Get-JsonProp $resp 'database'
        $dbStatusVal = [string](Get-JsonProp $dbObj 'status')
        $isHealthy = ($statusVal -eq 'healthy') -and ($dbStatusVal -eq 'connected')
        return [pscustomobject]@{
            Reachable = $true
            Healthy   = $isHealthy
            Payload   = $resp
            Reason    = if ($isHealthy) { 'healthy' } else { "status=$statusVal, db=$dbStatusVal" }
        }
    } catch {
        return [pscustomobject]@{
            Reachable = $false
            Healthy   = $false
            Payload   = $null
            Reason    = $_.Exception.Message
        }
    }
}

function Test-FrontendReachable {
    foreach ($probeUrl in @($FrontendProbeUrl, $FrontendUrl)) {
        try {
            $resp = Invoke-WebRequest -Uri $probeUrl -Method Get -UseBasicParsing -TimeoutSec 3 -ErrorAction Stop
            if ($resp.StatusCode -ge 200 -and $resp.StatusCode -lt 400) {
                $body = [string]$resp.Content
                $looksLikeApp = ($body -match 'vite' -or $body -match 'RESERVA' -or $body -match 'id="root"')
                return [pscustomobject]@{
                    Reachable    = $true
                    LooksLikeApp = $looksLikeApp
                    StatusCode   = [int]$resp.StatusCode
                    Url          = $probeUrl
                }
            }
        } catch {
            # Try next probe URL
        }
    }

    return [pscustomobject]@{
        Reachable    = $false
        LooksLikeApp = $false
        StatusCode   = 0
        Url          = $null
    }
}

function Find-ChildProcessRecord {
    param(
        [Parameter(Mandatory = $true)][int]$ShellPid,
        [Parameter(Mandatory = $true)][string]$PreferredExePattern,
        [Parameter(Mandatory = $true)][string]$PreferredCmdMarker,
        [Parameter(Mandatory = $true)][string]$ChildMatchLabel,
        [Parameter(Mandatory = $true)][int]$Port
    )

    try {
        $allProcs = Get-CimInstance -ClassName Win32_Process -ErrorAction Stop
    } catch {
        return $null
    }

    $byParent = @{}
    $byId = @{}
    foreach ($p in $allProcs) {
        $pidInt = [int]$p.ProcessId
        $ppidInt = [int]$p.ParentProcessId
        $byId[$pidInt] = $p
        if (-not $byParent.ContainsKey($ppidInt)) {
            $byParent[$ppidInt] = New-Object System.Collections.Generic.List[object]
        }
        $byParent[$ppidInt].Add($p)
    }

    $queue = New-Object System.Collections.Generic.Queue[int]
    $visited = New-Object System.Collections.Generic.HashSet[int]
    $descendants = New-Object System.Collections.Generic.List[object]
    $queue.Enqueue($ShellPid)
    [void]$visited.Add($ShellPid)

    while ($queue.Count -gt 0) {
        $current = $queue.Dequeue()
        if ($byParent.ContainsKey($current)) {
            foreach ($child in $byParent[$current]) {
                $cid = [int]$child.ProcessId
                if ($visited.Add($cid)) {
                    $descendants.Add($child)
                    $queue.Enqueue($cid)
                }
            }
        }
    }

    # Prefer the descendant matching both our command marker and this ProjectRoot
    $candidate = $null
    foreach ($d in $descendants) {
        $name = [string]$d.Name
        $cmd = [string]$d.CommandLine
        if ($name -match $PreferredExePattern -and $cmd.Contains($PreferredCmdMarker) -and $cmd.Contains($ProjectRoot)) {
            $candidate = $d
            break
        }
    }

    # Fallback: check descendant listening on target port whose CommandLine belongs to ProjectRoot
    if ($null -eq $candidate) {
        $portPids = Get-ListeningPidsOnPort -Port $Port
        foreach ($d in $descendants) {
            $cmd = [string]$d.CommandLine
            if (($portPids -contains ([int]$d.ProcessId)) -and $cmd.Contains($ProjectRoot)) {
                $candidate = $d
                break
            }
        }
    }

    if ($null -eq $candidate) {
        return $null
    }

    $cInfo = Get-ProcessInfoSafe -ProcessId ([int]$candidate.ProcessId)
    return [ordered]@{
        childPid          = [int]$candidate.ProcessId
        childStartTimeUtc = if ($null -ne $cInfo) { $cInfo.StartTimeUtc } else { $null }
        childMatch        = $ChildMatchLabel
    }
}

# ==============================================================================
# Step 0: Pre-flight path verification (read-only checks)
# ==============================================================================
Write-Info "RESERVA Project Root: $ProjectRoot"

foreach ($requiredPath in @(
    @{ Path = $PgCtl; Label = 'PostgreSQL 18 pg_ctl.exe' },
    @{ Path = $PgIsReady; Label = 'PostgreSQL 18 pg_isready.exe' },
    @{ Path = $PgDataDir; Label = 'RESERVA PostgreSQL data directory (scratch/pgdata)' },
    @{ Path = $PgVersionFile; Label = 'RESERVA PostgreSQL PG_VERSION marker' },
    @{ Path = $BackendPython; Label = 'Backend virtualenv Python (backend/.venv/Scripts/python.exe)' },
    @{ Path = $BackendEntryFile; Label = 'FastAPI entrypoint (backend/app/main.py)' },
    @{ Path = $FrontendPackageJson; Label = 'Frontend package.json (frontend/package.json)' }
)) {
    if (-not (Test-Path -LiteralPath $requiredPath.Path)) {
        Write-Fail "Missing required component: $($requiredPath.Label) at '$($requiredPath.Path)'."
        exit 1
    }
}

if (-not (Test-Path -LiteralPath $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
}

$existingState = Read-TrackingState
$existingBackendProp = Get-JsonProp $existingState 'backend'
$existingFrontendProp = Get-JsonProp $existingState 'frontend'
$backendRecord = if (Test-TrackedEntryAlive $existingBackendProp) { $existingBackendProp } else { $null }
$frontendRecord = if (Test-TrackedEntryAlive $existingFrontendProp) { $existingFrontendProp } else { $null }

# ==============================================================================
# Step 1: PostgreSQL 18 (Port 5433, scratch/pgdata ONLY -- never touch port 5432)
# ==============================================================================
Write-Info "Checking RESERVA PostgreSQL cluster (port $PgPort, data dir: $PgDataDir)..."

# Safety guard: ensure postmaster.opts never points this cluster at port 5432
if (Test-Path -LiteralPath $PgOptsFile) {
    $optsText = Get-Content -LiteralPath $PgOptsFile -Raw -ErrorAction SilentlyContinue
    if ($optsText -match '(?<!\d)5432(?!\d)' -and $optsText -notmatch "(?<!\d)$PgPort(?!\d)") {
        Write-Fail "Refusing to start: $PgOptsFile references protected port $ProtectedPgPort instead of $PgPort."
        exit 1
    }
}

$normalizedPgDataDir = Normalize-PgPath $PgDataDir
$pgCtlStatus = Invoke-NativeCapture -FilePath $PgCtl -ArgumentList @('status', '-D', $PgDataDir)
$port5433Pids = @(Get-ListeningPidsOnPort -Port $PgPort)
$pgReadyNow = Test-PgAcceptingConnections

if ($pgCtlStatus.ExitCode -eq 0 -and $pgReadyNow) {
    Write-Ok "RESERVA PostgreSQL is already running and accepting connections on port $PgPort."
} elseif ($pgCtlStatus.ExitCode -eq 0 -and -not $pgReadyNow) {
    Write-Info "RESERVA PostgreSQL process is starting or recovering; waiting up to ${PostgresTimeoutSeconds}s for port $PgPort..."
    $deadline = (Get-Date).AddSeconds($PostgresTimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-PgAcceptingConnections) {
            $pgReadyNow = $true
            break
        }
        Start-Sleep -Seconds 1
    }
    if (-not $pgReadyNow) {
        Write-Fail "RESERVA PostgreSQL did not accept connections on port $PgPort within ${PostgresTimeoutSeconds}s."
        Show-PostgresLogHint
        exit 1
    }
    Write-Ok "RESERVA PostgreSQL is now accepting connections on port $PgPort."
} else {
    # pg_ctl status reports no server running for scratch/pgdata.
    # Check if port 5433 is already bound by a non-pgdata process or invisible session first.
    if ($pgReadyNow -or $port5433Pids.Count -gt 0) {
        $pgAcceptsOther = $pgReadyNow
        if ($pgAcceptsOther -and (Test-Path -LiteralPath $PgPidFile)) {
            $pidLines = @(Get-Content -LiteralPath $PgPidFile -ErrorAction SilentlyContinue)
            if ($pidLines.Count -ge 4 -and (Normalize-PgPath $pidLines[1]) -eq $normalizedPgDataDir -and $pidLines[3].Trim() -eq "$PgPort") {
                Write-Warn "Port $PgPort is already accepting connections for scratch/pgdata (PID $($pidLines[0].Trim()))."
                Write-Ok "Proceeding with existing RESERVA PostgreSQL cluster on port $PgPort."
            } else {
                Write-Fail "Port $PgPort is already occupied (PIDs: $($port5433Pids -join ', ')), and does not match $PgDataDir."
                exit 1
            }
        } else {
            Write-Fail "Port $PgPort is already in use (PIDs: $($port5433Pids -join ', ')), while pg_ctl status reports scratch/pgdata is stopped."
            exit 1
        }
    } else {
        # Safe stale postmaster.pid check before calling pg_ctl start
        if (Test-Path -LiteralPath $PgPidFile) {
            Write-Warn "Found existing postmaster.pid while pg_ctl status reports no server running. Verifying whether it is stale..."
            $pidLines = @(Get-Content -LiteralPath $PgPidFile -ErrorAction SilentlyContinue)

            # Verify no running postgres.exe process in OS is using scratch/pgdata
            $pgProcScan = Get-PostgresProcessesUsingDataDir -NormalizedTargetDir $normalizedPgDataDir
            if (-not $pgProcScan.QuerySucceeded) {
                Write-Fail "Cannot verify running postgres.exe processes ($($pgProcScan.Error)). Refusing to touch postmaster.pid safely."
                Show-PostgresLogHint
                exit 1
            }
            if ($pgProcScan.Matches.Count -gt 0) {
                $activeList = ($pgProcScan.Matches | ForEach-Object { "PID $($_.ProcessId)" }) -join ', '
                Write-Fail "Data directory '$PgDataDir' is currently in use by PostgreSQL ($activeList). Refusing to alter postmaster.pid."
                Show-PostgresLogHint
                exit 1
            }

            if ($pidLines.Count -ge 4) {
                $recordedPidText = $pidLines[0].Trim()
                $recordedDir = Normalize-PgPath $pidLines[1]
                $recordedPort = $pidLines[3].Trim()

                if ($recordedPort -eq "$ProtectedPgPort") {
                    Write-Fail "Refusing recovery: postmaster.pid references protected port $ProtectedPgPort."
                    exit 1
                }
                if (-not [string]::IsNullOrWhiteSpace($recordedDir) -and $recordedDir -ne $normalizedPgDataDir) {
                    Write-Fail "Refusing recovery: postmaster.pid data path '$recordedDir' does not match '$normalizedPgDataDir'."
                    exit 1
                }

                $recordedPid = 0
                if ([int]::TryParse($recordedPidText, [ref]$recordedPid) -and $recordedPid -gt 0) {
                    $existingPidInfo = Get-ProcessInfoSafe -ProcessId $recordedPid
                    if ($null -ne $existingPidInfo) {
                        if ($existingPidInfo.Name -ieq 'postgres') {
                            Write-Fail "Recorded PID $recordedPid in postmaster.pid is a running postgres.exe process. Refusing to remove lockfile."
                            Show-PostgresLogHint
                            exit 1
                        }
                        Write-Warn "Recorded PID $recordedPid in postmaster.pid is now an unrelated process ('$($existingPidInfo.Name)'); OS reused the PID after an unclean PostgreSQL exit."
                    } else {
                        Write-Info "Confirmed recorded PID $recordedPid in postmaster.pid is not running."
                    }
                } else {
                    Write-Warn 'postmaster.pid PID header is empty or invalid.'
                }
            } else {
                Write-Warn 'postmaster.pid is truncated or malformed.'
            }

            # All safety checks passed: archive stale postmaster.pid (never blindly delete database files)
            $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
            $archivedPidFile = Join-Path $PgDataDir "postmaster.pid.stale-$stamp"
            Move-Item -LiteralPath $PgPidFile -Destination $archivedPidFile -Force
            Write-Ok "Confirmed stale lockfile and archived it to: $archivedPidFile"
        }

        Write-Info "Starting RESERVA PostgreSQL 18 on port $PgPort via pg_ctl..."

        # Launch pg_ctl using ProcessStartInfo with CreateNoWindow=true and no PowerShell 2>&1 pipes:
        # - Avoids PowerShell pipe-EOF deadlock caused by long-lived postgres.exe inheriting stdout/stderr.
        # - Allocates CreateNoWindow so Ctrl+C in the caller terminal does not signal postgres.exe.
        # - Uses -W so PowerShell monitors readiness independently via pg_ctl status and pg_isready.
        $pgPsi = New-Object System.Diagnostics.ProcessStartInfo
        $pgPsi.FileName = $PgCtl
        $pgPsi.WorkingDirectory = $ProjectRoot
        $pgPsi.Arguments = "start -D `"$PgDataDir`" -l `"$PgLogFile`" -o `"-p $PgPort`" -W"
        $pgPsi.UseShellExecute = $false
        $pgPsi.CreateNoWindow = $true
        $pgPsi.RedirectStandardOutput = $false
        $pgPsi.RedirectStandardError = $false

        $pgCtlProc = [System.Diagnostics.Process]::Start($pgPsi)
        if ($null -eq $pgCtlProc) {
            Write-Fail 'Failed to start pg_ctl.exe process.'
            Show-PostgresLogHint
            exit 1
        }

        try {
            if (-not $pgCtlProc.WaitForExit(10000)) {
                Write-Fail 'pg_ctl start -W did not return within 10s.'
                Show-PostgresLogHint
                exit 1
            }
            $pgCtlProc.WaitForExit()
            if ($pgCtlProc.ExitCode -ne 0) {
                Write-Fail "Failed to launch RESERVA PostgreSQL cluster via pg_ctl (exit code $($pgCtlProc.ExitCode))."
                Show-PostgresLogHint
                exit 1
            }
        } finally {
            $pgCtlProc.Dispose()
        }

        # Independently verify exact scratch/pgdata server state (pg_ctl status) and port 5433 acceptance (pg_isready).
        $pgDeadline = (Get-Date).AddSeconds($PostgresTimeoutSeconds)
        $pgStartTime = Get-Date
        $pgReadyAfterStart = $false

        while ((Get-Date) -lt $pgDeadline) {
            $statusCheck = Invoke-NativeCapture -FilePath $PgCtl -ArgumentList @('status', '-D', $PgDataDir)
            $isReadyCheck = Test-PgAcceptingConnections

            if ($statusCheck.ExitCode -eq 0 -and $isReadyCheck) {
                $pgReadyAfterStart = $true
                break
            }

            if (((Get-Date) - $pgStartTime).TotalSeconds -ge 4 -and $statusCheck.ExitCode -ne 0) {
                $liveScan = Get-PostgresProcessesUsingDataDir -NormalizedTargetDir $normalizedPgDataDir
                if ($liveScan.QuerySucceeded -and $liveScan.Matches.Count -eq 0) {
                    Write-Fail "RESERVA PostgreSQL exited unexpectedly during startup for '$PgDataDir'."
                    Show-PostgresLogHint
                    exit 1
                }
            }

            Start-Sleep -Milliseconds 500
        }

        if (-not $pgReadyAfterStart) {
            Write-Fail "RESERVA PostgreSQL did not become ready on port $PgPort for '$PgDataDir' within ${PostgresTimeoutSeconds}s."
            Show-PostgresLogHint
            exit 1
        }

        Write-Ok "RESERVA PostgreSQL 18 started and is accepting connections on port $PgPort."
    }
}

# ==============================================================================
# Step 2: FastAPI Backend (Port 8000)
# ==============================================================================
Write-Info "Checking RESERVA FastAPI backend on port $BackendPort..."
$port8000Pids = @(Get-ListeningPidsOnPort -Port $BackendPort)
$healthCheck = Test-BackendHealth

if ($healthCheck.Healthy) {
    $pidDesc = if ($port8000Pids.Count -gt 0) { "PID $($port8000Pids -join ', ')" } else { 'active listener' }
    Write-Ok "Backend is already running ($pidDesc) and reports healthy + connected to database. Skipping duplicate start."
} elseif ($port8000Pids.Count -gt 0) {
    $ownerDescs = @()
    foreach ($procId in $port8000Pids) {
        $pInfo = Get-ProcessInfoSafe -ProcessId $procId
        if ($null -ne $pInfo) {
            $ownerDescs += "PID $procId ($($pInfo.Name))"
        } else {
            $ownerDescs += "PID $procId"
        }
    }
    Write-Fail "Port $BackendPort is already in use by $($ownerDescs -join ', '), but $BackendHealthUrl is not healthy ($($healthCheck.Reason))."
    Write-Fail 'Resolve the existing port 8000 process before starting RESERVA backend.'
    exit 1
} else {
    Write-Info "Launching FastAPI backend (app.main:app on port $BackendPort) in a separate PowerShell window..."

    $escapedBackendDir = $BackendDir.Replace("'", "''")
    $escapedBackendPython = $BackendPython.Replace("'", "''")

    $backendScriptTemplate = @'
$Host.UI.RawUI.WindowTitle = '__TITLE__';
Set-Location -LiteralPath '__BACKEND_DIR__';
Write-Host 'Starting RESERVA FastAPI Backend on http://127.0.0.1:8000 ...' -ForegroundColor Cyan;
& '__PYTHON__' -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
'@
    $backendCommand = $backendScriptTemplate.
        Replace('__TITLE__', $BackendWindowTitle).
        Replace('__BACKEND_DIR__', $escapedBackendDir).
        Replace('__PYTHON__', $escapedBackendPython).
        Replace("`r`n", ' ').
        Replace("`n", ' ')

    $backendShellProc = Start-Process -FilePath 'powershell.exe' `
        -WorkingDirectory $BackendDir `
        -ArgumentList "-NoLogo -NoExit -Command `"$backendCommand`"" `
        -PassThru

    $shellInfo = Get-ProcessInfoSafe -ProcessId $backendShellProc.Id
    $backendDeadline = (Get-Date).AddSeconds($BackendTimeoutSeconds)
    $backendReady = $false
    $lastHealthReason = 'Waiting for backend startup...'

    while ((Get-Date) -lt $backendDeadline) {
        if ($backendShellProc.HasExited) {
            Write-Fail "Backend PowerShell window (PID $($backendShellProc.Id)) exited unexpectedly before passing health check (exit code $($backendShellProc.ExitCode))."
            exit 1
        }

        $probe = Test-BackendHealth
        if ($probe.Healthy) {
            $dbSection = Get-JsonProp $probe.Payload 'database'
            $ext = Get-JsonProp $dbSection 'required_extensions'
            $gistOk = ((Get-JsonProp $ext 'btree_gist') -eq $true)
            $cryptoOk = ((Get-JsonProp $ext 'pgcrypto') -eq $true)
            Write-Ok "Backend health endpoint reported status='healthy', database='connected', btree_gist=$gistOk, pgcrypto=$cryptoOk."
            $backendReady = $true
            break
        }
        $lastHealthReason = $probe.Reason
        Start-Sleep -Seconds 1
    }

    if (-not $backendReady) {
        Write-Fail "Backend did not report healthy database connectivity at $BackendHealthUrl within ${BackendTimeoutSeconds}s ($lastHealthReason)."
        Write-Fail "Inspect the '$BackendWindowTitle' window (PID $($backendShellProc.Id)) before continuing. Frontend will not be started."
        $childRecFail = Find-ChildProcessRecord -ShellPid $backendShellProc.Id -PreferredExePattern '^python' -PreferredCmdMarker 'app.main:app' -ChildMatchLabel 'app.main:app' -Port $BackendPort
        $backendRecord = [ordered]@{
            startedByScript   = $true
            shellPid          = [int]$backendShellProc.Id
            shellStartTimeUtc = if ($null -ne $shellInfo) { $shellInfo.StartTimeUtc } else { $null }
            shellMarker       = $BackendWindowTitle
            childPid          = if ($null -ne $childRecFail) { $childRecFail.childPid } else { $null }
            childStartTimeUtc = if ($null -ne $childRecFail) { $childRecFail.childStartTimeUtc } else { $null }
            childMatch        = 'app.main:app'
            port              = $BackendPort
        }
        Save-TrackingState -BackendRecord $backendRecord -FrontendRecord $frontendRecord
        exit 1
    }

    $childRec = Find-ChildProcessRecord -ShellPid $backendShellProc.Id -PreferredExePattern '^python' -PreferredCmdMarker 'app.main:app' -ChildMatchLabel 'app.main:app' -Port $BackendPort
    $backendRecord = [ordered]@{
        startedByScript   = $true
        shellPid          = [int]$backendShellProc.Id
        shellStartTimeUtc = if ($null -ne $shellInfo) { $shellInfo.StartTimeUtc } else { $null }
        shellMarker       = $BackendWindowTitle
        childPid          = if ($null -ne $childRec) { $childRec.childPid } else { $null }
        childStartTimeUtc = if ($null -ne $childRec) { $childRec.childStartTimeUtc } else { $null }
        childMatch        = 'app.main:app'
        port              = $BackendPort
    }
    Save-TrackingState -BackendRecord $backendRecord -FrontendRecord $frontendRecord
}

# ==============================================================================
# Step 3: Vite Frontend (Port 5173)
# ==============================================================================
Write-Info "Checking RESERVA frontend dev server on port $FrontendPort..."
$port5173Pids = @(Get-ListeningPidsOnPort -Port $FrontendPort)
$frontendCheck = Test-FrontendReachable

if ($frontendCheck.Reachable -and $frontendCheck.LooksLikeApp) {
    $pidDesc = if ($port5173Pids.Count -gt 0) { "PID $($port5173Pids -join ', ')" } else { 'active listener' }
    Write-Ok "Frontend is already running ($pidDesc) at $($frontendCheck.Url). Skipping duplicate start."
} elseif ($port5173Pids.Count -gt 0) {
    $ownerDescs = @()
    foreach ($procId in $port5173Pids) {
        $pInfo = Get-ProcessInfoSafe -ProcessId $procId
        if ($null -ne $pInfo) {
            $ownerDescs += "PID $procId ($($pInfo.Name))"
        } else {
            $ownerDescs += "PID $procId"
        }
    }
    Write-Fail "Port $FrontendPort is already in use by $($ownerDescs -join ', '), and did not respond as the RESERVA frontend."
    exit 1
} else {
    Write-Info "Launching Vite frontend (npm run dev on port $FrontendPort) in a separate PowerShell window..."

    $escapedFrontendDir = $FrontendDir.Replace("'", "''")
    $frontendScriptTemplate = @'
$Host.UI.RawUI.WindowTitle = '__TITLE__';
Set-Location -LiteralPath '__FRONTEND_DIR__';
Write-Host 'Starting RESERVA Frontend (npm run dev on http://localhost:5173) ...' -ForegroundColor Cyan;
& npm.cmd run dev
'@
    $frontendCommand = $frontendScriptTemplate.
        Replace('__TITLE__', $FrontendWindowTitle).
        Replace('__FRONTEND_DIR__', $escapedFrontendDir).
        Replace("`r`n", ' ').
        Replace("`n", ' ')

    $frontendShellProc = Start-Process -FilePath 'powershell.exe' `
        -WorkingDirectory $FrontendDir `
        -ArgumentList "-NoLogo -NoExit -Command `"$frontendCommand`"" `
        -PassThru

    $fShellInfo = Get-ProcessInfoSafe -ProcessId $frontendShellProc.Id
    $frontendDeadline = (Get-Date).AddSeconds($FrontendTimeoutSeconds)
    $frontendReady = $false

    while ((Get-Date) -lt $frontendDeadline) {
        if ($frontendShellProc.HasExited) {
            Write-Fail "Frontend PowerShell window (PID $($frontendShellProc.Id)) exited unexpectedly before Vite became reachable (exit code $($frontendShellProc.ExitCode))."
            exit 1
        }

        $probe = Test-FrontendReachable
        if ($probe.Reachable) {
            Write-Ok "Frontend dev server is reachable at $FrontendUrl (HTTP $($probe.StatusCode))."
            $frontendReady = $true
            break
        }
        Start-Sleep -Seconds 1
    }

    $fChildRec = Find-ChildProcessRecord -ShellPid $frontendShellProc.Id -PreferredExePattern '^(node|cmd)' -PreferredCmdMarker 'vite' -ChildMatchLabel 'vite' -Port $FrontendPort
    $frontendRecord = [ordered]@{
        startedByScript   = $true
        shellPid          = [int]$frontendShellProc.Id
        shellStartTimeUtc = if ($null -ne $fShellInfo) { $fShellInfo.StartTimeUtc } else { $null }
        shellMarker       = $FrontendWindowTitle
        childPid          = if ($null -ne $fChildRec) { $fChildRec.childPid } else { $null }
        childStartTimeUtc = if ($null -ne $fChildRec) { $fChildRec.childStartTimeUtc } else { $null }
        childMatch        = 'vite'
        port              = $FrontendPort
    }
    Save-TrackingState -BackendRecord $backendRecord -FrontendRecord $frontendRecord

    if (-not $frontendReady) {
        Write-Fail "Frontend dev server did not respond on $FrontendUrl within ${FrontendTimeoutSeconds}s. Check the '$FrontendWindowTitle' window (PID $($frontendShellProc.Id))."
        exit 1
    }
}

if ($null -ne $existingState -and $null -eq $backendRecord -and $null -eq $frontendRecord) {
    Save-TrackingState -BackendRecord $null -FrontendRecord $null
}

Write-Host ''
Write-Ok 'RESERVA startup checks complete:'
Write-Host "  - PostgreSQL 18 : port $PgPort ($PgDataDir)"
Write-Host "  - FastAPI API   : $BackendHealthUrl"
Write-Host "  - Frontend UI   : $FrontendUrl"
if (Test-Path -LiteralPath $StateFile) {
    Write-Host "  - Tracking file : $StateFile"
} else {
    Write-Host '  - Tracking file : none needed (services were already running externally)'
}
exit 0
