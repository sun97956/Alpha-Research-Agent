$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$Python = Join-Path $PSScriptRoot ".venv\\Scripts\\python.exe"
if (-not (Test-Path $Python)) {
    throw "Virtual environment not found. Run .\\setup_experiment_b.ps1 first."
}

Write-Host "Running input preflight..."
& $Python scripts/preflight_experiment_b.py --config configs/experiment_b.yaml --data-dir data
if ($LASTEXITCODE -ne 0) {
    throw "Preflight failed. Fix the reported inputs before running Experiment B."
}

Write-Host "Running Experiment B (100 individuals x 10 generations)..."
& $Python scripts/run_evolution_experiment.py --config configs/experiment_b.yaml --data-dir data --seed-pool experiment_inputs/A_seed_pool.json
if ($LASTEXITCODE -ne 0) {
    throw "Experiment B failed. Review the error above."
}
Write-Host "Experiment B finished. Results are in results\\exp_b."
