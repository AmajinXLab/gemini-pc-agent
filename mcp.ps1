param(
    [Parameter(Mandatory=$true)][string]$Tool,
    [int]$Id = 1,
    [string]$ArgsFile = 'D:\laragon\proyekku\geminiku\mcp_args.json'
)
$ErrorActionPreference = 'Continue'
$Root = 'D:\laragon\proyekku\geminiku'
$u = (Get-Content (Join-Path $Root 'public-url.txt') -Raw).Trim()
$argObj = if (Test-Path $ArgsFile) { Get-Content $ArgsFile -Raw | ConvertFrom-Json } else { @{} }
$obj = @{ jsonrpc='2.0'; id=$Id; method='tools/call'; params=@{ name=$Tool; arguments=$argObj } }
$p = Join-Path $env:TEMP ('mcpb_' + [guid]::NewGuid().ToString('N') + '.json')
[System.IO.File]::WriteAllText($p, ($obj | ConvertTo-Json -Depth 8 -Compress))
$raw = & curl.exe -sS --max-time 90 -X POST $u -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' --data-binary ('@' + $p) 2>&1
Remove-Item $p -Force -ErrorAction SilentlyContinue
$all = ($raw -join "`n")
$line = ($all -split "`n" | Where-Object { $_ -like 'data:*' } | Select-Object -First 1)
if (-not $line) { Write-Output ('RAW: ' + $all.Substring(0, [Math]::Min(500, $all.Length))); exit 1 }
$j = (($line -replace '^data:\s*','').Trim()) | ConvertFrom-Json
if ($j.error) { Write-Output ('JSONRPC_ERROR: ' + ($j.error | ConvertTo-Json -Compress)); exit 1 }
$txt = $j.result.content[0].text
if (-not $txt) { Write-Output ('NO_TEXT: ' + ($j | ConvertTo-Json -Depth 6 -Compress)); exit 1 }
Write-Output $txt
