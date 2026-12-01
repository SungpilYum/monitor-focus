Set-Location -LiteralPath $PSScriptRoot
$focusPython = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
$focusScript = Join-Path $PSScriptRoot 'monitor_focus.py'
Start-Process -FilePath $focusPython -ArgumentList ('"' + $focusScript + '"') -WorkingDirectory $PSScriptRoot
