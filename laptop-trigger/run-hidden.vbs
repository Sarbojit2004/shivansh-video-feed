' Starts trigger.ps1 with no window at all (Task Scheduler + powershell -WindowStyle Hidden still flashes one).
Dim sh, dir
Set sh = CreateObject("WScript.Shell")
dir = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.Run "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & dir & "\trigger.ps1""", 0, False
