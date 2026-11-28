<#
  Start the Cloned Voice TTS API on this computer.

  Usage (from the Voice-Clone folder):
      .\run_server.ps1                 # http://127.0.0.1:8010, auto-reload on code changes
      .\run_server.ps1 -Port 8020      # use another port
      .\run_server.ps1 -NoReload       # run like production (no auto-reload)

  Stop the server with Ctrl+C.
#>
param(
    [int]$Port = 8010,
    [switch]$NoReload
)

Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

function Stop-WithError($msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }

# 1. Python environment (uses the project's .venv, not conda's Python)
if (-not (Test-Path $py)) {
    Write-Host "Creating virtual environment .venv ..." -ForegroundColor Cyan
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Could not create .venv. Is Python 3 installed?" }
}
& $py -c "import fastapi, uvicorn, pymongo, sarvamai, pydantic_settings" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing packages from requirements.txt ..." -ForegroundColor Cyan
    & $py -m pip install -q -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Stop-WithError "pip install failed." }
}

# 2. Settings in .env (only names are checked; values are never printed)
if (-not (Test-Path ".env")) { Stop-WithError ".env not found. Copy .env.example to .env and fill it in." }
$names = Get-Content ".env" | Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*\s*=\s*\S' } |
         ForEach-Object { (($_ -split '=', 2)[0]).Trim().ToUpper() }
$missing = @()
foreach ($k in 'SARVAM_API_KEY', 'MALE_VOICE_ID', 'FEMALE_VOICE_ID') { if ($k -notin $names) { $missing += $k } }
if (('MONGO_DB_URI' -notin $names) -and ('MONGODB_URI' -notin $names)) { $missing += 'MONGO_DB_URI' }
if ($missing) { Stop-WithError "Missing in .env: $($missing -join ', ')" }
if ('SERVICE_API_KEY' -notin $names) {
    Write-Host "WARNING: SERVICE_API_KEY not set - the API will accept requests without a key." -ForegroundColor Yellow
}

# 3. Port must be free
$busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    $proc = (Get-Process -Id $busy[0].OwningProcess -ErrorAction SilentlyContinue).ProcessName
    Stop-WithError "Port $Port is already in use (by '$proc'). Try: .\run_server.ps1 -Port $($Port + 10)"
}

# 4. Start
$base = "http://127.0.0.1:$Port"
Write-Host ""
Write-Host "Starting Cloned Voice TTS API" -ForegroundColor Green
Write-Host "  API docs (try it in the browser): $base/docs"
Write-Host "  Health check:                     $base/health"
Write-Host "  Run the tests in a 2nd terminal:  .\test_api.ps1 -Url $base"
Write-Host "  Stop: Ctrl+C"
Write-Host ""

$uvArgs = @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port")
if (-not $NoReload) { $uvArgs += @("--reload", "--reload-dir", "app") }
& $py @uvArgs
