# probar_windows.ps1 - flash test with measurements and a results package (Windows 10/11)
#
# In one window it does what the Linux kit does in its option 1:
#   --diag (read-only) -> monitors (memory and disk) -> flash with a timestamp on every line
#   -> audit (--detect) -> summary -> zip with everything.
#
#   Tester mode:  powershell -ExecutionPolicy Bypass -File .\probar_windows.ps1 -Simple
#   Method mode:  powershell -ExecutionPolicy Bypass -File .\probar_windows.ps1
#
# IT ERASES THE WHOLE DISK YOU CHOOSE. Test media only. Only USB or SD disks are offered.
# Keep nexus-sonda.exe (or the project's bin\ folder) next to this script.
# The text is plain ASCII on purpose: PowerShell 5.1 misreads .ps1 files that are UTF-8 without a BOM.

param(
    [switch]$Simple,
    [string]$Img = "",
    [string]$Exe = ""
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

# ---- needs Administrator: it relaunches itself with a UAC prompt
$wid = [Security.Principal.WindowsIdentity]::GetCurrent()
$isAdmin = (New-Object Security.Principal.WindowsPrincipal($wid)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    $a = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($Simple) { $a += " -Simple" }
    if ($Img)    { $a += " -Img `"$Img`"" }
    if ($Exe)    { $a += " -Exe `"$Exe`"" }
    Start-Process powershell -Verb RunAs -ArgumentList $a
    exit
}

# ---- launcher that reads \r and \n, timestamps every line and saves the log (no BOM)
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
                                   "END exit={0} total={1:0.0}s", rc, sw.Elapsed.TotalSeconds);
        lock (L) { W.WriteLine(fin); Console.WriteLine(fin); W.Dispose(); }
        return rc;
    }
}
// Runs a tool and returns its output (stdout + stderr). It works with the windowed exe, whose output
// is not captured by "& exe 2>&1 |" in PowerShell.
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
    # ---- tool: nexus-sonda.exe, or python + bin\nexus-sonda.py
    $toolExe = $null
    $toolPre = @()
    if ($Exe) {
        $toolExe = (Resolve-Path -LiteralPath $Exe).Path
    } elseif (Test-Path -LiteralPath ".\nexus-sonda.exe") {
        $toolExe = (Resolve-Path ".\nexus-sonda.exe").Path
    } elseif (Test-Path -LiteralPath ".\bin\nexus-sonda.py") {
        $py = Get-Command python -ErrorAction SilentlyContinue
        if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
        if (-not $py) { throw "bin\nexus-sonda.py is here but I cannot find Python." }
        $toolExe = $py.Source
        $toolPre = @("-u", (Resolve-Path ".\bin\nexus-sonda.py").Path)
    } else {
        throw "Cannot find nexus-sonda.exe next to this script (nor bin\nexus-sonda.py)."
    }
    function Q([string]$s) { '"' + $s + '"' }
    function RunTool([string[]]$a) {
        $all = @($toolPre) + @($a)
        $argStr = (($all | ForEach-Object { Q $_ }) -join " ")
        $out = [SondaCap]::Run($toolExe, $argStr)
        return @{ Out = $out.TrimEnd(); Rc = [SondaCap]::LastRc }
    }

    # ---- image
    if (-not $Img) {
        if (Test-Path -LiteralPath ".\test.img") { $Img = ".\test.img" }
        else { $Img = Read-Host "Path of the image to flash" }
    }
    if (-not (Test-Path -LiteralPath $Img)) { throw "Cannot find the image: $Img" }
    $Img = (Resolve-Path -LiteralPath $Img).Path

    # ---- candidate disks: USB or SD only, never the system disk
    Write-Host ""
    $cands = @(Get-Disk | Where-Object { ($_.BusType -eq 'USB' -or $_.BusType -eq 'SD') -and -not $_.IsSystem -and -not $_.IsBoot })
    if ($cands.Count -eq 0) { throw "I see no USB or SD disk (internal disks and the system disk are never offered)." }
    $cands | Format-Table Number, FriendlyName, @{n = 'GB'; e = { [math]::Round($_.Size / 1GB, 1) } }, BusType, PartitionStyle -AutoSize | Out-Host
    $n = [int](Read-Host "Number (the Number column) of the TEST disk that will be ERASED")
    $disk = $cands | Where-Object { $_.Number -eq $n }
    if (-not $disk) { throw "Disk $n is not in the list above." }

    # ---- configuration
    $adapter = Read-Host "Adapter or reader (model or description, optional; do not type serial numbers)"
    if ($Simple) {
        $cfg = "TEST"
    } else {
        Write-Host "Configuration:  1) HDD   2) SSD   3) microSD / SD card   4) other"
        switch (Read-Host "Number [1-4]") {
            "1" { $cfg = "HDD" } "2" { $cfg = "SSD" } "3" { $cfg = "microSD" }
            "4" { $cfg = Read-Host "Code (letters, digits and dash)" }
            default { throw "Not a valid option." }
        }
        if ($cfg -notmatch '^[A-Za-z0-9-]+$') { throw "Not a valid code." }
    }

    # ---- ID: next free number
    New-Item -ItemType Directory -Force -Path "results" | Out-Null
    $k = 1
    do { $ID = "{0}_W_{1:00}" -f $cfg, $k; $k++ } while (@(Get-ChildItem "results" -Filter "*_$ID.*" -ErrorAction SilentlyContinue).Count -gt 0)
    $dev = "\\.\PhysicalDrive$n"

    Write-Host ""
    Write-Host "Test $ID"
    Write-Host "This will ERASE THE WHOLE of disk $n ($($disk.FriendlyName), $([math]::Round($disk.Size/1GB,1)) GB) and write the image:"
    Write-Host "  $Img"
    Write-Host "Close File Explorer and, if Windows offers to 'format' any disk, say NO."
    $c = Read-Host "To confirm, type exactly: ERASE $n"
    if ($c -ne "ERASE $n") { throw "It does not match. Aborted, nothing was touched." }

    $F = @{
        info  = "results\info_$ID.txt";    diag = "results\diag_$ID.json"
        mem   = "results\memory_$ID.csv";  dis  = "results\disk_$ID.csv"
        flash = "results\flash_$ID.txt";   aud  = "results\audit_$ID.txt"
    }
    $absF = @{}
    foreach ($kk in $F.Keys) { $absF[$kk] = Join-Path $PSScriptRoot $F[$kk] }

    # ---- info (no serial numbers)
    $ver = ""
    try { $ver = (RunTool @("--version")).Out.Trim() } catch { $ver = "unknown" }
    $os = Get-CimInstance Win32_OperatingSystem
    $info = @(
        "date: $((Get-Date).ToString('s'))",
        "system: $($os.Caption) $($os.Version)",
        "powershell: $($PSVersionTable.PSVersion)",
        "tool: $ver",
        "executable: $(Split-Path $toolExe -Leaf)",
        "mode: $(if ($Simple) { 'tester' } else { 'method' })",
        "image: $(Split-Path $Img -Leaf)",
        "drive: $($disk.FriendlyName) | $([math]::Round($disk.Size/1GB,1)) GB | $($disk.BusType) | $($disk.PartitionStyle)",
        "adapter: $adapter"
    )
    [IO.File]::WriteAllText($absF.info, ($info -join "`r`n") + "`r`n", $utf8)

    # ---- --diag (read-only)
    Write-Host "Running --diag (read-only)..."
    try { $null = RunTool @("--diag", $dev, "--out", $absF.diag) } catch { Write-Host "WARNING: --diag failed (not serious)." }

    # ---- background monitors: memory and disk counters (counter names that work in any language)
    $mon = {
        param($n, $memF, $disF)
        $u = New-Object Text.UTF8Encoding($false)
        [IO.File]::WriteAllText($memF, "time,Dirty_kB,Writeback_kB,MemAvailable_kB`r`n", $u)
        [IO.File]::WriteAllText($disF, "time,wr_kBs,rd_kBs,wr_await_ms,queue`r`n", $u)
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
                        # InvariantCulture: with a comma decimal separator (es-ES...) "23,6" would split the CSV into one column too many
                        $line = [string]::Format([Globalization.CultureInfo]::InvariantCulture, "{0},{1:0},{2:0},{3:0.0},{4}", $t, $w, $r, $aw, $d.CurrentDiskQueueLength)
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

    # ---- flash with a timestamp on every line
    Write-Host ""
    $argStr = "--flash-clean --img $(Q $Img) --dev $(Q $dev) --confirm"
    if ($toolPre.Count -gt 0) { $argStr = (($toolPre | ForEach-Object { Q $_ }) -join " ") + " " + $argStr }
    $rc = [SondaRun]::Run($toolExe, $argStr, $absF.flash)

    Start-Sleep -Seconds 3
    Stop-Job $job -ErrorAction SilentlyContinue
    Remove-Job $job -Force -ErrorAction SilentlyContinue
    $job = $null

    # ---- audit (read-only)
    Write-Host ""
    Write-Host "Audit (read-only)..."
    try { Update-HostStorageCache } catch { }
    Start-Sleep -Seconds 3
    $aud = New-Object Collections.Generic.List[string]
    $aud.Add("== test: $ID")
    $aud.Add("== date: $((Get-Date).ToString('s'))")
    $aud.Add("")
    $aud.Add("== partitions of disk $n")
    try { $aud.Add(((Get-Partition -DiskNumber $n | Format-Table PartitionNumber, DriveLetter, Type, Offset, Size -AutoSize | Out-String).TrimEnd())) } catch { $aud.Add("(could not be read: $_)") }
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
            $aud.Add("== chkdsk $dl (without /f: read-only)")
            $ErrorActionPreference = "Continue"
            $ck = (& chkdsk $dl 2>&1 | ForEach-Object { "$_" }) -join "`r`n"
            $ckRc = $LASTEXITCODE
            $ErrorActionPreference = "Stop"
            $aud.Add($ck)
            $aud.Add("[exit=$ckRc]")
        } else {
            $aud.Add("== chkdsk skipped: partition 3 has no drive letter")
        }
    }
    [IO.File]::WriteAllText($absF.aud, ($aud -join "`r`n") + "`r`n", $utf8)

    # ---- summary (needs Python; summarize.py sits next to this script or in the folder above)
    Write-Host ""
    $py2 = Get-Command python -ErrorAction SilentlyContinue
    if (-not $py2) { $py2 = Get-Command py -ErrorAction SilentlyContinue }
    $sumPy = $null
    foreach ($cand in @(".\summarize.py", "..\summarize.py")) { if (Test-Path -LiteralPath $cand) { $sumPy = (Resolve-Path -LiteralPath $cand).Path; break } }
    if ($py2 -and $sumPy) {
        & $py2.Source $sumPy $ID
    } else {
        Write-Host "--- Quick summary ---"
        Get-Content $absF.flash | Where-Object { $_ -match '\[OK\]|END exit|ERROR|IO_EVENT' } | Select-Object -Last 8 | ForEach-Object { Write-Host $_ }
    }

    # ---- zip to send
    # the medium's model goes in the name (letters and digits only, no serial number) so the zips can be told apart
    $slug = (([string]$disk.FriendlyName) -replace '[^A-Za-z0-9]+', '-').Trim('-')
    if ($slug.Length -gt 24) { $slug = $slug.Substring(0, 24).Trim('-') }
    $zipName = if ($slug) { "nexus-sonda_${ID}_$slug.zip" } else { "nexus-sonda_$ID.zip" }
    $zip = Join-Path $PSScriptRoot "results\$zipName"
    $files = @(Get-ChildItem "results" | Where-Object { $_.Name -like "*_$ID.*" -or $_.Name -like "*_$ID.csv.err" } | Where-Object { $_.Extension -ne ".zip" })
    Compress-Archive -Path ($files | ForEach-Object { $_.FullName }) -DestinationPath $zip -Force
    Write-Host ""
    if ($rc -eq 0) { Write-Host "Flash finished (exit 0)." } else { Write-Host "The flash ended with exit $rc." }
    Write-Host "Send this file:  $zip"
    Write-Host "Before posting it publicly, check that it holds no personal data (the image path may include your user name)."
}
catch {
    Write-Host ""
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
}
finally {
    if ($job) { Stop-Job $job -ErrorAction SilentlyContinue; Remove-Job $job -Force -ErrorAction SilentlyContinue }
    Write-Host ""
    Read-Host "Press Enter to close"
}
