$ErrorActionPreference = 'Continue'
$Root = 'D:\laragon\proyekku\geminiku'
$u = (Get-Content (Join-Path $Root 'public-url.txt') -Raw).Trim()

function Invoke-Mcp($obj, $sid) {
    $p = Join-Path $env:TEMP ("mcpbody_" + [guid]::NewGuid().ToString('N') + '.json')
    [System.IO.File]::WriteAllText($p, ($obj | ConvertTo-Json -Depth 6 -Compress))
    $curlArgs = @('-sS','-i','--max-time','25','-X','POST',$u,
        '-H','Content-Type: application/json',
        '-H','Accept: application/json, text/event-stream',
        '--data-binary', ('@' + $p))
    if ($sid) { $curlArgs += @('-H', ('mcp-session-id: ' + $sid)) }
    $out = & curl.exe @curlArgs 2>&1
    Remove-Item $p -Force -ErrorAction SilentlyContinue
    return ($out -join "`n")
}

function Get-McpJson($raw) {
    $line = ($raw -split "`n" | Where-Object { $_ -like 'data:*' } | Select-Object -First 1)
    if ($line) { return ((($line -replace '^data:\s*','').Trim()) | ConvertFrom-Json) }
    return ($raw | ConvertFrom-Json)
}

function Shorten($t, $n) { if ($t -and $t.Length -gt $n) { return $t.Substring(0,$n) } return $t }

# --- 1) initialize ---
$raw = Invoke-Mcp @{ jsonrpc='2.0'; id=1; method='initialize'; params=@{
    protocolVersion='2025-06-18'; capabilities=@{};
    clientInfo=@{ name='selftest'; version='1.0' } } } $null
$sid = [regex]::Match($raw, '(?i)mcp-session-id:\s*(\S+)').Groups[1].Value
$init = Get-McpJson $raw
Write-Output ("[1] SERVER: " + $init.result.serverInfo.name + " proto=" + $init.result.protocolVersion +
    "  sid=" + $(if ($sid) { $sid.Substring(0,8) + '...' } else { '(none)' }))

# --- 2) tools/list ---
$raw2 = Invoke-Mcp @{ jsonrpc='2.0'; id=2; method='tools/list'; params=@{} } $sid
$tl = Get-McpJson $raw2
$tools = $tl.result.tools
Write-Output ("[2] TOOLS COUNT: " + $tools.Count)
Write-Output ("    SAMPLE: " + (($tools | Select-Object -First 14 | ForEach-Object { $_.name }) -join ', '))

# --- 3) tools/call get_system_info ---
$raw3 = Invoke-Mcp @{ jsonrpc='2.0'; id=3; method='tools/call'; params=@{
    name='get_system_info'; arguments=@{} } } $sid
$tc = Get-McpJson $raw3
Write-Output ("[3] GET_SYSTEM_INFO: " + (Shorten ($tc.result.content[0].text -replace "`r?`n", ' | ') 260))

# --- 4) tools/call list_directory (folder yang disetujui) ---
$raw4 = Invoke-Mcp @{ jsonrpc='2.0'; id=4; method='tools/call'; params=@{
    name='list_directory'; arguments=@{ path='D:\laragon\proyekku' } } } $sid
$ld = Get-McpJson $raw4
Write-Output ("[4] LIST_DIRECTORY D:\laragon\proyekku: " + (Shorten ($ld.result.content[0].text -replace "`r?`n", ' | ') 260))

# --- 5) tools/call run_command (shell) ---
$raw5 = Invoke-Mcp @{ jsonrpc='2.0'; id=5; method='tools/call'; params=@{
    name='run_command'; arguments=@{ command='echo MCP-SELFTEST-OK' } } } $sid
$rc = Get-McpJson $raw5
Write-Output ("[5] RUN_COMMAND: " + (Shorten ($rc.result.content[0].text -replace "`r?`n", ' | ') 220))
Write-Output 'SELFTEST_DONE'
