param(
  [Parameter(Mandatory=$true, Position=0)]
  [ValidateSet("run", "doctor")]
  [string]$Command,

  [Parameter(Position=1, ValueFromRemainingArguments=$true)]
  [string[]]$Rest
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonScript = Join-Path $ScriptDir "douyin_dantiao.py"

if ($Command -eq "run") {
  if (-not $Rest -or $Rest.Count -eq 0) {
    throw "run requires a Douyin link, share text, aweme_id, or links.txt path"
  }
  $InputText = $Rest[0]
  $Extra = @()
  if ($Rest.Count -gt 1) {
    $Extra = $Rest[1..($Rest.Count - 1)]
  }
  & python $PythonScript run $InputText @Extra
  exit $LASTEXITCODE
}

& python $PythonScript doctor @Rest
exit $LASTEXITCODE
