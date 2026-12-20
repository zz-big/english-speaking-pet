# One-time setup on Windows: Python packages, the two models the app runs, and the word library built from the
# dictionary. Safe to run again: every step that is already done is skipped. Started by setup.cmd.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..\..')
$env:PYTHONUTF8 = '1'

function Step($text) { Write-Host "`n==> $text" }
function Run { & $args[0] $args[1..($args.Count - 1)]; if ($LASTEXITCODE) { exit $LASTEXITCODE } }

Step '检查系统工具'
$tools = [ordered]@{ 'uv' = 'astral-sh.uv'; 'llama-server' = 'ggml.llamacpp'; 'ffmpeg' = 'Gyan.FFmpeg' }
$missing = @($tools.Keys | Where-Object { -not (Get-Command $_ -ErrorAction SilentlyContinue) })
if ($missing) {
  Write-Host "缺少：$($missing -join '、')"
  Write-Host '请先安装，再打开一个新的终端窗口，重新运行 .\setup.cmd：'
  foreach ($tool in $missing) { Write-Host "  winget install -e --id $($tools[$tool])" }
  exit 1
}
Write-Host 'uv、llama-server、ffmpeg 都在。'

Add-Type -AssemblyName System.Speech
$voices = (New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices()
if (-not ($voices | Where-Object { $_.VoiceInfo.Culture.Name -like 'en-*' })) {
  Write-Host '没有英文语音，朗读会不清楚：在「设置 → 时间和语言 → 语音」里添加一个英语语音。'
}

Step '安装 Python 依赖'
Run uv sync --inexact --group tools

Step '下载模型（约 5 GB，已有的文件会跳过）'
Run uv run --group tools python scripts/download_models.py

if (Test-Path data/content.db) {
  Step '词库已存在：data/content.db（要重建就运行 scripts/content/build.py）'
} elseif (Test-Path dictionary/words) {
  Step '用词典生成词库'
  Run uv run python scripts/content/build.py
} else {
  Write-Host '缺少词典 dictionary/，无法生成词库。'
  exit 1
}

Step '完成。运行 .\talk.cmd 开始练习'
