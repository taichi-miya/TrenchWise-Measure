# Create a desktop shortcut for TrenchWise Measure (source install, uses .venv\Scripts\pythonw.exe).
# Usage: pwsh -File tools\make_shortcut.ps1
$root = Split-Path -Parent $PSScriptRoot
$pyw = Join-Path $root ".venv\Scripts\pythonw.exe"
$app = Join-Path $root "TrenchWise.pyw"
$ico = Join-Path $root "trenchwise\assets\icon.ico"
if (-not (Test-Path $pyw)) { throw "Python environment not found: $pyw (create .venv and run: pip install -e .)" }

$shell = New-Object -ComObject WScript.Shell
$lnkPath = Join-Path ([Environment]::GetFolderPath("Desktop")) "TrenchWise Measure.lnk"
$lnk = $shell.CreateShortcut($lnkPath)
$lnk.TargetPath = $pyw
$lnk.Arguments = "`"$app`""
$lnk.WorkingDirectory = $root
$lnk.IconLocation = "$ico,0"
$lnk.Description = "TrenchWise Measure - automatic trench-width measurement for SEM images"
$lnk.Save()
Write-Output "Created: $lnkPath"
