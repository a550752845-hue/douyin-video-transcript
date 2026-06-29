param(
  [Parameter(Mandatory=$true, Position=0)]
  [string]$InputText,

  [switch]$LinksOnly,
  [switch]$Force,
  [switch]$DryRun,
  [switch]$AllowMismatch,
  [switch]$KeepBrowserOpen,
  [switch]$DisablePersistentProfile,

  [string]$Session = "douyin-profile-to-transcript",
  [string]$ProfileDir = "",
  [string]$OutputRoot = "",
  [string]$WorkLinkDir = "",
  [string]$DantiaoScript = "",
  [string]$Python = "",
  [ValidateSet("playwright", "ytdlp", "auto")]
  [string]$MetadataBackend = "auto",
  [int]$MetadataWorkers = 4,
  [int]$MetadataWaitMs = 5000,
  [int]$MetadataGotoTimeoutMs = 20000,
  [int]$MetadataZeroHitLimit = 12,
  [string]$MetadataCacheFile = ""
)

$ErrorActionPreference = "Stop"

function New-StringFromCodepoints {
  param(
    [Parameter(Mandatory=$true)]
    [int[]]$Codepoints
  )

  return -join ($Codepoints | ForEach-Object { [char]$_ })
}

$ScriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
$SkillRoot = Split-Path -Parent $ScriptRoot
$CodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE ".codex" }
$DefaultOutputRoot = "D:\" + (New-StringFromCodepoints @(0x77e5, 0x8bc6, 0x5e93))

if (-not $ProfileDir) {
  $ProfileDir = Join-Path $CodexHome "auth\douyin-profile"
}
if (-not $DantiaoScript) {
  $DantiaoScript = Join-Path $ScriptRoot "dantiao.ps1"
}
if (-not $Python) {
  $VenvPython = Join-Path $SkillRoot ".venv\Scripts\python.exe"
  $Python = if (Test-Path -LiteralPath $VenvPython -PathType Leaf) { $VenvPython } else { "python" }
}

if (-not $OutputRoot) {
  $OutputRoot = $DefaultOutputRoot
}
if (-not $WorkLinkDir) {
  $WorkLinkDir = Join-Path -Path $OutputRoot -ChildPath "_work-links"
}
$ShouldKeepBrowserOpen = [bool]$KeepBrowserOpen

function ConvertFrom-JsonRaw {
  param(
    [Parameter(Mandatory=$true)]
    [string]$Raw
  )

  try {
    return $Raw | ConvertFrom-Json
  } catch {
    throw "Cannot parse JSON from command output:`n$Raw"
  }
}

function Compress-JavaScript {
  param(
    [Parameter(Mandatory=$true)]
    [string]$Script
  )

  return (($Script -replace "(`r`n|`n|`r)", " ") -replace '\s{2,}', ' ').Trim()
}

function Test-IsExistingFile {
  param([string]$Value)

  if (-not $Value) { return $false }
  return Test-Path -LiteralPath $Value -PathType Leaf
}

function Resolve-InputText {
  param([string]$Value)

  if (-not $Value) { return $Value }
  if (Test-Path -LiteralPath $Value -PathType Leaf) { return $Value }
  $match = [regex]::Match($Value, 'https?://[^\s<>\]\)"'']+')
  if ($match.Success) {
    $url = $match.Value.TrimEnd('.', ',', ';', '!', '?', ')')
    $stopChars = @(
      [char]0xFF0C, [char]0x3002, [char]0xFF01, [char]0xFF1F,
      [char]0x3001, [char]0xFF1B, [char]0xFF1A
    )
    $stopAt = -1
    foreach ($ch in $stopChars) {
      $idx = $url.IndexOf($ch)
      if ($idx -ge 0 -and ($stopAt -lt 0 -or $idx -lt $stopAt)) {
        $stopAt = $idx
      }
    }
    if ($stopAt -ge 0) {
      $url = $url.Substring(0, $stopAt)
    }
    return $url
  }
  return $Value.Trim()
}

function Test-IsWorkLink {
  param([string]$Value)

  return $Value -match '^https?://(www\.)?douyin\.com/(video|note|article)/\d+'
}

function Test-IsVideoLink {
  param([string]$Value)

  return $Value -match '^https?://(www\.)?douyin\.com/video/\d+'
}

