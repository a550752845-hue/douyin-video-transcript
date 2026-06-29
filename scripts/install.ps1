param(
  [string]$Python = "",
  [string]$VenvDir = "",
  [switch]$SkipCudaPackages,
  [switch]$SkipPlaywrightBrowser,
  [switch]$SkipFfmpegInstall,
  [switch]$Force
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillRoot = Split-Path -Parent $ScriptDir

if (-not $VenvDir) {
  $VenvDir = Join-Path $SkillRoot ".venv"
}

function Resolve-Python {
  if ($Python) { return $Python }
  $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
  if ($pyLauncher) {
    try {
      & py -3.12 --version | Out-Null
      if ($LASTEXITCODE -eq 0) { return "py -3.12" }
    } catch {}
    try {
      & py -3.11 --version | Out-Null
      if ($LASTEXITCODE -eq 0) { return "py -3.11" }
    } catch {}
  }
  return "python"
}

function Invoke-Python {
  param([Parameter(ValueFromRemainingArguments=$true)][string[]]$Args)
  $cmd = Resolve-Python
  if ($cmd -like "py -*") {
    $parts = $cmd.Split(" ", 2)
    & $parts[0] $parts[1] @Args
  } else {
    & $cmd @Args
  }
  if ($LASTEXITCODE -ne 0) {
    throw "Python command failed: $cmd $($Args -join ' ')"
  }
}

Write-Host "Creating Python virtual environment: $VenvDir"
if ($Force -and (Test-Path -LiteralPath $VenvDir)) {
  Remove-Item -LiteralPath $VenvDir -Recurse -Force
}
if (-not (Test-Path -LiteralPath $VenvDir)) {
  Invoke-Python -m venv $VenvDir
}

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VenvPython -PathType Leaf)) {
  throw "Virtual environment Python not found: $VenvPython"
}

Write-Host "Upgrading pip tooling..."
& $VenvPython -m pip install --upgrade pip setuptools wheel
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed" }

Write-Host "Installing Python ASR/browser dependencies..."
& $VenvPython -m pip install -r (Join-Path $SkillRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "requirements install failed" }

if (-not $SkipCudaPackages) {
  Write-Host "Installing NVIDIA CUDA runtime Python wheels. This may download more than 1 GB."
  & $VenvPython -m pip install -r (Join-Path $SkillRoot "requirements-cuda.txt")
  if ($LASTEXITCODE -ne 0) {
    throw "CUDA package install failed. Re-run with -SkipCudaPackages only if CUDA/cuDNN are already installed system-wide."
  }
}

if (-not $SkipPlaywrightBrowser) {
  Write-Host "Installing Playwright Chromium browser..."
  & $VenvPython -m playwright install chromium
  if ($LASTEXITCODE -ne 0) { throw "Playwright browser install failed" }
}

$ffmpeg = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (-not $ffmpeg -and -not $SkipFfmpegInstall) {
  $winget = Get-Command winget -ErrorAction SilentlyContinue
  if ($winget) {
    Write-Host "ffmpeg not found. Installing ffmpeg with winget..."
    winget install --id Gyan.FFmpeg -e --accept-package-agreements --accept-source-agreements
  } else {
    Write-Warning "ffmpeg not found and winget is unavailable. Install ffmpeg manually and ensure it is on PATH."
  }
}

$nvidiaSmi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if (-not $nvidiaSmi) {
  Write-Warning "nvidia-smi was not found. GPU ASR requires an NVIDIA driver and CUDA-capable GPU."
}

Write-Host ""
Write-Host "Install finished. Running doctor..."
& $VenvPython (Join-Path $ScriptDir "douyin_dantiao.py") doctor
exit $LASTEXITCODE
