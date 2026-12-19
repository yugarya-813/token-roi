# Daily grid job for Windows Task Scheduler.
# Runs the resumable grid with the project venv and appends output to logs\grid_YYYY-MM-DD.log.
$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
New-Item -ItemType Directory -Force -Path "$repo\logs" | Out-Null
$log = Join-Path $repo ("logs\grid_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
$env:PYTHONIOENCODING = "utf-8"
"=== start $(Get-Date -Format o) ===" | Out-File -Append -Encoding utf8 $log
& "$repo\.venv\Scripts\python.exe" -u "$repo\scripts\run_grid.py" --resume *>&1 | Out-File -Append -Encoding utf8 $log
"=== end $(Get-Date -Format o) exit $LASTEXITCODE ===" | Out-File -Append -Encoding utf8 $log
exit $LASTEXITCODE
