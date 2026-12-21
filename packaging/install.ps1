# Install or update the app on Windows: irm <release>/install.ps1 | iex
# packaging/build.py fills in the release this is attached to; run from the source folder, it makes the app first. TAOTAO_DOWNLOAD names another place to download from,
# TAOTAO_OPEN=no leaves the app closed. The app fetches its models itself, when it is first opened.
# ASCII only: Windows PowerShell reads a downloaded script in another encoding.
& {
  $ErrorActionPreference = 'Stop'
  $ProgressPreference = 'SilentlyContinue'
  $version = '__VERSION__'
  $base = if ($env:TAOTAO_DOWNLOAD) { $env:TAOTAO_DOWNLOAD } else { "__REPO__/releases/download/v$version" }
  if (-not [Environment]::Is64BitOperatingSystem) { throw 'Taotao needs 64-bit Windows' }
  $app = Join-Path $env:LOCALAPPDATA 'Programs\Taotao'
  $running = Get-Process -Name Taotao, taotao-cli -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith("$app\", [StringComparison]::OrdinalIgnoreCase) }
  if ($running) { throw 'Taotao is running; quit it first' }
  if ($version -like '_*') {  # run from the source folder: make the app here first
    if (-not $PSScriptRoot) { throw 'Taotao: run the install.ps1 attached to a release' }
    Push-Location (Join-Path $PSScriptRoot '..')
    try {
      uv run --group package python packaging/build.py release
      if ($LASTEXITCODE) { throw 'Taotao: the app could not be made' }
      $env:TAOTAO_DOWNLOAD = ([Uri]("$(Get-Location)\release")).AbsoluteUri
      & .\release\install.ps1
    } finally {
      $env:TAOTAO_DOWNLOAD = $null
      Pop-Location
    }
    return
  }

  $tmp = Join-Path ([IO.Path]::GetTempPath()) ('taotao-' + [Guid]::NewGuid().ToString('N'))
  New-Item -ItemType Directory -Path $tmp | Out-Null
  try {
    $name = "taotao-$version-windows-x64.zip"
    $zip = Join-Path $tmp $name
    Write-Host "Downloading Taotao $version"
    Invoke-WebRequest -UseBasicParsing -Uri "$base/$name" -OutFile $zip
    Invoke-WebRequest -UseBasicParsing -Uri "$base/$name.sha256" -OutFile "$zip.sha256"
    $expected = ((Get-Content -LiteralPath "$zip.sha256" -Raw).Trim() -split '\s+')[0]
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash -ne $expected) { throw "Taotao: checksum mismatch for $name" }
    Expand-Archive -LiteralPath $zip -DestinationPath $tmp
    New-Item -ItemType Directory -Force -Path (Split-Path $app) | Out-Null
    if (Test-Path $app) { Remove-Item -Recurse -Force $app }
    Move-Item (Join-Path $tmp 'taotao') $app
  } finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
  }

  $start = Join-Path ([Environment]::GetFolderPath('Programs')) 'Taotao.lnk'
  $link = (New-Object -ComObject WScript.Shell).CreateShortcut($start)
  $link.TargetPath = Join-Path $app 'Taotao.exe'
  $link.WorkingDirectory = $app
  $link.Save()

  $bin = Join-Path $HOME '.local\bin'
  $cli = Join-Path $bin 'taotao.cmd'
  if ((Test-Path $cli) -and -not (Select-String -Quiet -SimpleMatch -Encoding Oem '\taotao-cli.exe"' $cli)) {
    Write-Host "$cli is another program: left alone"
  } else {
    New-Item -ItemType Directory -Force -Path $bin | Out-Null
    # In the code page cmd reads it in, as the folder's name may be the learner's, in Chinese.
    Set-Content -Encoding Oem -Path $cli -Value "@echo off`r`n`"$app\taotao-cli.exe`" %*"
    # Read and written as it stands, or the %NAMES% in it would be replaced for good.
    $path = (Get-Item 'HKCU:\Environment').GetValue('Path', '', 'DoNotExpandEnvironmentNames')
    if (@($path -split ';' | ForEach-Object { [Environment]::ExpandEnvironmentVariables($_).TrimEnd('\') }) -notcontains $bin) {
      Set-ItemProperty 'HKCU:\Environment' -Name Path -Type ExpandString -Value ((@($path, $bin) | Where-Object { $_ }) -join ';')
      [Environment]::SetEnvironmentVariable('TAOTAO_REFRESH', $null, 'User')  # tells Windows that it changed
    }
  }
  Write-Host 'Installed. Open Taotao from the Start menu, or run taotao in a new terminal.'
  if ($env:TAOTAO_OPEN -ne 'no') { Start-Process $start }
}
