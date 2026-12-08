# Citense one-time setup for Windows.
# Run by double-clicking setup.bat, or in PowerShell:  powershell -ExecutionPolicy Bypass -File setup.ps1 [-Yes] [-Model llama3.1:8b] [-SkipOllama]
param(
    [switch]$Yes,                       # answer "yes" to install prompts (Python / Ollama via winget)
    [string]$Model = "llama3.1:8b",     # Ollama model to pull (use llama3.2:3b on low-RAM laptops)
    [switch]$SkipOllama,
    [switch]$SkipTests
)
# Native tools (pip, py) write warnings to stderr; "Stop" would abort on them in Windows PowerShell 5.1.
# We check $LASTEXITCODE explicitly instead.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

function Step($msg) { Write-Host "`n=== $msg ===" -ForegroundColor Cyan }
function Ask($msg) { if ($Yes) { return $true }; return (Read-Host "$msg (y/n)") -match '^[yY]' }
function Check($what) { if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: $what (exit $LASTEXITCODE)" -ForegroundColor Red; exit 1 } }

# ---------------------------------------------------------------- 1. Python
Step "1/6  Finding Python 3.10-3.13"
$pyExe = $null; $pyArgs = @()
foreach ($v in @("3.11", "3.12", "3.10", "3.13")) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py "-$v" -c "import sys" 2>$null
        if ($LASTEXITCODE -eq 0) { $pyExe = "py"; $pyArgs = @("-$v"); break }
    }
}
if (-not $pyExe -and (Get-Command python -ErrorAction SilentlyContinue)) {
    & python -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) { $pyExe = "python" }
}
if (-not $pyExe) {
    Write-Host "No suitable Python found." -ForegroundColor Yellow
    if ((Get-Command winget -ErrorAction SilentlyContinue) -and (Ask "Install Python 3.11 with winget now?")) {
        winget install -e --id Python.Python.3.11 --accept-package-agreements --accept-source-agreements
        Write-Host "Python installed. Close this window and run setup.bat again." -ForegroundColor Green
        exit 0
    }
    Write-Host "Install Python 3.11 from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then re-run."
    exit 1
}
& $pyExe @pyArgs --version

# ---------------------------------------------------------------- 2. virtual environment + packages
Step "2/6  Creating virtual environment (.venv) and installing packages (several minutes, ~1.5 GB)"
if (-not (Test-Path ".venv\Scripts\python.exe")) { & $pyExe @pyArgs -m venv .venv; Check "venv creation" }
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
& $venvPy -m pip install --upgrade pip; Check "pip upgrade"
& $venvPy -m pip install -r app/requirements.txt; Check "pip install -r app/requirements.txt"
& $venvPy -m pip install -e . --no-deps; Check "pip install -e ."
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env"; Write-Host "Created .env from .env.example" }

# ---------------------------------------------------------------- 3. retrieval models
Step "3/6  Downloading embedding + reranker models (~150 MB, cached in your user folder)"
& $venvPy -c "from sentence_transformers import SentenceTransformer, CrossEncoder; SentenceTransformer('BAAI/bge-small-en-v1.5'); CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2'); print('models ready')"
if ($LASTEXITCODE -ne 0) { Write-Host "Model download failed - Citense will fall back to offline lexical models until it succeeds." -ForegroundColor Yellow }

# ---------------------------------------------------------------- 4. Ollama + Llama 3
Step "4/6  Ollama + $Model"
if ($SkipOllama) { Write-Host "Skipped." } else {
    $ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
    if (-not $ollama) {
        $guess = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
        if (Test-Path $guess) { $ollama = $guess }
    }
    if (-not $ollama -and (Get-Command winget -ErrorAction SilentlyContinue) -and (Ask "Ollama is not installed. Install it with winget now?")) {
        winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
        $guess = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
        if (Test-Path $guess) { $ollama = $guess }
    }
    if ($ollama) {
        Write-Host "Pulling $Model (about 4.7 GB for llama3.1:8b; 2 GB for llama3.2:3b)..."
        & $ollama pull $Model
        if ($LASTEXITCODE -ne 0) { Write-Host "Pull failed. Start Ollama from the Start menu, then run: ollama pull $Model" -ForegroundColor Yellow }
    } else {
        Write-Host "Ollama not installed. Get it from https://ollama.com/download, then run: ollama pull $Model" -ForegroundColor Yellow
        Write-Host "(Citense still works without it: choose 'No LLM' or Groq on the Settings page.)"
    }
}

# ---------------------------------------------------------------- 5. tests
Step "5/6  Running the test suite"
if ($SkipTests) { Write-Host "Skipped." } else {
    & $venvPy -m pytest -q
    if ($LASTEXITCODE -ne 0) { Write-Host "Some tests failed - see output above." -ForegroundColor Yellow }
}

# ---------------------------------------------------------------- 6. demo data + health check
Step "6/6  Loading the demo library and checking components"
& $venvPy -m citense samples
& $venvPy -m citense doctor

Write-Host "`nSetup complete. Start the app with run.bat (opens http://localhost:8501)." -ForegroundColor Green
