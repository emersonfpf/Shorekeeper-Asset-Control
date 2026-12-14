' ==============================================================================
'   SHOREKEEPER - LANÇADOR TOTALMENTE SILENCIOSO (ZERO CMD / SEM TELAS PRETAS)
' ==============================================================================
Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
strPath = fso.GetParentFolderName(WScript.ScriptFullName)

venvPythonw = strPath & "\.venv\Scripts\pythonw.exe"
mainScript = strPath & "\main.py"

WshShell.CurrentDirectory = strPath

If fso.FileExists(venvPythonw) Then
    ' Executa com janela oculta (0) e sem esperar retorno (False)
    WshShell.Run """" & venvPythonw & """ """ & mainScript & """", 0, False
Else
    ' Fallback para pythonw global
    WshShell.Run "pythonw """ & mainScript & """", 0, False
End If

