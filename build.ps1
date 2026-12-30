$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
python -m PyInstaller --clean --noconfirm --onefile --windowed --noupx --name MindFerry --icon mindferry.ico --add-data "mindferry.ico;." --add-data "ui.html;." --add-data "local-models.json;." --add-data "LICENSE;." --add-data "vendor;vendor" --add-data "categories-ui.js;." --add-data "categories-ui.css;." --add-data "docs/categories-guide.html;docs" --collect-all pythonnet --collect-all clr_loader --hidden-import win32timezone app.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }
