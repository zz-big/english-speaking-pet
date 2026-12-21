# Installs what packaging/build.py made the way a learner does, updates it, uninstalls it and looks for what is left.
# The models are left out. It uses this account's own folders, so it is for a computer without the app.
# Run: powershell -ExecutionPolicy Bypass -File tests\try_install.ps1 <folder with the packages>
param([Parameter(Mandatory)][string]$Release)
$ErrorActionPreference = 'Stop'
$app = Join-Path $env:LOCALAPPDATA 'Programs\Taotao'
$data = Join-Path $HOME '.taotao'
$kept = Join-Path $data 'backups'
$link = Join-Path ([Environment]::GetFolderPath('Programs')) 'Taotao.lnk'
$cli = Join-Path $HOME '.local\bin\taotao.cmd'
foreach ($path in $app, $data, $link, $cli) { if (Test-Path $path) { throw "already here: $path" } }
$env:TAOTAO_OPEN = 'no'
$env:TAOTAO_DOWNLOAD = 'http://127.0.0.1:8765'
$server = Start-Process python -ArgumentList '-m', 'http.server', '8765', '--bind', '127.0.0.1', '--directory', "`"$Release`"" -PassThru -WindowStyle Hidden
function Install { [Text.Encoding]::ASCII.GetString((Invoke-WebRequest -UseBasicParsing "$env:TAOTAO_DOWNLOAD/install.ps1").Content) | Invoke-Expression }
function Gone {
  foreach ($n in 1..60) { if (-not (Test-Path $app) -and -not (Test-Path (Join-Path $data 'data'))) { break }; Start-Sleep -Milliseconds 500 }
  foreach ($path in $app, (Join-Path $data 'data'), $link, $cli) { if (Test-Path $path) { throw "left behind: $path" } }
}
try {
  Start-Sleep 2
  Install
  foreach ($made in $link, $cli) { if (-not (Test-Path $made)) { throw "not made: $made" } }
  & $cli --tech | Out-Null
  if ($LASTEXITCODE) { throw 'taotao does not start' }
  & (Join-Path $app '_internal\llama\llama-server.exe') --version
  if ($LASTEXITCODE) { throw 'llama-server does not start' }
  & (Join-Path $app '_internal\bin\ffmpeg.exe') -version | Select-Object -First 1
  Set-Content (Join-Path $data 'config.toml') '# mine'
  $before = (Get-FileHash (Join-Path $data 'data\user.db')).Hash
  Install
  if ((Get-FileHash (Join-Path $data 'data\user.db')).Hash -ne $before) { throw 'an update lost the records' }
  if ((Get-Content (Join-Path $data 'config.toml')) -ne '# mine') { throw 'an update lost config.toml' }
  'y' | & $cli --uninstall --keep-records
  Gone
  if (@(Get-ChildItem $kept -Filter 'taotao-*.db').Count -ne 1) { throw 'no copy of the records' }
  Install
  'y' | & $cli --uninstall
  Gone
  if (Test-Path $data) { throw 'the records are left behind' }
  Write-Host 'installed, updated and uninstalled cleanly'
} finally {
  Stop-Process -Id $server.Id -ErrorAction SilentlyContinue
}
