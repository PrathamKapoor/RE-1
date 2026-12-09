param(
    [Parameter(Mandatory)]
    [ValidateSet('test', 'render')]
    [string]$Mode,
    [string]$Fixture = 'C:/Pratham/RE-1/agent-bootstrap/runs/recon_visual',
    [string]$Editor = 'C:/Pratham/RE-1/agent-bootstrap/state/engines/godot-4.6.3/editor/Godot_v4.6.3-stable_windows_arm64_console.exe'
)

$ErrorActionPreference = 'Stop'
$workspace = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$id = [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss-fff') + "-$PID"
$evidence = Join-Path $workspace "runs/UNIFY-001/$Mode-$id"
$userData = Join-Path $evidence 'user'
New-Item -ItemType Directory -Force $evidence,$userData | Out-Null
$priorRoaming = $env:APPDATA
$priorLocal = $env:LOCALAPPDATA
$results = [Collections.Generic.List[object]]::new()
$editorHash = (Get-FileHash -LiteralPath $Editor -Algorithm SHA256).Hash.ToLowerInvariant()

function Invoke-RoutePhase {
    param([string]$Phase, [string[]]$Flags, [string[]]$UserFlags)
    $log = Join-Path $evidence "$Phase.log"
    $arguments = $Flags + @('--path', $PSScriptRoot, '--log-file', $log,
        '--script', 'res://checks/reconstruction_progression_route.gd', '--quit-after', '2400',
        '--', '--automated', '--evidence', $evidence, '--reconstruction', $Fixture) + $UserFlags
    $elapsed = [Diagnostics.Stopwatch]::StartNew()
    $transcript = Join-Path $evidence "$Phase.console.log"
    & $Editor @arguments | Tee-Object -FilePath $transcript
    $nativeExit = $LASTEXITCODE
    $complete = (Test-Path -LiteralPath $log) -and
        (Select-String -LiteralPath $log -SimpleMatch "UNIFY-001 $Phase failures: 0" -Quiet) -and
        -not (Select-String -LiteralPath $log -Pattern 'SCRIPT ERROR|Failed to load script' -Quiet) -and
        (Test-Path -LiteralPath (Join-Path $evidence "$Phase.json"))
    $results.Add([ordered]@{
        phase = $Phase
        executable = $Editor
        sha256 = $editorHash
        arguments = $arguments
        exit_code = $nativeExit
        completion_marker_seen = $complete
        duration_ms = [Math]::Round($elapsed.Elapsed.TotalMilliseconds, 3)
        log = $log
        console_log = $transcript
    })
}

try {
    $env:APPDATA = $userData
    $env:LOCALAPPDATA = $userData
    $routeFlags = if ($Mode -eq 'render') { @('--resolution', '1280x720') } else { @('--headless', '--fixed-fps', '60') }
    Invoke-RoutePhase -Phase 'route' -Flags $routeFlags -UserFlags @()
    Invoke-RoutePhase -Phase 'restart' -Flags @('--headless', '--fixed-fps', '60') -UserFlags @('--read-restart')
} finally {
    $env:APPDATA = $priorRoaming
    $env:LOCALAPPDATA = $priorLocal
    ConvertTo-Json -InputObject ($results.ToArray()) -Depth 6 |
        Set-Content -Encoding utf8 (Join-Path $evidence 'processes.json')
    Write-Output "Evidence directory: $evidence"
}
if ($results.Count -ne 2 -or ($results | Where-Object { $_.exit_code -ne 0 -or -not $_.completion_marker_seen })) {
    exit 1
}
exit 0