function Write-LinesUtf8 {
  param(
    [Parameter(Mandatory=$true)]
    [string]$Path,
    [Parameter(Mandatory=$true)]
    [string[]]$Lines
  )

  $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
  if (-not $Lines) {
    [System.IO.File]::WriteAllText($Path, "", $utf8NoBom)
    return
  }
  [System.IO.File]::WriteAllLines($Path, $Lines, $utf8NoBom)
}

function Write-TextUtf8 {
  param(
    [Parameter(Mandatory=$true)]
    [string]$Path,
    [Parameter(Mandatory=$true)]
    [string]$Text
  )

  $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
  [System.IO.File]::WriteAllText($Path, $Text, $utf8NoBom)
}

function New-SafeStamp {
  return (Get-Date).ToString("yyyyMMdd-HHmmss")
}

function Write-RunReport {
  param(
    [Parameter(Mandatory=$true)]
    [hashtable]$Data,
    [string]$Path = ""
  )

  if (-not $Path) {
    New-Item -ItemType Directory -Force -Path $WorkLinkDir | Out-Null
    $Path = Join-Path $WorkLinkDir "$(New-SafeStamp)-profile-to-transcript-report.json"
  }
  Write-TextUtf8 -Path $Path -Text ($Data | ConvertTo-Json -Depth 20)
  Write-Host "Run report: $Path"
  return $Path
}

function Get-WorksNumber {
  param([string]$WorksText)

  if (-not $WorksText) { return $null }
  $match = [regex]::Match($WorksText, '\d+')
  if (-not $match.Success) { return $null }
  return [int]$match.Value
}

function Invoke-Dantiao {
  param([string]$LinksPath)

  $dantiaoArgs = @(
    "-NoProfile", "-ExecutionPolicy", "Bypass",
    "-File", $DantiaoScript,
    "run", $LinksPath,
    "--output-dir", $OutputRoot,
    "--cookies-from-browser", "none",
    "--metadata-backend", $MetadataBackend,
    "--metadata-workers", ([string]$MetadataWorkers),
    "--metadata-wait-ms", ([string]$MetadataWaitMs),
    "--metadata-goto-timeout-ms", ([string]$MetadataGotoTimeoutMs),
    "--metadata-zero-hit-limit", ([string]$MetadataZeroHitLimit)
  )
  if (-not $DisablePersistentProfile) {
    $dantiaoArgs += @("--metadata-profile-dir", $ProfileDir)
  }
  if ($MetadataCacheFile) {
    $dantiaoArgs += @("--metadata-cache-file", $MetadataCacheFile)
  }
  if ($Force) { $dantiaoArgs += "--force" }
  if ($DryRun) { $dantiaoArgs += "--dry-run" }

  Write-Host ""
  Write-Host "Starting transcript run for video links: $LinksPath"
  $output = & powershell @dantiaoArgs
  $exitCode = $LASTEXITCODE

  if ($output) {
    $output | ForEach-Object { Write-Host $_ }
  }
  if ($exitCode -ne 0) {
    throw "Transcript runner failed with exit code $exitCode"
  }

  $jsonLine = @($output | Where-Object { $_ -match '^\s*\{' } | Select-Object -Last 1)
  if ($jsonLine.Count -gt 0) {
    try {
      $result = ($jsonLine[-1] | ConvertFrom-Json)
      Write-Host ""
      Write-Host "Transcript status: $($result.status)"
      if ($result.summary) { Write-Host "summary: $($result.summary)" }
      if ($result.state) { Write-Host "state: $($result.state)" }
      if ($result.counts) { Write-Host "counts: $($result.counts | ConvertTo-Json -Compress)" }
      return $result
    } catch {
      Write-Host "Transcript run finished, but the final JSON line could not be parsed."
    }
  }
  return $null
}

function Get-VideoLinksFromFile {
  param(
    [Parameter(Mandatory=$true)]
    [string]$Path
  )

  $lines = Get-Content -LiteralPath $Path | ForEach-Object { $_.Trim() } | Where-Object { $_ }
  return @($lines | Where-Object { Test-IsVideoLink $_ })
}

