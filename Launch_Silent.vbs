Set WshShell = CreateObject("WScript.Shell")
strPath = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)

If CreateObject("Scripting.FileSystemObject").FileExists(strPath & "\dist\RAMPilot\RAMPilot.exe") Then
    WshShell.Run """" & strPath & "\dist\RAMPilot\RAMPilot.exe""", 1, False
Else
    WshShell.CurrentDirectory = strPath
    WshShell.Run "pythonw """ & strPath & "\run_desktop.py""", 0, False
End If
