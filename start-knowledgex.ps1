param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Net.Http
$projectRoot = $PSScriptRoot
$backendRoot = Join-Path $projectRoot 'backend'
$frontendRoot = Join-Path $projectRoot 'frontend'
$pythonPath = Join-Path $backendRoot '.venv/Scripts/python.exe'
$vitePath = Join-Path $frontendRoot 'node_modules/vite/bin/vite.js'
if (-not (Test-Path $pythonPath)) { throw 'Install the backend virtual environment in backend/.venv first.' }
if (-not (Test-Path $vitePath)) { throw 'Run npm ci in frontend first.' }
$nodePath = (Get-Command node.exe -ErrorAction Stop).Source
$logDirectory = Join-Path ([System.IO.Path]::GetTempPath()) 'knowledgex-local'
New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null

# Reuse a running KnowledgeX instance before checking whether the ports are free.
$existingHandler = [System.Net.Http.HttpClientHandler]::new()
$existingHandler.UseProxy = $false
$existingClient = [System.Net.Http.HttpClient]::new($existingHandler)
$existingClient.Timeout = [TimeSpan]::FromSeconds(2)
try {
    $existingPage = $existingClient.GetStringAsync('http://127.0.0.1:5188/').GetAwaiter().GetResult()
    $existingApi = $existingClient.GetStringAsync('http://127.0.0.1:8011/').GetAwaiter().GetResult()
    if ($existingPage.Contains('<title>KnowledgeX') -and $existingApi.Contains('Welcome to KnowledgeX')) {
        Write-Output 'KnowledgeX is already running at http://127.0.0.1:5188/'
        if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:5188/' }
        return
    }
} catch { } finally { $existingClient.Dispose(); $existingHandler.Dispose() }

foreach ($portNumber in @(5188, 8011)) {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $portNumber)
    try { $listener.Start() } catch { throw "Port $portNumber is already in use. Close the app using it and try again." } finally { $listener.Stop() }
}

$backendProcess = $null
$frontendProcess = $null
$previousProxy = $env:KNOWLEDGEX_API_PROXY_TARGET
$previousApiBase = $env:VITE_API_BASE_URL
try {
    $env:KNOWLEDGEX_API_PROXY_TARGET = 'http://127.0.0.1:8011'
    $env:VITE_API_BASE_URL = ''
    $backendProcess = Start-Process -FilePath $pythonPath -ArgumentList '-m uvicorn app.main:app --host 127.0.0.1 --port 8011' -WorkingDirectory $backendRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logDirectory 'backend.out.log') -RedirectStandardError (Join-Path $logDirectory 'backend.err.log') -PassThru
    $frontendProcess = Start-Process -FilePath $nodePath -ArgumentList 'node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5188 --strictPort' -WorkingDirectory $frontendRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logDirectory 'frontend.out.log') -RedirectStandardError (Join-Path $logDirectory 'frontend.err.log') -PassThru
    $handler = [System.Net.Http.HttpClientHandler]::new()
    $handler.UseProxy = $false
    $client = [System.Net.Http.HttpClient]::new($handler)
    $client.Timeout = [TimeSpan]::FromSeconds(2)
    try {
        $ready = $false
        for ($attempt = 0; $attempt -lt 45; $attempt++) {
            if ($backendProcess.HasExited -or $frontendProcess.HasExited) { break }
            try {
                $healthResponse = $client.GetAsync('http://127.0.0.1:8011/health').GetAwaiter().GetResult()
                $pageResponse = $client.GetStringAsync('http://127.0.0.1:5188/').GetAwaiter().GetResult()
                if ($healthResponse.IsSuccessStatusCode -and $pageResponse.Contains('KnowledgeX')) { $ready = $true; break }
            } catch { }
            Start-Sleep -Seconds 1
        }
    } finally { $client.Dispose(); $handler.Dispose() }
    if (-not $ready) { throw "KnowledgeX did not start. Check logs in $logDirectory." }
    Write-Output 'KnowledgeX is ready at http://127.0.0.1:5188/'
    Write-Output "Process IDs: frontend $($frontendProcess.Id), backend $($backendProcess.Id). Logs are in $logDirectory."
    if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:5188/' }
} catch {
    if ($frontendProcess -and -not $frontendProcess.HasExited) { Stop-Process -Id $frontendProcess.Id }
    if ($backendProcess -and -not $backendProcess.HasExited) { Stop-Process -Id $backendProcess.Id }
    throw
} finally {
    $env:KNOWLEDGEX_API_PROXY_TARGET = $previousProxy
    $env:VITE_API_BASE_URL = $previousApiBase
}
