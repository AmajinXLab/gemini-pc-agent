param(
    [Parameter(Mandatory = $true)][ValidateSet("Start", "Stop", "Status")][string]$Action
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Desktop = [Environment]::GetFolderPath("Desktop")
$StartMenu = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs"

$shell = New-Object -ComObject WScript.Shell

function New-Shortcut {
    param($Path, $Target, $Icon, $Desc, $WorkDir)
    $sc = $shell.CreateShortcut($Path)
    $sc.TargetPath = $Target
    $sc.WorkingDirectory = $WorkDir
    $sc.Description = $Desc
    $sc.IconLocation = $Icon
    $sc.WindowStyle = 1
    $sc.Save()
    Write-Output "created: $Path"
}

$icons = @{
    Start  = "$Root\Gemini Agent - Start.cmd,0"
    Stop   = "$Root\Gemini Agent - Stop.cmd,0"
    Status = "$Root\Gemini Agent - Status.cmd,0"
}

$targets = @{
    Start  = "$Root\Gemini Agent - Start.cmd"
    Stop   = "$Root\Gemini Agent - Stop.cmd"
    Status = "$Root\Gemini Agent - Status.cmd"
}

$descs = @{
    Start  = "Start Gemini Web PC Agent (MCP server + Tailscale Funnel, permanent URL). Copies the MCP URL to the clipboard."
    Stop   = "Stop Gemini Web PC Agent (MCP server + watchdog + tunnel)."
    Status = "Check Gemini Web PC Agent status and health."
}

New-Shortcut -Path (Join-Path $Desktop "Gemini Agent - $Action.lnk") `
             -Target $targets[$Action] -Icon $icons[$Action] -Desc $descs[$Action] -WorkDir $Root

New-Shortcut -Path (Join-Path $StartMenu "Gemini Agent - $Action.lnk") `
             -Target $targets[$Action] -Icon $icons[$Action] -Desc $descs[$Action] -WorkDir $Root

Write-Output "===SUMMARY==="
Write-Output "Desktop: $Desktop"
Write-Output "StartMenu: $StartMenu"
Write-Output "Created: Gemini Agent - $Action.lnk (Desktop + Start Menu)"
Write-Output "============="
