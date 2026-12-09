<#
 Compila Music Downloader:
   1) Prepara vendor\ con ffmpeg.exe, ffprobe.exe y deno.exe (de -VendorDir, de vendor\ o del PATH)
   2) Ejecuta las pruebas
   3) PyInstaller -> dist\MusicDownloader\  (version portable) + dist\MusicDownloader-portable.zip
   4) Inno Setup (si esta instalado) -> installer\Output\MusicDownloader-Setup-<version>.exe
 Uso:  powershell -ExecutionPolicy Bypass -File build.ps1 [-SkipTests] [-VendorDir C:\ruta]
#>
param([switch]$SkipTests, [string]$VendorDir = "")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }
$version = (& $py -c "import musicdl; print(musicdl.__version__)").Trim()
Write-Host "== Music Downloader $version ==" -ForegroundColor Cyan

# 1) binarios externos
New-Item -ItemType Directory -Force vendor | Out-Null
function Resolve-Exe($name) {
  if ($VendorDir -and (Test-Path "$VendorDir\$name.exe")) { return (Get-Item "$VendorDir\$name.exe").FullName }
  $c = Get-Command $name -ErrorAction SilentlyContinue
  if (-not $c) { return $null }
  $i = Get-Item $c.Source
  if ($i.LinkType) { return (Get-Item $i.Target).FullName }
  return $i.FullName
}
foreach ($n in "ffmpeg", "ffprobe", "deno") {
  if (-not (Test-Path "vendor\$n.exe")) {
    $src = Resolve-Exe $n
    if (-not $src) { throw "No se encuentra $n.exe. Instalalo o pasa -VendorDir." }
    Copy-Item $src "vendor\$n.exe"
    Write-Host "  vendor\$n.exe  <-  $src"
  }
}

# 2) icono + pruebas
& $py tools\make_icon.py
if (-not $SkipTests) { & $py -m pytest -q; if ($LASTEXITCODE) { throw "Las pruebas fallaron" } }

# 3) PyInstaller
& $py -m PyInstaller musicdl.spec --noconfirm --clean
if ($LASTEXITCODE) { throw "PyInstaller fallo" }
$out = "dist\selftest.json"; Remove-Item $out -ErrorAction SilentlyContinue
$p = Start-Process "dist\MusicDownloader\MusicDownloader.exe" -ArgumentList "--selftest", $out -PassThru -Wait
if ($p.ExitCode -ne 0 -or -not (Test-Path $out)) { throw "El autotest del ejecutable fallo (codigo $($p.ExitCode))" }
Write-Host "  autotest: $(Get-Content $out -Raw)"
Compress-Archive -Path "dist\MusicDownloader\*" -DestinationPath "dist\MusicDownloader-portable-$version.zip" -Force

# 4) instalador
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
  Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
  # Se compila fuera de OneDrive/antivirus (los bloqueos de archivo hacen fallar EndUpdateResource)
  $tmpOut = Join-Path $env:TEMP "musicdl_installer"
  Remove-Item $tmpOut -Recurse -Force -ErrorAction SilentlyContinue
  & $iscc "/DAppVersion=$version" "/O$tmpOut" installer\musicdl.iss
  if ($LASTEXITCODE) { throw "Inno Setup fallo" }
  New-Item -ItemType Directory -Force installer\Output | Out-Null
  Copy-Item "$tmpOut\*.exe" installer\Output -Force
} else { Write-Warning "Inno Setup no esta instalado: se omite el instalador (winget install JRSoftware.InnoSetup)." }
Write-Host "Listo." -ForegroundColor Green
