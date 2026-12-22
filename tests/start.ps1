# Starts the app with start.ps1 as a user would, in a folder with a space, and opens its page. Then starts it again without -Repo.
param([string]$Shell = 'powershell')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$temp = Join-Path ([IO.Path]::GetTempPath()) "sim pilot $([guid]::NewGuid())"
$repo = Join-Path $temp 'my repo'
New-Item -ItemType Directory $repo | Out-Null
$env:SIM_PILOT_DATA = Join-Path $temp 'data'
$out = Join-Path $temp 'out.txt'
foreach ($more in @(" -Repo `"$repo`"", '')) {
    $app = Start-Process $Shell "-NoProfile -ExecutionPolicy Bypass -File `"$root/start.ps1`" -Port 0 -NoOpen$more" -PassThru -RedirectStandardOutput $out -RedirectStandardError "$out.err"
    try {
        $url = $null
        foreach ($i in 1..60) {
            Start-Sleep -Milliseconds 500
            $text = Get-Content -LiteralPath $out -Raw -ErrorAction SilentlyContinue
            if ($text -match 'Open:\s+(http\S+)') { $url = $Matches[1]; break }
        }
        if (-not $url) { throw "It did not start: $text $(Get-Content -LiteralPath "$out.err" -Raw)" }
        if ($text -notmatch 'my repo.out.media') { throw "Wrong repository: $text" }
        $page = Invoke-WebRequest $url -UseBasicParsing -SessionVariable session
        if ($page.Content -notmatch '<title>Sim Pilot</title>') { throw 'The page is not there.' }
        "ok$more"
    } finally {
        if ($env:OS -eq 'Windows_NT') { taskkill /PID $app.Id /T /F | Out-Null } else { pkill -P $app.Id; $app.Kill() }
        Start-Sleep 1
    }
}
