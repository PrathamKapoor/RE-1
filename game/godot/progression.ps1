param(
    [Parameter(Mandatory)]
    [ValidateSet('test', 'render', 'play')]
    [string]$Mode,
    [string]$Editor = 'C:/Pratham/RE-1/agent-bootstrap/state/engines/godot-4.6.3/editor/Godot_v4.6.3-stable_windows_arm64_console.exe'
)

$ErrorActionPreference = 'Stop'
$workspace = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$runId = [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss-fff') + "-$PID"
$evidence = Join-Path $workspace "runs/PROG-001/$Mode-$runId"
$isolatedUser = Join-Path $evidence 'user'
if ($Mode -eq 'play') {
    $isolatedUser = Join-Path $workspace 'game/.runtime/progression-play'
}
New-Item -ItemType Directory -Force $evidence,$isolatedUser | Out-Null

$priorRoaming = $env:APPDATA
$priorLocal = $env:LOCALAPPDATA
$results = [Collections.Generic.List[object]]::new()

function Invoke-ProgressionGodot {
    param([string]$Name, [string[]]$Flags, [string]$Marker)
    $log = Join-Path $evidence "$Name.log"
    $godotArguments = @('--path', $PSScriptRoot, '--log-file', $log) + $Flags
    $elapsed = [Diagnostics.Stopwatch]::StartNew()
    & $Editor @godotArguments
    $nativeExit = $LASTEXITCODE
    $markerSeen = -not $Marker -or ((Test-Path -LiteralPath $log) -and
        (Select-String -LiteralPath $log -SimpleMatch $Marker -Quiet))
    $results.Add([ordered]@{
        name = $Name
        executable = $Editor
        arguments = $godotArguments
        exit_code = $nativeExit
        completion_marker_seen = $markerSeen
        duration_ms = [Math]::Round($elapsed.Elapsed.TotalMilliseconds, 3)
        log = $log
    })
}

try {
    $env:APPDATA = $isolatedUser
    $env:LOCALAPPDATA = $isolatedUser
    $stateFlags = @('--headless', '--script', 'res://checks/progression_state_test.gd', '--quit-after', '400')
    $routeFlags = @('--script', 'res://checks/progression_route.gd', '--quit-after', '2400',
        '--', '--automated', '--evidence', $evidence)
    switch ($Mode) {
        test {
            Invoke-ProgressionGodot 'state' $stateFlags 'PROG-001 state failures: 0'
            Invoke-ProgressionGodot 'restart' ($stateFlags + @('--', '--read-restart')) 'PROG-001 state failures: 0'
            $env:APPDATA = Join-Path $evidence 'route-user'
            $env:LOCALAPPDATA = $env:APPDATA
            Invoke-ProgressionGodot 'headless-route' (@('--headless', '--fixed-fps', '60') + $routeFlags) 'PROG-001 route failures: 0'
        }
        render {
            Invoke-ProgressionGodot 'rendered-route' (@('--resolution', '1280x720') + $routeFlags) 'PROG-001 route failures: 0'
        }
        play {
            Invoke-ProgressionGodot 'play' @('--resolution', '1280x720', 'res://progression.tscn')
        }
    }
} finally {
    $env:APPDATA = $priorRoaming
    $env:LOCALAPPDATA = $priorLocal
    ConvertTo-Json -InputObject ($results.ToArray()) -Depth 6 |
        Set-Content -Encoding utf8 (Join-Path $evidence 'processes.json')
    Write-Output "Evidence directory: $evidence"
}
if ($results.Count -eq 0 -or ($results | Where-Object { $_.exit_code -ne 0 -or -not $_.completion_marker_seen })) {
    exit 1
}
exit 0
