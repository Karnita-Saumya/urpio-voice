<#
  Final pre-deployment test of the Cloned Voice TTS API.
  Start the server first (.\run_server.ps1) in another terminal.

  Usage:
      .\test_api.ps1                                  # tests http://127.0.0.1:8010
      .\test_api.ps1 -Url https://your-deployed-host  # test the deployed service

  It makes 2 small real Sarvam calls (one male, one female), checks every endpoint and
  error case, saves the audio to output\api_male_test.wav and output\api_female_test.wav,
  and deletes its test audio from MongoDB afterwards.
#>
param([string]$Url = "http://127.0.0.1:8010")

Set-Location $PSScriptRoot
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Write-Host "ERROR: .venv not found. Run .\run_server.ps1 once first." -ForegroundColor Red; exit 1 }

Write-Host "Testing $Url ..." -ForegroundColor Cyan
& $py tests\smoke_test.py $Url
$code = $LASTEXITCODE

Write-Host ""
if ($code -eq 0) {
    Write-Host "ALL TESTS PASSED - ready to deploy." -ForegroundColor Green
    Write-Host "Listen to: output\api_male_test.wav and output\api_female_test.wav"
} else {
    Write-Host "SOME TESTS FAILED - see FAIL lines above." -ForegroundColor Red
    Write-Host "Tips: is the server running? Is the URL/port right? Check the server terminal for errors."
}
exit $code
