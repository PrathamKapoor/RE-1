param(
    [string]$Editor = 'C:/Pratham/RE-1/agent-bootstrap/state/engines/godot-4.6.3/editor/Godot_v4.6.3-stable_windows_arm64_console.exe'
)

$ErrorActionPreference = 'Stop'
$source = $PSScriptRoot
$workspace = [IO.Path]::GetFullPath((Join-Path $source '../..'))
$runtime = Join-Path $workspace 'game/.runtime/packaging'
$build = Join-Path $workspace 'build/RelayAnnex'
$evidence = Join-Path $workspace 'build/RelayAnnex-updated-evidence'
New-Item -ItemType Directory -Force $runtime,$build,$evidence | Out-Null

function Export-Variant {
    param([string]$Name, [string]$MainScene, [string]$OutputName)
    $stage = Join-Path $runtime $Name
    New-Item -ItemType Directory -Force $stage | Out-Null
    Get-ChildItem $source -Force | Where-Object { $_.Name -notin @('.godot', '.runtime') } |
        Copy-Item -Destination $stage -Recurse -Force
    $config = Join-Path $stage 'project.godot'
    $declaration = 'run/main_scene="' + $MainScene + '"'
    (Get-Content -Raw -LiteralPath $config).Replace('run/main_scene="res://annex.tscn"', $declaration) |
        Set-Content -LiteralPath $config -Encoding ascii
    $output = Join-Path $build $OutputName
    $log = Join-Path $evidence ("export-" + $Name + '.log')
    & $Editor --headless --path $stage --log-file $log --export-pack 'Windows ARM64' $output
    if ($LASTEXITCODE -ne 0) { throw "Export failed for $Name with exit code $LASTEXITCODE" }
    $hash = (Get-FileHash -LiteralPath $output -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Output "$Name $output $hash"
}

Export-Variant 'annex' 'res://annex.tscn' 'RelayAnnex.pck'
Export-Variant 'reconstruction' 'res://reconstruction_progression.tscn' 'Reconstruction.pck'
Export-Variant 'signal' 'res://progression.tscn' 'SignalStation.pck'
