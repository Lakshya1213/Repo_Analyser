<#
.SYNOPSIS
    Starts both the RepoMind FastAPI backend (127.0.0.1:8000) and Vite React frontend (127.0.0.1:5173).
.EXAMPLE
    .\start_repomind.ps1
.EXAMPLE
    .\start_repomind.ps1 -NewWindows
.EXAMPLE
    .\start_repomind.ps1 -BackendOnly
#>
[CmdletBinding()]
param(
    [switch]$NewWindows,
    [switch]$BackendOnly,
    [switch]$FrontendOnly,
    [switch]$Reload
)

$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "repomind-website"
$PythonExe = Join-Path $BackendDir ".venv\Scripts\python.exe"
$ViteScript = Join-Path $FrontendDir "node_modules\vite\bin\vite.js"

if (-not $FrontendOnly -and -not (Test-Path $PythonExe)) {
    throw "Backend virtualenv Python not found at '$PythonExe'. Run Phase 0 setup first."
}
if (-not $BackendOnly -and -not (Test-Path $ViteScript)) {
    throw "Frontend dependencies not found at '$ViteScript'. Run 'npm install' inside repomind-website/ first."
}

$backendArgs = @("-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", "8000")
if ($Reload) {
    $backendArgs += "--reload"
}
$frontendArgs = @($ViteScript, "--host", "127.0.0.1", "--port", "5173")

if ($NewWindows) {
    if (-not $FrontendOnly) {
        Start-Process -FilePath $PythonExe -ArgumentList $backendArgs -WorkingDirectory $BackendDir
        Write-Host "[Backend]  Launched in new window -> http://127.0.0.1:8000" -ForegroundColor Cyan
    }
    if (-not $BackendOnly) {
        Start-Process -FilePath "node" -ArgumentList $frontendArgs -WorkingDirectory $FrontendDir
        Write-Host "[Frontend] Launched in new window -> http://127.0.0.1:5173" -ForegroundColor Green
    }
    exit 0
}

$procs = @()
try {
    Write-Host "Starting RepoMind servers (press Ctrl+C to stop both)..." -ForegroundColor White

    if (-not $FrontendOnly) {
        $backendProc = Start-Process -FilePath $PythonExe `
            -ArgumentList $backendArgs `
            -WorkingDirectory $BackendDir `
            -NoNewWindow `
            -PassThru
        $procs += $backendProc
        Write-Host "[Backend]  FastAPI running on http://127.0.0.1:8000 (PID $($backendProc.Id))" -ForegroundColor Cyan
    }

    if (-not $BackendOnly) {
        $frontendProc = Start-Process -FilePath "node" `
            -ArgumentList $frontendArgs `
            -WorkingDirectory $FrontendDir `
            -NoNewWindow `
            -PassThru
        $procs += $frontendProc
        Write-Host "[Frontend] Vite running on    http://127.0.0.1:5173 (PID $($frontendProc.Id))" -ForegroundColor Green
    }

    while ($true) {
        foreach ($p in $procs) {
            if ($p.HasExited) {
                throw "Process PID $($p.Id) exited unexpectedly with code $($p.ExitCode)."
            }
        }
        Start-Sleep -Milliseconds 500
    }
}
finally {
    foreach ($p in $procs) {
        if ($p -and -not $p.HasExited) {
            & taskkill /PID $p.Id /T /F 2>$null | Out-Null
        }
    }
    Write-Host "`nAll RepoMind servers stopped." -ForegroundColor Yellow
}
