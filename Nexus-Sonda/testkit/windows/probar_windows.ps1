# probar_windows.ps1 - prueba de flasheo con medicion y paquete de resultados (Windows 10/11)
#
# Hace en una sola ventana lo que en Linux hacen los pasos 01, 02 y 03:
#   --diag (solo lectura) -> monitores (memoria y disco) -> flasheo con hora en cada linea
#   -> auditoria (--detect) -> resumen -> zip con todo.
#
#   Modo tester:  powershell -ExecutionPolicy Bypass -File .\probar_windows.ps1 -Simple
#   Modo metodo:  powershell -ExecutionPolicy Bypass -File .\probar_windows.ps1
#
# BORRA TODO EL DISCO ELEGIDO. Solo medios de prueba. Solo discos USB o SD.
# Deja nexus-sonda.exe (o la carpeta bin\ del proyecto) junto a este script.
# El texto va sin acentos a proposito: PowerShell 5.1 lee mal los .ps1 sin BOM.

param(
    [switch]$Simple,
    [string]$Img = "",
    [string]$Exe = ""
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

# ---- necesita administrador: se reabre solo con permiso de UAC
$wid = [Security.Principal.WindowsIdentity]::GetCurrent()
$esAdmin = (New-Object Security.Principal.WindowsPrincipal($wid)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $esAdmin) {
    $a = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($Simple) { $a += " -Simple" }
    if ($Img)    { $a += " -Img `"$Img`"" }
    if ($Exe)    { $a += " -Exe `"$Exe`"" }
    Start-Process powershell -Verb RunAs -ArgumentList $a
    exit
}

# ---- lanzador que lee \r y \n, pone hora a cada linea y guarda el log (sin BOM)
Add-Type -Language CSharp -TypeDefinition @"
using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;
public static class SondaRun {
    static object L = new object();
    static StreamWriter W;
    static void Emit(string s) {
        lock (L) {
            string line = DateTime.Now.ToString("HH:mm:ss.fff") + "  " + s;
            W.WriteLine(line);
            Console.WriteLine(line);
        }
    }
    static void Pump(StreamReader r) {
        StringBuilder sb = new StringBuilder();
        int c;
        while ((c = r.Read()) >= 0) {
            if (c == '\r' || c == '\n') {
                if (sb.Length > 0) { Emit(sb.ToString()); sb.Length = 0; }
            } else {
                sb.Append((char)c);
            }
        }
        if (sb.Length > 0) Emit(sb.ToString());
    }
    public static int Run(string exe, string args, string logPath) {
        FileStream fs = new FileStream(logPath, FileMode.CreateNew, FileAccess.Write, FileShare.Read);
        W = new StreamWriter(fs, new UTF8Encoding(false));
        W.AutoFlush = true;
        ProcessStartInfo psi = new ProcessStartInfo(exe, args);
        psi.UseShellExecute = false;
        psi.CreateNoWindow = true;
        psi.RedirectStandardOutput = true;
        psi.RedirectStandardError = true;
        psi.StandardOutputEncoding = Encoding.UTF8;
        psi.StandardErrorEncoding = Encoding.UTF8;
        psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
        psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        Stopwatch sw = Stopwatch.StartNew();
        Process p = Process.Start(psi);
        Thread t1 = new Thread(delegate() { Pump(p.StandardOutput); });
        Thread t2 = new Thread(delegate() { Pump(p.StandardError); });
        t1.Start(); t2.Start();
        t1.Join(); t2.Join();
        p.WaitForExit();
        sw.Stop();
        int rc = p.ExitCode;
        string fin = String.Format(System.Globalization.CultureInfo.InvariantCulture,
                                   "FIN exit={0} total={1:0.0}s", rc, sw.Elapsed.TotalSeconds);
        lock (L) { W.WriteLine(fin); Console.WriteLine(fin); W.Dispose(); }
        return rc;
    }
}
// Ejecuta una herramienta y devuelve su salida (stdout + stderr). Sirve para el exe de ventana,
// cuya salida no se captura con "& exe 2>&1 |" en PowerShell.
public static class SondaCap {
    public static int LastRc;
    public static string Run(string exe, string args) {
        ProcessStartInfo psi = new ProcessStartInfo(exe, args);
        psi.UseShellExecute = false;
        psi.CreateNoWindow = true;
        psi.RedirectStandardOutput = true;
        psi.RedirectStandardError = true;
        psi.StandardOutputEncoding = Encoding.UTF8;
        psi.StandardErrorEncoding = Encoding.UTF8;
        psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
        psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        Process p = Process.Start(psi);
        StringBuilder sb = new StringBuilder();
        object gate = new object();
        Thread t1 = new Thread(delegate() { string x = p.StandardOutput.ReadToEnd(); lock (gate) { sb.Append(x); } });
        Thread t2 = new Thread(delegate() { string x = p.StandardError.ReadToEnd(); lock (gate) { sb.Append(x); } });
        t1.Start(); t2.Start();
        t1.Join(); t2.Join();
        p.WaitForExit();
        LastRc = p.ExitCode;
        return sb.ToString();
    }
}
"@

$utf8 = New-Object Text.UTF8Encoding($false)
$job = $null

try {
    # ---- herramienta: nexus-sonda.exe, o python + bin\nexus-sonda.py
    $toolExe = $null
    $toolPre = @()
    if ($Exe) {
        $toolExe = (Resolve-Path -LiteralPath $Exe).Path
    } elseif (Test-Path -LiteralPath ".\nexus-sonda.exe") {
        $toolExe = (Resolve-Path ".\nexus-sonda.exe").Path
    } elseif (Test-Path -LiteralPath ".\bin\nexus-sonda.py") {
        $py = Get-Command python -ErrorAction SilentlyContinue
        if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
        if (-not $py) { throw "Hay bin\nexus-sonda.py pero no encuentro Python." }
        $toolExe = $py.Source
        $toolPre = @("-u", (Resolve-Path ".\bin\nexus-sonda.py").Path)
    } else {
        throw "No encuentro nexus-sonda.exe junto a este script (ni bin\nexus-sonda.py)."
    }
    function Q([string]$s) { '"' + $s + '"' }
    function RunTool([string[]]$a) {
        $all = @($toolPre) + @($a)
        $argStr = (($all | ForEach-Object { Q $_ }) -join " ")
        $out = [SondaCap]::Run($toolExe, $argStr)
        return @{ Out = $out.TrimEnd(); Rc = [SondaCap]::LastRc }
    }

    # ---- imagen
    if (-not $Img) {
        if (Test-Path -LiteralPath ".\test.img") { $Img = ".\test.img" }
        else { $Img = Read-Host "Ruta de la imagen a flashear" }
    }
    if (-not (Test-Path -LiteralPath $Img)) { throw "No encuentro la imagen: $Img" }
    $Img = (Resolve-Path -LiteralPath $Img).Path

    # ---- discos candidatos: solo USB o SD, nunca el del sistema
    Write-Host ""
    $cands = @(Get-Disk | Where-Object { ($_.BusType -eq 'USB' -or $_.BusType -eq 'SD') -and -not $_.IsSystem -and -not $_.IsBoot })
    if ($cands.Count -eq 0) { throw "No veo ningun disco USB o SD (los discos internos y el del sistema no se ofrecen)." }
    $cands | Format-Table Number, FriendlyName, @{n = 'GB'; e = { [math]::Round($_.Size / 1GB, 1) } }, BusType, PartitionStyle -AutoSize | Out-Host
    $n = [int](Read-Host "Numero (columna Number) del disco de PRUEBA que se va a BORRAR")
    $disk = $cands | Where-Object { $_.Number -eq $n }
    if (-not $disk) { throw "El disco $n no esta en la lista de arriba." }

    # ---- configuracion
    $adaptador = Read-Host "Adaptador o lector (modelo o descripcion, opcional; no escribas numeros de serie)"
    if ($Simple) {
        $cfg = "TEST"
    } else {
        Write-Host "Configuracion:  1) HDD   2) SSD   3) SD-A   4) SD-B   5) otra"
        switch (Read-Host "Numero [1-5]") {
            "1" { $cfg = "HDD" } "2" { $cfg = "SSD" } "3" { $cfg = "SD-A" } "4" { $cfg = "SD-B" }
            "5" { $cfg = Read-Host "Codigo (letras, cifras y guion)" }
            default { throw "Opcion no valida." }
        }
        if ($cfg -notmatch '^[A-Za-z0-9-]+$') { throw "Codigo no valido." }
    }

    # ---- ID: siguiente numero libre
    New-Item -ItemType Directory -Force -Path "resultados" | Out-Null
    $k = 1
    do { $ID = "{0}_W_{1:00}" -f $cfg, $k; $k++ } while (@(Get-ChildItem "resultados" -Filter "*_$ID.*" -ErrorAction SilentlyContinue).Count -gt 0)
    $dev = "\\.\PhysicalDrive$n"

    Write-Host ""
    Write-Host "Prueba $ID"
    Write-Host "Se va a BORRAR TODO el disco $n ($($disk.FriendlyName), $([math]::Round($disk.Size/1GB,1)) GB) con la imagen:"
    Write-Host "  $Img"
    Write-Host "Cierra el Explorador de archivos y, si Windows te ofrece 'formatear' algun disco, di que NO."
    $c = Read-Host "Para confirmar escribe exactamente: BORRAR $n"
    if ($c -ne "BORRAR $n") { throw "No coincide. Abortado, no se ha tocado nada." }

    $F = @{
        info  = "resultados\info_$ID.txt";   diag = "resultados\diag_$ID.json"
        mem   = "resultados\memoria_$ID.csv"; dis  = "resultados\disco_$ID.csv"
        flash = "resultados\flash_$ID.txt";  aud  = "resultados\auditoria_$ID.txt"
    }
    $absF = @{}
    foreach ($kk in $F.Keys) { $absF[$kk] = Join-Path $PSScriptRoot $F[$kk] }

    # ---- info (sin numeros de serie)
    $ver = ""
    try { $ver = (RunTool @("--version")).Out.Trim() } catch { $ver = "desconocida" }
    $os = Get-CimInstance Win32_OperatingSystem
    $info = @(
        "fecha: $((Get-Date).ToString('s'))",
        "sistema: $($os.Caption) $($os.Version)",
        "powershell: $($PSVersionTable.PSVersion)",
        "sonda: $ver",
        "herramienta: $(Split-Path $toolExe -Leaf)",
        "modo: $(if ($Simple) { 'tester' } else { 'metodo' })",
        "imagen: $(Split-Path $Img -Leaf)",
        "disco: $($disk.FriendlyName) | $([math]::Round($disk.Size/1GB,1)) GB | $($disk.BusType) | $($disk.PartitionStyle)",
        "adaptador: $adaptador"
    )
    [IO.File]::WriteAllText($absF.info, ($info -join "`r`n") + "`r`n", $utf8)

    # ---- --diag (solo lectura)
    Write-Host "Ejecutando --diag (solo lectura)..."
    try { $null = RunTool @("--diag", $dev, "--out", $absF.diag) } catch { Write-Host "AVISO: el --diag fallo (no es grave)." }

    # ---- monitores en segundo plano: memoria y contadores del disco (nombres validos en cualquier idioma)
    $mon = {
        param($n, $memF, $disF)
        $u = New-Object Text.UTF8Encoding($false)
        [IO.File]::WriteAllText($memF, "hora,Dirty_kB,Writeback_kB,MemAvailable_kB`r`n", $u)
        [IO.File]::WriteAllText($disF, "hora,wr_kBs,rd_kBs,wr_await_ms,queue`r`n", $u)
        $prev = $null
        while ($true) {
            $t = Get-Date -Format 'HH:mm:ss'
            try {
                $m = Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory
                $mod = [math]::Round([double]$m.ModifiedPageListBytes / 1024)
                $av = [math]::Round([double]$m.AvailableBytes / 1024)
                [IO.File]::AppendAllText($memF, "$t,$mod,,$av`r`n", $u)
                $d = Get-CimInstance Win32_PerfRawData_PerfDisk_PhysicalDisk | Where-Object { $_.Name -match "^$n(\s|$)" } | Select-Object -First 1
                if ($d -and $prev) {
                    $f = [double]$d.Frequency_PerfTime
                    $dt = ([double]$d.Timestamp_PerfTime - [double]$prev.Timestamp_PerfTime) / $f
                    if ($dt -gt 0) {
                        $w = ([double]$d.DiskWriteBytesPersec - [double]$prev.DiskWriteBytesPersec) / $dt / 1024
                        $r = ([double]$d.DiskReadBytesPersec - [double]$prev.DiskReadBytesPersec) / $dt / 1024
                        $nw = [double]$d.AvgDisksecPerWrite_Base - [double]$prev.AvgDisksecPerWrite_Base
                        $aw = 0
                        if ($nw -gt 0) { $aw = ([double]$d.AvgDisksecPerWrite - [double]$prev.AvgDisksecPerWrite) / $f / $nw * 1000 }
                        $line = ("{0},{1:0},{2:0},{3:0.0},{4}" -f $t, $w, $r, $aw, $d.CurrentDiskQueueLength)
                        [IO.File]::AppendAllText($disF, $line + "`r`n", $u)
                    }
                }
                if ($d) { $prev = $d }
            } catch {
                [IO.File]::AppendAllText($memF + ".err", "$t $_`r`n", $u)
            }
            Start-Sleep -Milliseconds 900
        }
    }
    $job = Start-Job -ScriptBlock $mon -ArgumentList $n, $absF.mem, $absF.dis
    Start-Sleep -Seconds 4

    # ---- flasheo con hora en cada linea
    Write-Host ""
    $argStr = "--flash-clean --img $(Q $Img) --dev $(Q $dev) --confirm"
    if ($toolPre.Count -gt 0) { $argStr = (($toolPre | ForEach-Object { Q $_ }) -join " ") + " " + $argStr }
    $rc = [SondaRun]::Run($toolExe, $argStr, $absF.flash)

    Start-Sleep -Seconds 3
    Stop-Job $job -ErrorAction SilentlyContinue
    Remove-Job $job -Force -ErrorAction SilentlyContinue
    $job = $null

    # ---- auditoria (solo lectura)
    Write-Host ""
    Write-Host "Auditoria (solo lectura)..."
    try { Update-HostStorageCache } catch { }
    Start-Sleep -Seconds 3
    $aud = New-Object Collections.Generic.List[string]
    $aud.Add("== prueba: $ID")
    $aud.Add("== fecha: $((Get-Date).ToString('s'))")
    $aud.Add("")
    $aud.Add("== particiones del disco $n")
    try { $aud.Add(((Get-Partition -DiskNumber $n | Format-Table PartitionNumber, DriveLetter, Type, Offset, Size -AutoSize | Out-String).TrimEnd())) } catch { $aud.Add("(no se pudo leer: $_)") }
    $aud.Add("")
    $aud.Add("== nexus-sonda --detect $dev")
    $det = RunTool @("--detect", $dev)
    $aud.Add($det.Out)
    $aud.Add("[exit=$($det.Rc)]")
    if (-not $Simple) {
        $p3 = $null
        try { $p3 = Get-Partition -DiskNumber $n -PartitionNumber 3 -ErrorAction Stop } catch { }
        $aud.Add("")
        if ($p3 -and $p3.DriveLetter) {
            $dl = "$($p3.DriveLetter):"
            $aud.Add("== chkdsk $dl (sin /f: solo lectura)")
            $ErrorActionPreference = "Continue"
            $ck = (& chkdsk $dl 2>&1 | ForEach-Object { "$_" }) -join "`r`n"
            $ckRc = $LASTEXITCODE
            $ErrorActionPreference = "Stop"
            $aud.Add($ck)
            $aud.Add("[exit=$ckRc]")
        } else {
            $aud.Add("== chkdsk omitido: la particion 3 no tiene letra de unidad")
        }
    }
    [IO.File]::WriteAllText($absF.aud, ($aud -join "`r`n") + "`r`n", $utf8)

    # ---- resumen
    Write-Host ""
    $py2 = Get-Command python -ErrorAction SilentlyContinue
    if (-not $py2) { $py2 = Get-Command py -ErrorAction SilentlyContinue }
    if ($py2 -and (Test-Path -LiteralPath ".\04_resumen.py")) {
        & $py2.Source ".\04_resumen.py" $ID
    } else {
        Write-Host "--- Resumen rapido ---"
        Get-Content $absF.flash | Where-Object { $_ -match '\[OK\]|FIN exit|ERROR|IO_EVENT' } | Select-Object -Last 8 | ForEach-Object { Write-Host $_ }
    }

    # ---- zip para enviar
    $zip = Join-Path $PSScriptRoot "resultados\nexus-sonda_$ID.zip"
    $files = @(Get-ChildItem "resultados" | Where-Object { $_.Name -like "*_$ID.*" -or $_.Name -like "*_$ID.csv.err" } | Where-Object { $_.Extension -ne ".zip" })
    Compress-Archive -Path ($files | ForEach-Object { $_.FullName }) -DestinationPath $zip -Force
    Write-Host ""
    if ($rc -eq 0) { Write-Host "Flasheo terminado (exit 0)." } else { Write-Host "El flasheo termino con exit $rc." }
    Write-Host "Envia este fichero:  $zip"
    Write-Host "Antes de publicarlo en abierto, revisa que no contenga datos personales (la ruta de la imagen puede incluir tu usuario)."
}
catch {
    Write-Host ""
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
}
finally {
    if ($job) { Stop-Job $job -ErrorAction SilentlyContinue; Remove-Job $job -Force -ErrorAction SilentlyContinue }
    Write-Host ""
    Read-Host "Pulsa Enter para cerrar"
}
