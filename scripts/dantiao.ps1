param(
  [Parameter(Mandatory=$true, Position=0)]
  [ValidateSet("run", "doctor")]
  [string]$Command,

  [Parameter(Position=1, ValueFromRemainingArguments=$true)]
  [string[]]$Rest
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillRoot = Split-Path -Parent $ScriptDir
$PythonScript = Join-Path $ScriptDir "douyin_dantiao.py"
$VenvPython = Join-Path $SkillRoot ".venv\Scripts\python.exe"
$PythonExe = if (Test-Path -LiteralPath $VenvPython -PathType Leaf) { $VenvPython } else { "python" }

if ($Command -eq "run") {
  if (-not $Rest -or $Rest.Count -eq 0) {
    throw "run requires a Douyin link, share text, aweme_id, or links.txt path"
  }
  $InputText = $Rest[0]
  $Extra = @()
  if ($Rest.Count -gt 1) {
    $Extra = $Rest[1..($Rest.Count - 1)]
  }
  & $PythonExe $PythonScript run $InputText @Extra
  exit $LASTEXITCODE
}

& $PythonExe $PythonScript doctor @Rest
exit $LASTEXITCODE
