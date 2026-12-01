Option Explicit
Dim files, shell, root, python, entry
Set files = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
root = files.GetParentFolderName(WScript.ScriptFullName)
python = files.BuildPath(root, ".venv\Scripts\pythonw.exe")
entry = files.BuildPath(root, "monitor_focus.py")
If Not files.FileExists(python) Then
    MsgBox "Please install Monitor Focus first. See README.md.", 48, "Monitor Focus"
    WScript.Quit 1
End If
shell.CurrentDirectory = root
shell.Run Chr(34) & python & Chr(34) & " " & Chr(34) & entry & Chr(34), 0, False
