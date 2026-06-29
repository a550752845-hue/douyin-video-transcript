param(
  [string]$VenvDir = ""
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillRoot = Split-Path -Parent $ScriptDir
if (-not $VenvDir) {
  $VenvDir = Join-Path $SkillRoot ".venv"
}

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$PythonExe = if (Test-Path -LiteralPath $VenvPython -PathType Leaf) { $VenvPython } else { "python" }

& $PythonExe (Join-Path $ScriptDir "douyin_dantiao.py") doctor
exit $LASTEXITCODE
