# Laptop backup trigger for the video feed (owner approved 2026-11-18)

GitHub skips many scheduled runs, so this laptop can also start the `video-feed` workflow every 30 minutes
while it is on. `trigger.ps1` uses the existing `gh` login (no token is read or stored), skips when a sync
succeeded under 20 minutes ago or one is running, and logs one line per check to `trigger.log`.
`run-hidden.vbs` starts it with no window.

## Turn it on (paste once into Windows PowerShell)
```powershell
$vbs = 'C:\AAAA NEW AGE PRODUCTIONS\SHIVANSH WEBSITE NOTES\NEW THEME\tools\video-feed\laptop-trigger\run-hidden.vbs'
$a = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument ('"' + $vbs + '"')
$t = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 30)
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName 'Shivansh video feed sync' -Action $a -Trigger $t -Settings $s
```

## Pause / resume / remove
```powershell
Disable-ScheduledTask -TaskName 'Shivansh video feed sync'     # pause
Enable-ScheduledTask  -TaskName 'Shivansh video feed sync'     # resume
Unregister-ScheduledTask -TaskName 'Shivansh video feed sync' -Confirm:$false   # remove for good
```
Check it: open `trigger.log` (newest line last).
