$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "Checking Python 3.11..."
py -3.11 --version
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.11 is not installed. Install Python 3.11.x, then rerun this script."
}

if (-not (Test-Path ".venv\\Scripts\\python.exe")) {
    Write-Host "Creating project virtual environment..."
    py -3.11 -m venv .venv
}

$Python = Join-Path $PSScriptRoot ".venv\\Scripts\\python.exe"
Write-Host "Upgrading pip..."
& $Python -m pip install --upgrade pip
Write-Host "Installing project and test dependencies..."
& $Python -m pip install -e ".[dev]"
Write-Host "Checking installed packages..."
& $Python -c "import numpy,pandas,scipy,pyarrow,lightgbm,sklearn,yaml,pytest; print('All dependencies imported successfully')"
Write-Host "Environment setup complete."
