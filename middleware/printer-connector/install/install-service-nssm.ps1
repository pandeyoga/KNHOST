# Pasang KN Printer Connector sebagai layanan Windows memakai NSSM (https://nssm.cc).
# Jalankan di PowerShell "Run as Administrator" dari folder printer-connector:
#   .\install\install-service-nssm.ps1 -Python "C:\Program Files\Python311\python.exe" -Nssm "C:\Tools\nssm.exe"
# Folder log layanan diturunkan dari data_dir di config (sama dengan connector) dan DIBUAT di sini, supaya NSSM tidak
# gagal membuka berkas stdout/stderr pada start pertama (P11).
param(
  [Parameter(Mandatory = $true)][string]$Python,
  [Parameter(Mandatory = $true)][string]$Nssm,
  [string]$Config = "C:\ProgramData\KN-Printer-Connector\config.json",
  [string]$ServiceName = "KNPrinterConnector"
)
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (-not (Test-Path $Config)) { throw "Konfigurasi tidak ditemukan: $Config (salin dari config.example.json)" }
$Config = (Resolve-Path $Config).Path
$Cfg = Get-Content -Raw -Encoding UTF8 $Config | ConvertFrom-Json
# data_dir sama dengan aturan connector: bawaan <folder config>\data
if ($Cfg.data_dir) { $DataDir = [string]$Cfg.data_dir } else { $DataDir = Join-Path (Split-Path -Parent $Config) "data" }
$LogDir = Join-Path $DataDir "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

Push-Location $Here
try {
  & $Python -m kn_printer_connector version | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "Python/connector tidak jalan dari $Here (kode $LASTEXITCODE)" }
} finally { Pop-Location }

& $Nssm install $ServiceName $Python
& $Nssm set $ServiceName AppParameters "-m kn_printer_connector run --config `"$Config`""
& $Nssm set $ServiceName AppDirectory $Here
& $Nssm set $ServiceName DisplayName "KN Printer Connector (CP30EN)"
& $Nssm set $ServiceName Description "Jembatan ERP Kain Nusantara ke printer label RFID gudang"
& $Nssm set $ServiceName Start SERVICE_AUTO_START
# berhenti rapi: kirim Ctrl+C dan beri waktu label yang sedang dicetak selesai & dicatat (<= 45 dtk + lapor hasil)
& $Nssm set $ServiceName AppStopMethodConsole 75000
& $Nssm set $ServiceName AppExit Default Restart
& $Nssm set $ServiceName AppRestartDelay 10000
& $Nssm set $ServiceName AppStdout (Join-Path $LogDir "service-stdout.log")
& $Nssm set $ServiceName AppStderr (Join-Path $LogDir "service-stderr.log")
& $Nssm set $ServiceName AppRotateFiles 1
& $Nssm set $ServiceName AppRotateBytes 5000000

Write-Host "Layanan $ServiceName terpasang. Log layanan: $LogDir"
$EnvNames = @($Cfg.printers | ForEach-Object { $_.device_key_env } | Where-Object { $_ })
if ($EnvNames.Count -gt 0) {
  $Pairs = ($EnvNames | ForEach-Object { "$_=<key>" }) -join " "
  Write-Host "Atur SEMUA device key dalam SATU perintah (perintah AppEnvironmentExtra kedua MENIMPA yang pertama):"
  Write-Host "  & `"$Nssm`" set $ServiceName AppEnvironmentExtra $Pairs"
}
Write-Host "Lalu periksa (PowerShell Administrator, layanan BELUM jalan; variabel NSSM hanya untuk layanan, jadi isi"
Write-Host "key di jendela ini dulu: `$env:<NAMA_VARIABEL> = '<key>'):"
Write-Host "  cd `"$Here`"; & `"$Python`" -m kn_printer_connector check --config `"$Config`""
Write-Host "  Start-Service $ServiceName"
Write-Host "Jangan menjalankan 'run' manual bersamaan dengan layanan ini (dua connector = satu diblokir ERP)."
