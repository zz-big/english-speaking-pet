# Take the installed app off Windows. The app starts this (pet/installed.py) once the learner has said so there:
#   uninstall.ps1 <app> <home> <process to wait for> forget|keep
# As uninstall.sh.
param([string]$App, [string]$Data, [int]$After, [string]$Records)
$ErrorActionPreference = 'Stop'
$title = 'Taotao'
$copies = Join-Path $Data 'backups'
$bin = Join-Path $HOME '.local\bin'
$cli = Join-Path $bin 'taotao.cmd'
function Fail($text) {
  (New-Object -ComObject WScript.Shell).Popup($text, 0, "没有卸载 $title", 48) | Out-Null
  exit 1
}
Set-Location $HOME
try {
  if (-not (Test-Path (Join-Path $App 'taotao-cli.exe'))) { Fail "$App 不是装好的 $title" }
  Wait-Process -Id $After -Timeout 30 -ErrorAction SilentlyContinue
  if (Get-Process -Id $After -ErrorAction SilentlyContinue) { Fail "$title 还开着，请先退出它" }

  # Only the ways in that were made for this copy.
  $shell = New-Object -ComObject WScript.Shell
  foreach ($folder in 'Programs', 'Startup') {
    $link = Join-Path ([Environment]::GetFolderPath($folder)) "$title.lnk"
    if ((Test-Path $link) -and $shell.CreateShortcut($link).WorkingDirectory -eq $App) { Remove-Item -Force $link }
  }
  if ((Test-Path $cli) -and (Select-String -Quiet -SimpleMatch -Encoding Oem "`"$App\" $cli)) {
    Remove-Item -Force $cli
    if (-not (Get-ChildItem -Force $bin)) {
      $path = (Get-Item 'HKCU:\Environment').GetValue('Path', '', 'DoNotExpandEnvironmentNames')
      $rest = @($path -split ';') | Where-Object { $_ -and $_ -ne $bin }
      Set-ItemProperty 'HKCU:\Environment' -Name Path -Type ExpandString -Value ($rest -join ';')
      [Environment]::SetEnvironmentVariable('TAOTAO_REFRESH', $null, 'User')  # tells Windows that it changed
    }
  }
  $parts = @('data', 'models', 'logs') + @(if ($Records -eq 'forget') { 'config.toml' })
  foreach ($part in $parts) {
    $path = Join-Path $Data $part
    if (Test-Path $path) { Remove-Item -Recurse -Force $path }
  }
  if ($Records -eq 'forget' -and (Test-Path $copies)) {
    Get-ChildItem -Force $copies | Where-Object { $_.Name -like 'taotao-*.db' -or $_.Name -like 'taotao-*.part' } |
      Remove-Item -Force
    if (-not (Get-ChildItem -Force $copies)) { Remove-Item -Force $copies }
  }
  if ((Test-Path $Data) -and -not (Get-ChildItem -Force $Data)) { Remove-Item -Force $Data }
  Remove-Item -Recurse -Force $App
} catch {
  Fail "$_"
}