function Save-FilteredVideoLinks {
  param(
    [Parameter(Mandatory=$true)]
    [string]$SourcePath,
    [Parameter(Mandatory=$true)]
    [string[]]$VideoLinks
  )

  New-Item -ItemType Directory -Force -Path $WorkLinkDir | Out-Null
  $stamp = New-SafeStamp
  $linksPath = Join-Path $WorkLinkDir "$stamp-filtered-video-links.txt"
  Write-LinesUtf8 $linksPath $VideoLinks
  Write-Host "Source link file: $SourcePath"
  Write-Host "Filtered video link file: $linksPath"
  return $linksPath
}

function Save-DirectInputAndRun {
  param(
    [Parameter(Mandatory=$true)]
    [string[]]$Links
  )

  New-Item -ItemType Directory -Force -Path $WorkLinkDir | Out-Null
  $stamp = New-SafeStamp
  $linksPath = Join-Path $WorkLinkDir "$stamp-direct-video-links.txt"
  Write-LinesUtf8 $linksPath $Links
  Write-Host "Video link file: $linksPath"
  if (-not $LinksOnly) {
    Invoke-Dantiao $linksPath
  }
}

if (-not (Test-Path -LiteralPath $DantiaoScript -PathType Leaf)) {
  throw "Transcript script not found: $DantiaoScript"
}

$OriginalInputText = $InputText
$InputText = Resolve-InputText -Value $InputText
if ($InputText -ne $OriginalInputText) {
  Write-Host "Resolved input to: $InputText"
}

if (Test-IsExistingFile $InputText) {
  Write-Host "Existing link file detected: $InputText"
  $videoLinks = Get-VideoLinksFromFile -Path $InputText
  if ($videoLinks.Count -eq 0) {
    throw "The link file has no /video/ links, so no transcript can be generated: $InputText"
  }
  $linksPath = $InputText
  $allNonEmptyLines = @(Get-Content -LiteralPath $InputText | ForEach-Object { $_.Trim() } | Where-Object { $_ })
  if ($videoLinks.Count -ne $allNonEmptyLines.Count) {
    $linksPath = Save-FilteredVideoLinks -SourcePath $InputText -VideoLinks $videoLinks
  }
  if ($LinksOnly) {
    Write-RunReport -Data @{
      input = $OriginalInputText
      resolvedInput = $InputText
      status = "LINKS_ONLY"
      sourceLinksPath = $InputText
      videoLinksPath = $linksPath
      videoCount = $videoLinks.Count
      created = (Get-Date).ToString("o")
    } | Out-Null
  } else {
    $dantiaoResult = Invoke-Dantiao -LinksPath $linksPath
    Write-RunReport -Data @{
      input = $OriginalInputText
      resolvedInput = $InputText
      status = "DANTIAO_RUN"
      sourceLinksPath = $InputText
      videoLinksPath = $linksPath
      videoCount = $videoLinks.Count
      dantiao = $dantiaoResult
      created = (Get-Date).ToString("o")
    } | Out-Null
  }
  return
}

if (Test-IsVideoLink $InputText) {
  Save-DirectInputAndRun -Links @($InputText)
  return
}

if (Test-IsWorkLink $InputText) {
  throw "This combo entry sends only /video/ links to ASR. A non-video work link was detected. Pass a profile/short link, or put video links into a links.txt file. Input: $InputText"
}

New-Item -ItemType Directory -Force -Path $WorkLinkDir | Out-Null
$stamp = New-SafeStamp
$allLinksPath = Join-Path $WorkLinkDir "$stamp-all-work-links.txt"
$videoLinksPath = Join-Path $WorkLinkDir "$stamp-video-links.txt"
$metaPath = Join-Path $WorkLinkDir "$stamp-extract-meta.json"
$reportPath = Join-Path $WorkLinkDir "$stamp-profile-to-transcript-report.json"

