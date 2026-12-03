# Build the Windows app: dist\TrenchWise\ (TrenchWise.exe + TrenchWise-cli.exe + bundled Tesseract)
# and dist\TrenchWise-<version>-win64.zip.
# A clean build environment (build\venv) with only the runtime dependencies is used, so that
# unrelated packages installed on the machine are not bundled.
# Usage: pwsh -File tools\build_exe.ps1 [-Python python] [-Tesseract "C:\Program Files\Tesseract-OCR"]
param(
    [string]$Python = "python",
    [string]$Tesseract = "C:\Program Files\Tesseract-OCR"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$venv = Join-Path $root "build\venv"
$py = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $py)) {
    & $Python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "could not create the build environment" }
}
& $py -m pip install -q --upgrade pip
& $py -m pip install -q . "pyinstaller>=6.0"
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

& $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build\pyinstaller tools\trenchwise.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$out = Join-Path $root "dist\TrenchWise"
# Bundle Tesseract OCR (Apache-2.0): the exe, its DLLs, English data and the licence.
if (Test-Path (Join-Path $Tesseract "tesseract.exe")) {
    $t = Join-Path $out "tesseract"
    New-Item -ItemType Directory -Force (Join-Path $t "tessdata") | Out-Null
    Copy-Item (Join-Path $Tesseract "tesseract.exe") $t
    Copy-Item (Join-Path $Tesseract "*.dll") $t
    Copy-Item (Join-Path $Tesseract "tessdata\eng.traineddata") (Join-Path $t "tessdata")
    $lic = Join-Path $t "LICENSE-tesseract.txt"
    Set-Content $lic "Tesseract OCR is bundled unmodified. It is licensed under the Apache License 2.0:`nhttps://github.com/tesseract-ocr/tesseract/blob/main/LICENSE`nhttps://www.apache.org/licenses/LICENSE-2.0"
} else {
    Write-Warning "Tesseract not found at $Tesseract - the app will ask for the scale-bar length."
}
Copy-Item LICENSE, README.md, README.ja.md $out
Copy-Item -Recurse -Force examples (Join-Path $out "examples")

$ver = (& $py -c "import trenchwise; print(trenchwise.__version__)").Trim()
$zip = Join-Path $root "dist\TrenchWise-$ver-win64.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path $out -DestinationPath $zip
Write-Output "Built: $out"
Write-Output "Zip:   $zip"
