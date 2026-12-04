# GpuMon fan helper (runs ELEVATED, hidden, at logon via task GpuMonFan)
# Polls AWCC WMI (alienfan-SDK v2 protocol) for fan RPMs, writes fan.txt next to this script.
# Read-only: only Thermal_Information is called, never Thermal_Control.
# Alienware laptops only. Non-Alienware machines can skip this file entirely.
$ErrorActionPreference = 'SilentlyContinue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$outFile = Join-Path $here 'fan.txt'

# one-shot: let alienfan-cli label the fans for us (read-only 'rpm' command), optional
$alienfan = Join-Path $env:LOCALAPPDATA 'AlienFan\alienfan-cli.exe'
if (Test-Path $alienfan) {
    & $alienfan rpm 2>&1 | Out-File -Encoding utf8 (Join-Path $here 'fan_cli.txt')
}

$inst = Get-CimInstance -Namespace root\wmi -ClassName AWCCWmiMethodFunction

function CallAWCC([uint32]$packed) {
    $r = Invoke-CimMethod -InputObject $inst -MethodName Thermal_Information -Arguments @{ arg2 = $packed }
    return [int]$r.argr
}

# Fan discovery: getPowerID(sub=3) at fIndex 0.. ; funcID < 0xa0 or == 0x132 is a fan
$vkinds = @()
for ($f = 0; $f -lt 16; $f++) {
    $fid = CallAWCC ([uint32](3 -bor ($f -shl 8)))
    if ($fid -le 0) { break }
    if (($fid -lt 0xa0) -or ($fid -eq 0x132)) { $vkinds += [int]($fid -band 0xff) }
}

while ($true) {
    $rpms = @()
    foreach ($v in $vkinds) {
        $rpms += (CallAWCC ([uint32](5 -bor ([int]$v -shl 8))))
    }
    ($rpms -join ' ') | Set-Content -Path $outFile -Encoding ascii
    Start-Sleep -Seconds 4
}
