# Reuse the existing scheduler on one machine. Default is strictly read-only.
[CmdletBinding()]
param(
    [ValidateSet('Check', 'Run', 'Publish')][string]$Mode = 'Check',
    [ValidateRange(1,366)][int]$Days = 14,
    [ValidateRange(1,7)][int]$Limit = 2,
    [ValidatePattern('^\d{4}-\d{2}-\d{2}$')][string]$Date,
    [string]$Python = 'python.exe'
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..\..\..')).Path
$runner = Join-Path $PSScriptRoot 'story.py'
$arguments = @('-I', '-X', 'utf8', $runner, "--$($Mode.ToLowerInvariant())", '--days', $Days, '--limit', $Limit)
if ($Date) { $arguments += @('--date', $Date) }
$exe = (Get-Command -Name $Python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
if ($Mode -eq 'Check') {
    & $exe @arguments
    exit $LASTEXITCODE
}

$logDir = Join-Path $root 'scripts\logs'
[void][IO.Directory]::CreateDirectory($logDir)
$log = Join-Path $logDir ("story_v2_{0}_{1}.log" -f (Get-Date -Format 'yyyyMMdd_HHmmss'), $PID)
$utf8 = New-Object Text.UTF8Encoding($false)
function Write-StoryLog([string]$Message) {
    [IO.File]::AppendAllText($log, "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $Message`r`n", $utf8)
}
$oldEncoding = [Console]::OutputEncoding
$rc = 1
try {
    [Console]::OutputEncoding = $utf8
    Write-StoryLog "Start mode=$Mode days=$Days limit=$Limit date=$Date"
    # Windows PowerShell turns redirected native stderr into ErrorRecords.
    # Do not let those suppress the program's own exit status.
    $ErrorActionPreference = 'Continue'
    & $exe @arguments 2>&1 | ForEach-Object { Write-StoryLog $_.ToString() }
    $rc = $LASTEXITCODE
    if ($null -eq $rc) { $rc = 1 }
    Write-Output "Exit=$rc log=$log"
} finally {
    [Console]::OutputEncoding = $oldEncoding
    Write-StoryLog "End exit=$rc"
}
exit $rc
