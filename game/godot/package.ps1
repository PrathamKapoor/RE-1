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
    if (Test-Path -LiteralPath $stage) {
        Remove-Item -LiteralPath $stage -Recurse -Force
    }
    New-Item -ItemType Directory -Force $stage | Out-Null
    Get-ChildItem $source -Force | Where-Object { $_.Name -notin @('.godot', '.runtime') } |
        Copy-Item -Destination $stage -Recurse -Force
    $config = Join-Path $stage 'project.godot'
    $declaration = 'run/main_scene="' + $MainScene + '"'
    (Get-Content -Raw -LiteralPath $config).Replace('run/main_scene="res://annex.tscn"', $declaration) |
        Set-Content -LiteralPath $config -Encoding ascii
    $output = Join-Path $build $OutputName
    $importLog = Join-Path $evidence ("import-" + $Name + '.log')
    & $Editor --headless --path $stage --log-file $importLog --import
    if ($LASTEXITCODE -ne 0 -or (Select-String -LiteralPath $importLog -Pattern '^ERROR:', 'SCRIPT ERROR:' -Quiet)) {
        throw "Import failed for $Name; see $importLog"
    }
    $log = Join-Path $evidence ("export-" + $Name + '.log')
    & $Editor --headless --path $stage --log-file $log --export-pack 'Windows ARM64' $output
    if ($LASTEXITCODE -ne 0 -or (Select-String -LiteralPath $log -Pattern '^ERROR:', 'SCRIPT ERROR:' -Quiet)) {
        throw "Export failed for $Name; see $log"
    }
    $hash = (Get-FileHash -LiteralPath $output -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Output "$Name $output $hash"
}

Export-Variant 'annex' 'res://annex.tscn' 'RelayAnnex.pck'
Export-Variant 'reconstruction' 'res://reconstruction_progression.tscn' 'Reconstruction.pck'
Export-Variant 'signal' 'res://progression.tscn' 'SignalStation.pck'
