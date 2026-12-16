# DailyDaLiu-DiaryCatchup.ps1 - 补写最近 N 天缺失的电子大刘日记（不含今天）。
# 今天的日记仍由原 DailyDaLiu 任务负责；本脚本只兜历史漏网，补齐后 story 任务的
# 14 天自动补漏即可接力生成对应小说，形成无人值守闭环。
param(
    [ValidateRange(2,60)][int]$Days = 14,
    [ValidateRange(1,4)][int]$MaxPerRun = 2,
    [switch]$DryRun
)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$ErrorActionPreference = 'Stop'

$repo = Join-Path $env:USERPROFILE "OneDrive - Microsoft\Documents\personal\fun\电子大刘"
$diaryDir = Join-Path $repo "电子大刘日记"
$logDir = Join-Path $repo "scripts\logs"
if (-not (Test-Path -LiteralPath $diaryDir)) { Write-Output "diary dir unavailable (OneDrive offline?), abort"; exit 1 }
[void][IO.Directory]::CreateDirectory($logDir)
$log = Join-Path $logDir ("diarycatchup_{0}.log" -f (Get-Date -Format 'yyyyMMdd_HHmmss'))
function Log($m) { "[$(Get-Date)] $m" | Out-File -FilePath $log -Append -Encoding utf8 }

# 找缺失日期：昨天往前共 Days-1 天（今天留给原任务）
$today = (Get-Date).Date
$missing = @()
for ($i = $Days - 1; $i -ge 1; $i--) {
    $d = $today.AddDays(-$i).ToString('yyyy-MM-dd')
    $f = Join-Path $diaryDir "$d.txt"
    if (-not (Test-Path -LiteralPath $f) -or (Get-Item -LiteralPath $f).Length -eq 0) { $missing += $d }
}
Log ("missing diaries (last {0} days, excl. today): {1}" -f $Days, ($(if ($missing) { $missing -join ', ' } else { 'none' })))
Write-Output ("待补日记：" + $(if ($missing) { $missing -join ', ' } else { '无' }))
if ($DryRun -or -not $missing) { Log "done (dry-run or nothing to do)"; exit 0 }

Set-Location $repo
Remove-Item Env:CLAUDECODE -ErrorAction SilentlyContinue
$env:GIT_AUTHOR_NAME = "Wanludrame"
$env:GIT_AUTHOR_EMAIL = "35843802+Wanludrame@users.noreply.github.com"
$env:GIT_COMMITTER_NAME = "Wanludrame"
$env:GIT_COMMITTER_EMAIL = "35843802+Wanludrame@users.noreply.github.com"

$done = 0
foreach ($d in ($missing | Select-Object -First $MaxPerRun)) {
    $weekday = ([datetime]$d).ToString('dddd', [Globalization.CultureInfo]::GetCultureInfo('zh-CN'))
    $prompt = @"
请补写 $d（$weekday）的电子大刘日记。这是一次历史补写，当时漏跑了。请完成：

1. 先读 电子大刘日记/ 目录中 $d 前后最近几天的已有日记和 state.md，保持人物、身体状况、正在读的书、正在写的小说等连续性
2. 用 WebSearch 查 $d 当天的真实新闻和山西阳泉一带的天气，作为日记素材；绝对不要使用今天的新闻
3. 使用 /daily-diary skill 的设定与格式，生成 $d 的日记，保存为 电子大刘日记/$d.txt
4. 重要：补写日期早于 state.md 的最新状态，因此【不要修改 state.md】，避免状态回退
5. git add 新日记文件，git commit（message：日记：$d），git push

注意：只补这一天的日记，不要写小说，不要创建或修改其他文件。
"@
    Log "generating diary for $d"
    $target = Join-Path $diaryDir "$d.txt"
    for ($attempt = 1; $attempt -le 2; $attempt++) {
        Log "  attempt $attempt/2"
        & claude -p $prompt --model ms_dev-anthropic-claude-fable-5[1m] --max-turns 50 --allowedTools "Bash,Write,Read,Glob,Grep,Skill,WebSearch,WebFetch,Edit" --dangerously-skip-permissions 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
        if ((Test-Path -LiteralPath $target) -and (Get-Item -LiteralPath $target).Length -gt 500) { Log "  verified: $d"; $done++; break }
        if ($attempt -lt 2) { Log "  output missing, retry in 300 s"; Start-Sleep -Seconds 300 }
        else { Log "  FAILED: $d still missing after 2 attempts" }
    }
}
Log ("done: {0}/{1} generated this run" -f $done, [Math]::Min($missing.Count, $MaxPerRun))
exit 0
