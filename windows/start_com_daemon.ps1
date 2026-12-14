Stop-ScheduledTask -TaskName 'MultisimUseDaemon' -ErrorAction SilentlyContinue
$act = New-ScheduledTaskAction -Execute 'C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe' -Argument '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File C:\Multisim-use\windows\com_daemon.ps1'
$pri = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'MultisimUseDaemon' -Action $act -Principal $pri -Settings $set -Force | Out-Null
Start-ScheduledTask -TaskName 'MultisimUseDaemon'
