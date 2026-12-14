param(
    [Parameter(Mandatory=$true)]
    [string]$ManifestPath
)
$ErrorActionPreference = 'Stop'
$jobs = (Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json).jobs
$pollLimit = 360 + 150 * $jobs.Count
foreach ($job in $jobs) { $pollLimit += [math]::Ceiling(2.5 * $job.wait_s) }
if ((Get-ScheduledTask -TaskName MultisimUseCapture -ErrorAction SilentlyContinue).State -eq 'Running') {
    throw 'A Codex capture is still running.'
}
Remove-Item C:\Multisim-use\windows\codex_tek_result.json -Force -ErrorAction SilentlyContinue

$argStr = "C:\Multisim-use\windows\codex_tek_capture.py `"$ManifestPath`""
$act = New-ScheduledTaskAction -Execute 'C:\Multisim-use\windows\.venv\Scripts\python.exe' -Argument $argStr
$pri = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'MultisimUseCapture' -Action $act -Principal $pri -Settings $set -Force | Out-Null
Start-ScheduledTask -TaskName 'MultisimUseCapture'
for ($i = 0; $i -lt $pollLimit; $i++) {
    Start-Sleep -Milliseconds 400
    if (Test-Path C:\Multisim-use\windows\codex_tek_result.json) { break }
}
if (Test-Path C:\Multisim-use\windows\codex_tek_result.json) {
    Get-Content C:\Multisim-use\windows\codex_tek_result.json -Encoding UTF8
} else {
    Write-Error "Timeout waiting for codex_tek_result.json"
    exit 1
}
