$ErrorActionPreference = "Stop"

Push-Location $PSScriptRoot

try {

    $python = Join-Path $PSScriptRoot "venv\Scripts\python.exe"

    Write-Host ""
    Write-Host "============================================" -ForegroundColor Cyan
    Write-Host " SECURE VOTING SYSTEM - UNIFIED STARTUP" -ForegroundColor Cyan
    Write-Host "============================================" -ForegroundColor Cyan

    foreach ($file in @(
        $python,
        "run.py",
        "monitor_runner.py",
        "app/services/system_runtime.py",
        "app/services/sync_worker.py",
        ".env"
    )) {

        if (-not (Test-Path $file -PathType Leaf)) {

            throw "Required project file missing: $file"
        }
    }

    Write-Host "[PASS] Required project files found" -ForegroundColor Green

    $listener = Get-NetTCPConnection `
        -LocalPort 5000 `
        -State Listen `
        -ErrorAction SilentlyContinue

    if ($listener) {

        throw "Port 5000 is already in use. Stop the existing server first."
    }

    Write-Host "[PASS] Application port available" -ForegroundColor Green

    Write-Host "[STARTING] Unified Secure Voting System"
    Write-Host "Central AI starts automatically after application readiness."
    Write-Host "Firebase synchronization follows the configured safety settings."
    Write-Host "Application URL: http://127.0.0.1:5000/"
    Write-Host "Press Ctrl+C once to request unified shutdown."
    Write-Host ""

    & $python -u "run.py"

    $exitCode = $LASTEXITCODE

    if ($exitCode -ne 0) {

        Write-Host "[STOPPED] Application exit code: $exitCode" -ForegroundColor Yellow
    }
    else {

        Write-Host "[STOPPED] Application process exited." -ForegroundColor Green
    }

    exit $exitCode

}
catch {

    Write-Host "[FAILED] $($_.Exception.Message)" -ForegroundColor Red

    exit 1

}
finally {

    Pop-Location
}
