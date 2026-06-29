param(
  [string]$ProfileDir = ""
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillRoot = Split-Path -Parent $ScriptDir
$CodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE ".codex" }
if (-not $ProfileDir) {
  $ProfileDir = Join-Path $CodexHome "auth\douyin-profile"
}

$VenvPython = Join-Path $SkillRoot ".venv\Scripts\python.exe"
$PythonExe = if (Test-Path -LiteralPath $VenvPython -PathType Leaf) { $VenvPython } else { "python" }

& $PythonExe (Join-Path $ScriptDir "work_links.py") login --profile-dir $ProfileDir
exit $LASTEXITCODE
