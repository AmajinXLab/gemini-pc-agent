$ErrorActionPreference = 'Continue'
$Root = 'D:\laragon\proyekku\geminiku'
$u = (Get-Content (Join-Path $Root 'public-url.txt') -Raw).Trim()
function Invoke-Tool($tool, $argsJson, $id) {
    $p = Join-Path $env:TEMP ('mcpb_' + [guid]::NewGuid().ToString('N') + '.json')
    $obj = @{ jsonrpc='2.0'; id=$id; method='tools/call'; params=@{ name=$tool; arguments=($argsJson | ConvertFrom-Json) } }
    [System.IO.File]::WriteAllText($p, ($obj | ConvertTo-Json -Depth 8 -Compress))
    $raw = & curl.exe -sS --max-time 90 -X POST $u -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' --data-binary ('@' + $p) 2>&1
    Remove-Item $p -Force -ErrorAction SilentlyContinue
    $all = ($raw -join "`n")
    $line = ($all -split "`n" | Where-Object { $_ -like 'data:*' } | Select-Object -First 1)
    if (-not $line) { return ('RAW: ' + $all.Substring(0, [Math]::Min(300, $all.Length))) }
    $j = (($line -replace '^data:\s*','').Trim()) | ConvertFrom-Json
    if ($j.error) { return ('JSONRPC_ERROR: ' + ($j.error | ConvertTo-Json -Compress)) }
    $t = $j.result.content[0].text
    if (-not $t) { return 'NO_TEXT' }
    return $t
}
$ErrorActionPreference = 'Continue'
$Root = 'D:\laragon\proyekku\geminiku'
$u = (Get-Content (Join-Path $Root 'public-url.txt') -Raw).Trim()
function Invoke-Tool($tool, $argsJson, $id) {
    $p = Join-Path $env:TEMP ('mcpb_' + [guid]::NewGuid().ToString('N') + '.json')
    $obj = @{ jsonrpc='2.0'; id=$id; method='tools/call'; params=@{ name=$tool; arguments=($argsJson | ConvertFrom-Json) } }
    [System.IO.File]::WriteAllText($p, ($obj | ConvertTo-Json -Depth 8 -Compress))
    $raw = & curl.exe -sS --max-time 90 -X POST $u -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' --data-binary ('@' + $p) 2>&1
    Remove-Item $p -Force -ErrorAction SilentlyContinue
    $all = ($raw -join "`n")
    $line = ($all -split "`n" | Where-Object { $_ -like 'data:*' } | Select-Object -First 1)
    if (-not $line) { return ('RAW: ' + $all.Substring(0, [Math]::Min(300, $all.Length))) }
    $j = (($line -replace '^data:\s*','').Trim()) | ConvertFrom-Json
    if ($j.error) { return ('JSONRPC_ERROR: ' + ($j.error | ConvertTo-Json -Compress)) }
    $t = $j.result.content[0].text
    if (-not $t) { return 'NO_TEXT' }
    return $t
}
Write-Output '[1] focus Edge'
Write-Output ('    ' + (Invoke-Tool 'focus_window' '{"title_filter": "Pribadi"}' 500))
Start-Sleep -Milliseconds 500
Write-Output '[2] open gear menu'
Write-Output ('    ' + (Invoke-Tool 'click_element' '{"name": "Setelan", "window_title": "Pribadi", "control_type": "Button"}' 501))
Start-Sleep -Seconds 2
Write-Output '[3] scroll UP inside menu'
Write-Output ('    ' + (Invoke-Tool 'mouse_scroll' '{"clicks": 5, "x": 460, "y": 600}' 502))
Start-Sleep -Milliseconds 800
Write-Output '[4] inspect menu after scroll'
(Invoke-Tool 'inspect_ui' '{"window_title": "Pribadi", "max_elements": 250}' 503) | Out-File (Join-Path $Root 'uia_scroll.txt') -Encoding utf8
Write-Output 'SCROLL_TEST_DONE'
