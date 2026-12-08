# Backup trigger for the video feed (owner approved 2026-11-18): GitHub skips many scheduled runs, so this laptop
# starts the "video-feed" workflow every 30 minutes while it is on. Uses the existing `gh` login; no token is
# read, printed or stored here. Skips when a sync succeeded under 20 minutes ago or one is already running,
# so it does not double up with the 7/37 GitHub schedule. Log: trigger.log next to this file (last 300 lines).
$ErrorActionPreference = 'Continue'
$repo = 'Sarbojit2004/shivansh-video-feed'
$gh = 'C:\Program Files\GitHub CLI\gh.exe'
$log = Join-Path $PSScriptRoot 'trigger.log'

function Log($msg) {
    $line = '{0}  {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg
    Add-Content -Path $log -Value $line -Encoding UTF8
    $all = Get-Content -Path $log -Encoding UTF8
    if ($all.Count -gt 300) { $all | Select-Object -Last 300 | Set-Content -Path $log -Encoding UTF8 }
}

try {
    $runs = & $gh run list -R $repo -w video-feed.yml -L 10 --json status,conclusion,createdAt 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $runs) { Log 'skip: gh could not reach GitHub (offline or not signed in)'; exit 0 }
    $runs = ($runs -join "`n") | ConvertFrom-Json
    if (@($runs | Where-Object { $_.status -ne 'completed' }).Count -gt 0) { Log 'skip: a sync is already running'; exit 0 }

    $ok = @($runs | Where-Object { $_.conclusion -eq 'success' })
    if ($ok.Count -gt 0) {
        $last = [datetime]::Parse($ok[0].createdAt, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::AdjustToUniversal)
        $mins = [int]((Get-Date).ToUniversalTime() - $last).TotalMinutes
        if ($mins -lt 20) { Log "skip: last successful sync $mins min ago"; exit 0 }
    } else { $mins = 'unknown' }

    # GitHub switches off scheduled jobs of public projects after 60 days without code changes: keep it switched on.
    & $gh workflow enable video-feed.yml -R $repo 2>$null | Out-Null
    & $gh workflow run video-feed.yml -R $repo 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { Log "started a sync (last successful sync $mins min ago)" }
    else { Log "could not start a sync (gh exit $LASTEXITCODE)" }
} catch {
    Log ('error: ' + $_.Exception.Message)
}