$opened = $false
try {
  Write-Host "Opening Douyin page: $InputText"
  if ($DisablePersistentProfile) {
    throw "Author profile extraction requires a persistent Douyin browser profile. Remove -DisablePersistentProfile or pass -ProfileDir."
  }
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $ProfileDir) | Out-Null
  Write-Host "Using persistent browser profile: $ProfileDir"

  Write-Host ""
  Write-Host "Scrolling and extracting work links..."
  $extractArgs = @(
    (Join-Path $ScriptRoot "work_links.py"),
    "extract",
    $InputText,
    "--profile-dir",
    $ProfileDir
  )
  if ($KeepBrowserOpen) { $extractArgs += "--keep-browser-open" }
  $extractOutput = & $Python @extractArgs
  $exitCode = $LASTEXITCODE
  if ($extractOutput) {
    $extractOutput | ForEach-Object { Write-Host $_ }
  }
  $jsonLine = @($extractOutput | Where-Object { $_ -match '^\s*\{' } | Select-Object -Last 1)
  if ($jsonLine.Count -eq 0) {
    throw "Profile extraction did not return JSON output."
  }
  $extracted = ConvertFrom-JsonRaw -Raw $jsonLine[-1]
  if ($exitCode -eq 3 -or $extracted.status -eq "LOGIN_REQUIRED") {
    Write-Host ""
    Write-Host "Login is required or the current login state is incomplete."
    Write-Host "Run: rtk powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\login.ps1"
    Write-Host "Do not send account names, passwords, SMS codes, or QR contents in chat or the terminal."
    throw "Login is required. Finish login in the browser, then rerun this script."
  }
  if ($exitCode -ne 0 -or $extracted.status -ne "OK") {
    throw "Profile extraction failed with status $($extracted.status)"
  }
  $worksN = Get-WorksNumber $extracted.worksText
  $allLinks = @($extracted.links | ForEach-Object { [string]$_ })
  $videoLinks = @($allLinks | Where-Object { $_ -match '/video/' })

  $meta = [ordered]@{
    input = $InputText
    title = $extracted.title
    url = $extracted.url
    worksText = $extracted.worksText
    worksCount = $worksN
    extractedCount = $extracted.count
    videoCount = $extracted.videoCount
    noteCount = $extracted.noteCount
    articleCount = $extracted.articleCount
    allLinksPath = $allLinksPath
    videoLinksPath = $videoLinksPath
    created = (Get-Date).ToString("o")
    rounds = $extracted.rounds
  }

  Write-LinesUtf8 $allLinksPath $allLinks
  Write-LinesUtf8 $videoLinksPath $videoLinks
  Write-TextUtf8 -Path $metaPath -Text ($meta | ConvertTo-Json -Depth 10)

  Write-Host "Page title: $($extracted.title)"
  Write-Host "Real URL: $($extracted.url)"
  Write-Host "Works text: $($extracted.worksText)"
  Write-Host "Extracted: work links $($extracted.count); video $($extracted.videoCount); note $($extracted.noteCount); article $($extracted.articleCount)"
  Write-Host "All work links: $allLinksPath"
  Write-Host "Video transcript links: $videoLinksPath"
  Write-Host "Extraction metadata: $metaPath"

  if ($null -ne $worksN -and $worksN -ne [int]$extracted.count -and -not $AllowMismatch) {
    throw "Page work count $worksN does not match extracted link count $($extracted.count). Link files were saved, but transcript generation is stopped by default. Add -AllowMismatch only if partial results are acceptable."
  }
  if ($videoLinks.Count -eq 0) {
    throw "No /video/ links were extracted, so no transcript can be generated."
  }

  if ($LinksOnly) {
    $report = @{
      input = $OriginalInputText
      resolvedInput = $InputText
      status = "LINKS_ONLY"
      title = $extracted.title
      url = $extracted.url
      worksText = $extracted.worksText
      worksCount = $worksN
      extractedCount = $extracted.count
      videoCount = $extracted.videoCount
      noteCount = $extracted.noteCount
      articleCount = $extracted.articleCount
      allLinksPath = $allLinksPath
      videoLinksPath = $videoLinksPath
      metadataPath = $metaPath
      created = (Get-Date).ToString("o")
    }
    Write-RunReport -Data $report -Path $reportPath | Out-Null
    Write-Host "Stopped because -LinksOnly was set; transcript runner was not called."
    return
  }

  $dantiaoResult = Invoke-Dantiao -LinksPath $videoLinksPath
  $report = @{
    input = $OriginalInputText
    resolvedInput = $InputText
    status = "DANTIAO_RUN"
    title = $extracted.title
    url = $extracted.url
    worksText = $extracted.worksText
    worksCount = $worksN
    extractedCount = $extracted.count
    videoCount = $extracted.videoCount
    noteCount = $extracted.noteCount
    articleCount = $extracted.articleCount
    allLinksPath = $allLinksPath
    videoLinksPath = $videoLinksPath
    metadataPath = $metaPath
    dantiao = $dantiaoResult
    created = (Get-Date).ToString("o")
  }
  Write-RunReport -Data $report -Path $reportPath | Out-Null
} finally {}
