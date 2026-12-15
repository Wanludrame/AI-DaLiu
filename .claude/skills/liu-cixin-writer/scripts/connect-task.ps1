# Run on the existing publisher, not on another OneDrive replica.
# Default: inventory only. No creation, registration, credential or trigger changes.
[CmdletBinding(SupportsShouldProcess = $true, ConfirmImpact = 'High')]
param([switch]$Apply, [string]$Restore, [string]$Python = 'python.exe')
$ErrorActionPreference = 'Stop'
if ($Apply -and $Restore) { throw 'Choose Apply or Restore, not both.' }
$launcher = Join-Path $PSScriptRoot 'daily-story.ps1'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..\..\..')).Path
$old = Join-Path $env:USERPROFILE 'DailyDaLiu-Story.ps1'
$backupDir = Join-Path $env:LOCALAPPDATA 'DailyDaLiu\schedule-backups'
function Test-FileAction($task, $file) {
    if (@($task.Actions).Count -ne 1) { return $false }
    $action = $task.Actions[0]
    if (!$action.Arguments) { return $false }
    $command = [Environment]::ExpandEnvironmentVariables($action.Arguments)
    if ($action.Execute -match '(?i)(^|[\\/])conhost(?:\.exe)?"?$') {
        # conhost --headless powershell.exe ... wrapper (existing publisher uses this shape)
        if ($command -notmatch '(?i)(?:^|\s)(?:"[^"]*[\\/])?(?:powershell|pwsh)(?:\.exe)?"?(?:\s|-)') { return $false }
    } elseif ($action.Execute -notmatch '(?i)(^|[\\/])(?:powershell|pwsh)(?:\.exe)?"?$') { return $false }
    return $command -match ('(?i)(?:^|\s)-File\s+"?' + [regex]::Escape($file) + '"?(?:\s|$)')
}
function Set-StoryAction($task, $action) {
    if ($task.State -ne 'Ready') { throw "Task is not idle and enabled: $($task.TaskName)" }
    $null = Set-ScheduledTask -TaskName $task.TaskName -TaskPath $task.TaskPath -Action $action
    $current = Get-ScheduledTask -TaskName $task.TaskName -TaskPath $task.TaskPath
    if ($current.Actions[0].Arguments -ne $action.Arguments -or $current.Actions[0].Execute -ne $action.Execute) {
        throw "Could not verify action for $($task.TaskName). Check the backup before retrying."
    }
    Write-Output "Verified: $($task.TaskPath)$($task.TaskName)"
}
if ($Restore) {
    $saved = Get-Content -LiteralPath $Restore -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($saved.Computer -ne $env:COMPUTERNAME -or $saved.Root -ne $root) { throw 'Wrong machine or checkout.' }
    foreach ($record in $saved.Tasks) {
        $task = Get-ScheduledTask -TaskName $record.Name -TaskPath $record.Path
        if (Test-FileAction $task $old) { continue }
        if (!(Test-FileAction $task $launcher)) { throw 'Unexpected task action. Check manually.' }
        $argsOld = @{ Execute=$record.Execute; Argument=$record.Arguments }
        if ($record.WorkingDirectory) { $argsOld.WorkingDirectory = $record.WorkingDirectory }
        $original = New-ScheduledTaskAction @argsOld
        if (!(Test-FileAction ([pscustomobject]@{Actions=@($original)}) $old)) { throw 'Unexpected backup action.' }
        if ($PSCmdlet.ShouldProcess($task.TaskName, 'Restore previous story action')) { Set-StoryAction $task $original }
    }
    return
}
$all = @(Get-ScheduledTask | Where-Object { $_.State -ne 'Disabled' })
$tasks = @($all | Where-Object { Test-FileAction $_ $old })
$updated = @($all | Where-Object { Test-FileAction $_ $launcher })
Write-Output "Existing story actions: $($tasks.Count); v2 actions: $($updated.Count)"
@($tasks + $updated) | Select-Object TaskName, TaskPath, State | Format-Table
if (!$Apply) { return }
if (!$tasks.Count -or !(Test-Path -LiteralPath $old -PathType Leaf)) {
    throw 'No matching legacy publisher here. No tasks changed. Do not enable the old DailyDaLiu task.'
}
if (@($tasks | Where-Object {$_.State -ne 'Ready'}).Count) { throw 'Wait for the previous job to finish.' }
$exe = (Get-Command -Name $Python -CommandType Application | Select-Object -First 1).Source
$null = Get-Command claude -ErrorAction Stop
$null = Get-Command git.exe -ErrorAction Stop
& $exe -I -X utf8 (Join-Path $PSScriptRoot 'story.py') --check
if ($LASTEXITCODE -ne 0) { throw 'Read-only preflight failed.' }
if (!$PSCmdlet.ShouldProcess(($tasks.TaskName -join ', '), 'Replace existing story actions with v2 (generation, Git commit and push to origin/master)')) { return }
[void][IO.Directory]::CreateDirectory($backupDir)
$backup = Join-Path $backupDir ("actions_{0}_{1}.json" -f (Get-Date -Format 'yyyyMMdd_HHmmss'),$PID)
$records = @(foreach ($t in $tasks) {
    $a = $t.Actions[0]
    [pscustomobject]@{Name=$t.TaskName; Path=$t.TaskPath; Execute=$a.Execute; Arguments=$a.Arguments; WorkingDirectory=$a.WorkingDirectory}
})
$record = [pscustomobject]@{Computer=$env:COMPUTERNAME;Root=$root;Tasks=$records}
$record | ConvertTo-Json -Depth 4 | Out-File -LiteralPath $backup -Encoding utf8 -NoClobber
Write-Output "Backup: $backup"
foreach ($t in $tasks) {
    $argsNew = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{0}" -Mode Publish -Python "{1}"' -f $launcher,$exe
    if ($t.Actions[0].Execute -match '(?i)(^|[\\/])conhost(?:\.exe)?"?$') {
        $argsNew = '--headless powershell.exe -WindowStyle Hidden ' + $argsNew
    }
    $action = New-ScheduledTaskAction -Execute $t.Actions[0].Execute -Argument $argsNew -WorkingDirectory $root
    Set-StoryAction $t $action
}
