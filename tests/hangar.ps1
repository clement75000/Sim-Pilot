# Checks a built Hangar zip as Windows would run it: every program in it signed, and the app starting the way
# hangar.json says. Needs SIM_PILOT_SKILL. CI runs it after packaging/build.py.
param([Parameter(Mandatory)][string]$Zip)
$ErrorActionPreference = 'Stop'
$temp = Join-Path ([IO.Path]::GetTempPath()) "sim pilot hangar $([guid]::NewGuid())"
Expand-Archive -LiteralPath $Zip -DestinationPath $temp

# Smart App Control runs signed programs: Python's are, and there must be no other.
$programs = @(Get-ChildItem -LiteralPath $temp -Recurse -File | Where-Object { $_.Extension -in '.exe', '.dll', '.pyd' })
if ($programs.Count -lt 5) { throw "Only $($programs.Count) programs: is Python there?" }
foreach ($p in $programs) {
    $s = Get-AuthenticodeSignature -LiteralPath $p.FullName
    if ($s.Status -ne 'Valid') { throw "$($p.Name) is not signed ($($s.Status)): Smart App Control would block it." }
}
"signed: $($programs.Count) programs"

$run = (Get-Content -LiteralPath (Join-Path $temp 'hangar.json') -Raw | ConvertFrom-Json).run
$env:SIM_PILOT_DATA = Join-Path $temp 'data'
$env:PYTHONUNBUFFERED = '1'
$arguments = $run.args | ForEach-Object { '"' + $_.Replace('{port}', "$($run.port)") + '"' }
$out = Join-Path $temp 'out.txt'
$app = Start-Process (Join-Path $temp $run.command) $arguments -WorkingDirectory (Join-Path $temp $run.cwd) -PassThru -RedirectStandardOutput $out -RedirectStandardError "$out.err"
try {
    $url = $null
    foreach ($i in 1..60) {
        Start-Sleep -Milliseconds 500
        $line = Get-Content -LiteralPath $out -ErrorAction SilentlyContinue | Where-Object { $_ -match $run.ready.output } | Select-Object -First 1
        if ($line -match $run.ready.output) { $url = $Matches[1]; break }
    }
    if (-not $url) { throw "The app did not start: $(Get-Content -LiteralPath "$out.err" -Raw)" }
    Invoke-WebRequest $url -UseBasicParsing -SessionVariable session | Out-Null
    # What Hangar reads to pair a device.
    $view = (Invoke-WebRequest "$($url -replace '\?.*', '')api/lan" -UseBasicParsing -WebSession $session).Content | ConvertFrom-Json
    if ($null -eq $view.on -or $null -eq $view.devices) { throw "No pairing: $($view | ConvertTo-Json)" }
    # The first start: the app asks for the flights folder itself.
    $origin = ([uri]$url).GetLeftPart('Authority')
    $flights = Join-Path $temp 'my flights'
    $chosen = (Invoke-WebRequest "$origin/api/folder" -Method Put -Headers @{ Origin = $origin } -Body (@{ path = $flights } | ConvertTo-Json) -ContentType 'application/json' -UseBasicParsing -WebSession $session).Content | ConvertFrom-Json
    if ($chosen.folder -ne (Join-Path $flights 'out\media')) { throw "Wrong flights folder: $($chosen.folder)" }
    'started: the page opens and devices can be paired'
} finally {
    Stop-Process -Id $app.Id -ErrorAction SilentlyContinue
    Start-Sleep 1
    Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
}
