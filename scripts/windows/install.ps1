# Install or update the app on Windows, from the source folder this script is in: the tools it needs (winget), a
# copy of the code in one fixed place, the models and the word library (setup.ps1), a Start menu entry and the `talk`
# command. Running it again updates the code and keeps the learner's data, the models and config.toml.
# PET_HOME and PET_MENU change where it installs, for trying it out.
# Run: powershell -ExecutionPolicy Bypass -File scripts\windows\install.ps1
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$name = 'english-speaking-pet'
$title = '小精灵'
function Step($text) { Write-Host "`n==> $text" }
function Fail($text) { Write-Host "安装没有完成：$text"; exit 1 }
function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}

$source = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
if (-not (Test-Path (Join-Path $source 'pet\app.py'))) { Fail '请在源码目录里运行 scripts\windows\install.ps1' }
$dest = if ($env:PET_HOME) { $env:PET_HOME } else { Join-Path $env:LOCALAPPDATA "Programs\$name" }
$menu = if ($env:PET_MENU) { $env:PET_MENU } else { [Environment]::GetFolderPath('Programs') }
New-Item -ItemType Directory -Force -Path $dest | Out-Null
$dest = (Resolve-Path $dest).Path
if ($dest -eq $source) { Fail '安装位置就是源码目录，请换一个 PET_HOME' }
if ((Get-ChildItem -Force $dest) -and -not (Test-Path (Join-Path $dest 'pet\app.py'))) {
  Fail "$dest 里已有别的文件，不是这个软件装的；请清空它或换一个 PET_HOME"
}
$running = Get-Process -Name python, pythonw -ErrorAction SilentlyContinue |
  Where-Object { $_.Path -and $_.Path.StartsWith("$dest\", [StringComparison]::OrdinalIgnoreCase) }
if ($running) { Fail "$title 正在运行，请先退出它" }

Step '检查系统工具'
$tools = [ordered]@{ 'uv' = 'astral-sh.uv'; 'llama-server' = 'ggml.llamacpp'; 'ffmpeg' = 'Gyan.FFmpeg' }
$missing = @($tools.Keys | Where-Object { -not (Get-Command $_ -ErrorAction SilentlyContinue) })
if ($missing) {
  if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { Fail "缺少 $($missing -join '、')，也没有 winget；请先装好它们" }
  foreach ($tool in $missing) {
    Write-Host "用 winget 安装 $tool"
    winget install -e --id $tools[$tool] --accept-source-agreements --accept-package-agreements
    if ($LASTEXITCODE) { Fail "winget 没装好 $tool" }
  }
  Refresh-Path
  $still = @($missing | Where-Object { -not (Get-Command $_ -ErrorAction SilentlyContinue) })
  if ($still) { Fail "装好了 $($still -join '、')，但这个窗口还找不到；请打开一个新的终端再运行一次" }
}
Write-Host '工具都在。'

Step "复制程序到 $dest"
$stage = "$dest.new"
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
robocopy $source $stage /E /XD (Join-Path $source 'data') (Join-Path $source 'models') (Join-Path $source '.venv') `
  (Join-Path $source 'logs') (Join-Path $source '.git') (Join-Path $source '.claude') (Join-Path $source '.idea') `
  (Join-Path $source '.ruff_cache') __pycache__ /XF config.toml .DS_Store /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { Fail '复制程序失败' }
foreach ($kept in 'data', 'models', '.venv', 'logs', 'config.toml') {
  if (Test-Path (Join-Path $dest $kept)) { Move-Item (Join-Path $dest $kept) (Join-Path $stage $kept) }
}
Remove-Item -Recurse -Force $dest
Move-Item $stage $dest
if (-not (Test-Path (Join-Path $dest 'models')) -and (Test-Path (Join-Path $source 'models'))) {
  Write-Host '复制源码目录里已下载的模型'
  robocopy (Join-Path $source 'models') (Join-Path $dest 'models') /E /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { Fail '复制模型失败' }
}

Step '安装依赖、模型和词库'
Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $dest 'data\content.db')  # built again from this version's dictionary
& (Join-Path $dest 'setup.cmd')
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$python = Join-Path $dest '.venv\Scripts\python.exe'

$old = Join-Path $source 'data\user.db'
$new = Join-Path $dest 'data\user.db'
if (-not (Test-Path $new) -and (Test-Path $old)) {
  Step '带上源码目录里的学习记录'
  # SQLite's own backup, so a copy taken while the old one is open is still whole; the old one is left as it was.
  & $python -c 'import sqlite3, sys; old, new = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2]); old.backup(new); new.close()' $old $new
  if ($LASTEXITCODE) { Fail '复制学习记录失败' }
  Write-Host "已复制 $old；以后用装好的这份，源码目录里那份不再更新。"
}

Step '建立入口'
$shell = New-Object -ComObject WScript.Shell
New-Item -ItemType Directory -Force -Path $menu | Out-Null
$link = $shell.CreateShortcut((Join-Path $menu "$title.lnk"))
$link.TargetPath = Join-Path $dest '.venv\Scripts\pythonw.exe'  # no console window behind the pet
$link.Arguments = '-X utf8 -m pet --app'
$link.WorkingDirectory = $dest
$link.IconLocation = Join-Path $dest 'assets\icon.ico'
$link.Description = $title
$link.Save()
Write-Host "开始菜单：$title"

$bin = Join-Path $HOME '.local\bin'
$talk = Join-Path $bin 'talk.cmd'
$ours = "rem $name"
if ((Test-Path $talk) -and -not (Select-String -Quiet -SimpleMatch $ours $talk)) {
  Write-Host "$talk 已经有别的程序，没动它；可以直接运行 $dest\talk.cmd"
} else {
  New-Item -ItemType Directory -Force -Path $bin | Out-Null
  Set-Content -Encoding ASCII -Path $talk -Value "@echo off`r`n$ours`r`n`"$dest\talk.cmd`" %*"
  $path = [Environment]::GetEnvironmentVariable('Path', 'User')
  if (-not (@($path -split ';') -contains $bin)) {
    [Environment]::SetEnvironmentVariable('Path', ((@($path, $bin) | Where-Object { $_ }) -join ';'), 'User')
    Write-Host "已把 $bin 加进 PATH；新开的终端里可以用 talk 命令"
  }
}

Step '装好了'
Write-Host "在开始菜单里打开「$title」，或在终端运行 talk。"
Write-Host "程序和学习记录在 $dest。卸载：删掉它、开始菜单里的「$title」和 $talk。"
