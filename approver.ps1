$ErrorActionPreference = 'Continue'
$Root = 'D:\laragon\proyekku\geminiku'
$adm = (Get-Content (Join-Path $Root 'admin-token.txt') -Raw).Trim()
$hdr = @{ Authorization = "Bearer $adm" }
$okTools = @('click_element','type_text','mouse_click','mouse_move','press_key','run_command','open_application','focus_window','take_screenshot')
$deadline = (Get-Date).AddSeconds(1800)
$seen = @{}
Write-Output "AUTO_APPROVER_STARTED"
while ((Get-Date) -lt $deadline) {
    try {
        $r = Invoke-RestMethod -Uri 'http://127.0.0.1:8768/api/approvals' -Headers $hdr -TimeoutSec 3
        foreach ($it in $r.items) {
            if ($it.status -eq 'pending' -and -not $seen.ContainsKey($it.id)) {
                $seen[$it.id] = $true
                if ($okTools -contains $it.tool) {
                    try {
                        $body = '{"decision":"approve"}'
                        $resp = Invoke-RestMethod -Uri ("http://127.0.0.1:8768/api/approvals/" + $it.id) -Method POST -Headers $hdr -ContentType 'application/json' -Body $body -TimeoutSec 3
                        Write-Output ("APPROVED " + $it.id + " tool=" + $it.tool)
                    } catch { Write-Output ("APPROVE_FAIL " + $it.id + " : " + $_.Exception.Message) }
                } else {
                    Write-Output ("SEEN_OTHER " + $it.id + " tool=" + $it.tool + " status=" + $it.status)
                }
            }
        }
    } catch { }
    Start-Sleep -Milliseconds 400
}
Write-Output 'AUTO_APPROVER_DONE'
