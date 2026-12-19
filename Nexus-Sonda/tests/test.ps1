# test_vhd_sonda.ps1 - Banco de pruebas virtual Zero-Risk para Nexus Sonda en Windows
param(
    [string]$VhdPath = "$env:TEMP\nexus_sonda_test.vhd",
    [int]$SizeMB = 8192,
    [switch]$CleanupOnly
)

$ErrorActionPreference = "Stop"

function Invoke-DiskpartScript([string]$Commands) {
    $tmp = [System.IO.Path]::GetTempFileName()
    Set-Content -Path $tmp -Value $Commands -Encoding ASCII
    try {
        diskpart /s $tmp | Out-Null
    } finally {
        Remove-Item $tmp -Force -ErrorAction SilentlyContinue
    }
}

if ($CleanupOnly) {
    if (Test-Path $VhdPath) {
        Write-Host "[*] Desmontando y eliminando $VhdPath..." -ForegroundColor Yellow
        Invoke-DiskpartScript @"
select vdisk file="$VhdPath"
detach vdisk
exit
"@
        Remove-Item $VhdPath -Force -ErrorAction SilentlyContinue
        Write-Host "[OK] Disco virtual eliminado." -ForegroundColor Green
    } else {
        Write-Host "[i] No existe ningun VHD en $VhdPath" -ForegroundColor Cyan
    }
    exit 0
}

# 1. Limpiar VHD previo si existia
if (Test-Path $VhdPath) {
    Invoke-DiskpartScript @"
select vdisk file="$VhdPath"
detach vdisk
exit
"@
    Remove-Item $VhdPath -Force
}

# 2. Crear y montar el VHD como disco fisico virtual
Write-Host "[1/3] Creando disco virtual de $SizeMB MB en $VhdPath..." -ForegroundColor Cyan
Invoke-DiskpartScript @"
create vdisk file="$VhdPath" maximum=$SizeMB type=expandable
select vdisk file="$VhdPath"
attach vdisk
attributes disk clear readonly
online disk
exit
"@

Start-Sleep -Seconds 1

# 3. Identificar exactamente el PhysicalDriveN asignado al VHD
$vhdDisk = Get-Disk | Where-Object { $_.Location -eq $VhdPath -or $_.FriendlyName -like "*Virtual Disk*" } | Select-Object -Last 1
if (-not $vhdDisk) {
    throw "No se pudo localizar el disco virtual montado."
}

$physDrive = "\\.\PhysicalDrive$($vhdDisk.Number)"
Write-Host "[2/3] Disco virtual listo y asignado a: $physDrive ($($vhdDisk.FriendlyName))" -ForegroundColor Green
Write-Host "[3/3] Cuando termines de probar nexus-sonda.exe sobre $physDrive, ejecuta:" -ForegroundColor Yellow
Write-Host "      .\test_vhd_sonda.ps1 -CleanupOnly" -ForegroundColor White

