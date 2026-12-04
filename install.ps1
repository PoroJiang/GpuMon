# GpuMon installer: create a Startup shortcut pointing at pythonw + gpumon.pyw.
# Per-user, no admin needed. Run: powershell -ExecutionPolicy Bypass -File install.ps1
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$script = Join-Path $here 'gpumon.pyw'
if (-not (Test-Path $script)) { Write-Host 'gpumon.pyw not found next to this script.'; exit 1 }

# find pythonw.exe: Hermes bundled python first, then any pythonw on PATH
$pyw = $null
$roots = @((Join-Path $env:LOCALAPPDATA 'hermes\tools'), (Join-Path $env:LOCALAPPDATA 'Programs'))
foreach ($c in $roots) {
    if (Test-Path $c) {
        $hit = Get-ChildItem -Path $c -Filter 'pythonw.exe' -Recurse -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending | Select-Object -First 1
        if ($hit) { $pyw = $hit.FullName; break }
    }
}
if (-not $pyw) {
    $cmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($cmd) { $pyw = $cmd.Source }
}
if (-not $pyw) { Write-Host 'pythonw.exe not found. Install Python 3 first.'; exit 1 }

# verify deps in that interpreter
& ($pyw -replace 'pythonw\.exe$', 'python.exe') -c "import psutil, PIL, pystray" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Missing deps. Run: pip install psutil pillow pystray'
    exit 1
}

$ws = New-Object -ComObject WScript.Shell
$lnkPath = Join-Path ([Environment]::GetFolderPath('Startup')) 'GpuMon.lnk'
$lnk = $ws.CreateShortcut($lnkPath)
$lnk.TargetPath = $pyw
$lnk.Arguments = '"' + $script + '"'
$lnk.WorkingDirectory = $here
$lnk.Save()
Write-Host ('Startup shortcut created: ' + $lnkPath)
Write-Host ('pythonw: ' + $pyw)
Write-Host 'Log off/on (or double-click gpumon.pyw) to start GpuMon.'
