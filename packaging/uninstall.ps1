# Take the installed app off Windows. The app starts this (pet/installed.py) once the learner has said so there:
#   uninstall.ps1 <app> <home> <process to wait for> forget|keep
# As uninstall.sh.
param([string]$App, [string]$Data, [int]$After, [string]$Records)
$ErrorActionPreference = 'Stop'
$title = 'Taotao'
$copies = Join-Path $HOME $title
$bin = Join-Path $HOME '.local\bin'
$talk = Join-Path $bin 'talk.cmd'
function Fail($text) {
  (New-Object -ComObject WScript.Shell).Popup($text, 0, "没有卸载 $title", 48) | Out-Null
  exit 1
}
Set-Location $HOME
try {
  if (-not (Test-Path (Join-Path $App 'talk.exe'))) { Fail "$App 不是装好的 $title" }
  Wait-Process -Id $After -Timeout 30 -ErrorAction SilentlyContinue
  if (Get-Process -Id $After -ErrorAction SilentlyContinue) { Fail "$title 还开着，请先退出它" }

  if ($Records -eq 'keep' -and (Test-Path (Join-Path $Data 'config.toml'))) {
    Copy-Item -Force (Join-Path $Data 'config.toml') $copies
  }
  # Only the ways in that were made for this copy.
  $shell = New-Object -ComObject WScript.Shell
  foreach ($folder in 'Programs', 'Startup') {
    $link = Join-Path ([Environment]::GetFolderPath($folder)) "$title.lnk"
    if ((Test-Path $link) -and $shell.CreateShortcut($link).WorkingDirectory -eq $App) { Remove-Item -Force $link }
  }
  if ((Test-Path $talk) -and (Select-String -Quiet -SimpleMatch -Encoding Oem "`"$App\" $talk)) {
    Remove-Item -Force $talk
    if (-not (Get-ChildItem -Force $bin)) {
      $path = (Get-Item 'HKCU:\Environment').GetValue('Path', '', 'DoNotExpandEnvironmentNames')
      $rest = @($path -split ';') | Where-Object { $_ -and $_ -ne $bin }
      Set-ItemProperty 'HKCU:\Environment' -Name Path -Type ExpandString -Value ($rest -join ';')
      [Environment]::SetEnvironmentVariable('TAOTAO_REFRESH', $null, 'User')  # tells Windows that it changed
    }
  }
  foreach ($part in 'data', 'models', 'logs', 'config.toml') {
    $path = Join-Path $Data $part
    if (Test-Path $path) { Remove-Item -Recurse -Force $path }
  }
  if ((Test-Path $Data) -and -not (Get-ChildItem -Force $Data)) { Remove-Item -Force $Data }
  if ($Records -eq 'forget' -and (Test-Path $copies)) {
    Get-ChildItem -Force $copies | Where-Object { $_.Name -like 'taotao-*.db' -or $_.Name -like 'taotao-*.part' -or
      $_.Name -eq 'config.toml' } | Remove-Item -Force
    if (-not (Get-ChildItem -Force $copies)) { Remove-Item -Force $copies }
  }
  Remove-Item -Recurse -Force $App
} catch {
  Fail "$_"
}
