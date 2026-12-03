# =============================================================================
#  Gemini PC Agent - 1-Line Windows Installer / Updater
#
#  Run directly from PowerShell:
#      irm https://raw.githubusercontent.com/AmajinXLab/gemini-pc-agent/main/install.ps1 | iex
#
#  Optional env vars:
#      $env:GPA_DIR    = "C:\Tools\gemini-pc-agent"  (default: $HOME\Gemini-PC-Agent)
#      $env:GPA_BRANCH = "main"                      (default: main)
# =============================================================================

$ErrorActionPreference = "Stop"

$RepoOwner = "AmajinXLab"
$RepoName  = "gemini-pc-agent"
$Branch    = if ($env:GPA_BRANCH) { $env:GPA_BRANCH } else { "main" }
$TargetDir = if ($env:GPA_DIR) { $env:GPA_DIR } else { Join-Path $HOME "Gemini-PC-Agent" }
$RepoUrl   = "https://github.com/$RepoOwner/$RepoName.git"
$ZipUrl    = "https://github.com/$RepoOwner/$RepoName/archive/refs/heads/$Branch.zip"

Write-Output "=== Gemini PC Agent Installer (Windows) ==="
Write-Output "Target directory: $TargetDir (branch: $Branch)"

$gitCmd = Get-Command git -ErrorAction SilentlyContinue

if (Test-Path (Join-Path $TargetDir ".git")) {
    if ($gitCmd) {
        Write-Output "[1/2] Existing git repository found — pulling latest changes..."
        & $gitCmd.Source -C $TargetDir pull --ff-only origin $Branch
    } else {
        Write-Output "[1/2] Existing directory found (git not installed — keeping existing files)."
    }
} elseif ($gitCmd) {
    Write-Output "[1/2] Cloning repository via git..."
    $parent = Split-Path -Parent $TargetDir
    if ($parent -and (-not (Test-Path $parent))) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    & $gitCmd.Source clone --depth 1 --branch $Branch $RepoUrl $TargetDir
} else {
    Write-Output "[1/2] Git not found — downloading archive from GitHub..."
    $tmpRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("gpa_install_" + [System.Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force -Path $tmpRoot | Out-Null
    $zipFile = Join-Path $tmpRoot "repo.zip"
    try {
        Invoke-WebRequest -Uri $ZipUrl -OutFile $zipFile -UseBasicParsing
        Expand-Archive -Path $zipFile -DestinationPath $tmpRoot -Force
        $extracted = Get-ChildItem -Path $tmpRoot -Directory | Select-Object -First 1
        if (-not $extracted) { throw "Failed to extract archive." }
        if (Test-Path $TargetDir) {
            Copy-Item -Path (Join-Path $extracted.FullName "*") -Destination $TargetDir -Recurse -Force
        } else {
            $parent = Split-Path -Parent $TargetDir
            if ($parent -and (-not (Test-Path $parent))) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
            Move-Item -Path $extracted.FullName -Destination $TargetDir
        }
    } finally {
        Remove-Item -Path $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}

Write-Output "[2/2] Running setup.ps1..."
$setupScript = Join-Path $TargetDir "setup.ps1"
if (-not (Test-Path $setupScript)) {
    throw "setup.ps1 not found in $TargetDir"
}
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $setupScript
