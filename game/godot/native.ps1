param(
    [Parameter(Mandatory)]
    [ValidateSet('test', 'export', 'smoke')]
    [string]$Mode,
    [string]$Editor = 'C:/Pratham/RE-1/agent-bootstrap/state/engines/godot-4.6.3/editor/Godot_v4.6.3-stable_windows_arm64_console.exe'
)

$ErrorActionPreference = 'Stop'
$source = $PSScriptRoot
$runtime = [IO.Path]::GetFullPath((Join-Path $source '../.runtime/native'))
$project = Join-Path $runtime 'project'
$build = Join-Path $runtime 'build'
$evidence = Join-Path $runtime 'evidence'
$executable = Join-Path $build 'RelayAnnex.exe'
$pack = Join-Path $build 'RelayAnnex.pck'
$priorRoaming = $env:APPDATA
$priorLocal = $env:LOCALAPPDATA
$exitCode = 1
New-Item -ItemType Directory -Force $project,$build,$evidence | Out-Null
try {
    $env:APPDATA = $runtime
    $env:LOCALAPPDATA = $runtime
    if ($Mode -in 'test','export') {
        Get-ChildItem $source -File | Where-Object Extension -In '.cfg','.gd','.godot','.tscn' |
            Copy-Item -Destination $project -Force
        Copy-Item (Join-Path $source 'checks') $project -Recurse -Force
        if (Test-Path -LiteralPath (Join-Path $source 'assets')) {
            Copy-Item (Join-Path $source 'assets') $project -Recurse -Force
        }
        $importLog = Join-Path $evidence 'import.log'
        & $Editor --headless --path $project --log-file $importLog --import
        if ($LASTEXITCODE -ne 0 -or (Select-String -LiteralPath $importLog -Pattern '^ERROR:', 'SCRIPT ERROR:' -Quiet)) {
            throw "Godot asset import failed; see $importLog"
        }
    }
    switch ($Mode) {
        test {
            $testLog = Join-Path $evidence 'headless.log'
            & $Editor --headless --path $project --log-file $testLog --script res://checks/headless.gd --fixed-fps 60 --quit-after 3600
            $exitCode = $LASTEXITCODE
            if ($exitCode -eq 0 -and (-not (Select-String -LiteralPath $testLog -SimpleMatch 'Native route failures: 0' -Quiet) -or
                    (Select-String -LiteralPath $testLog -Pattern '^ERROR:', 'SCRIPT ERROR:' -Quiet))) {
                $exitCode = 1
            }
            $characterLog = Join-Path $evidence 'character.log'
            & $Editor --headless --path $project --log-file $characterLog --script res://checks/character_controller.gd --fixed-fps 60 --quit-after 3600
            if ($LASTEXITCODE -ne 0 -or -not (Select-String -LiteralPath $characterLog -SimpleMatch 'CHAR-001 controller failures: 0' -Quiet) -or
                    (Select-String -LiteralPath $characterLog -Pattern '^ERROR:', 'SCRIPT ERROR:' -Quiet)) {
                $exitCode = 1
            }
        }
        export {
            $installed = Join-Path (Split-Path (Split-Path $Editor -Parent) -Parent) 'export_templates/templates'
            $templates = Join-Path $runtime 'Godot/export_templates/4.6.3.stable'
            New-Item -ItemType Directory -Force $templates | Out-Null
            Copy-Item "$installed/windows_release_arm64.exe","$installed/version.txt" $templates -Force
            $exportLog = Join-Path $evidence 'export.log'
            & $Editor --headless --path $project --log-file $exportLog --export-release 'Windows ARM64' $executable
            $exitCode = $LASTEXITCODE
            if ($exitCode -eq 0 -and (Select-String -LiteralPath $exportLog -Pattern '^ERROR:', 'SCRIPT ERROR:' -Quiet)) {
                $exitCode = 1
            }
            $packLog = Join-Path $evidence 'export-pack.log'
            & $Editor --headless --path $project --log-file $packLog --export-pack 'Windows ARM64' $pack
            if ($LASTEXITCODE -ne 0 -or (Select-String -LiteralPath $packLog -Pattern '^ERROR:', 'SCRIPT ERROR:' -Quiet)) {
                $exitCode = 1
            }
        }
        smoke {
            $capture = Join-Path $evidence ('smoke-' + [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss-fff'))
            New-Item -ItemType Directory $capture | Out-Null
            $arguments = @('--main-pack', '"' + $pack + '"', '--log-file', '"' + (Join-Path $capture 'native.log') + '"', '--', '--smoke', '"' + $capture + '"')
            $sha256 = (Get-FileHash -LiteralPath $Editor -Algorithm SHA256).Hash.ToLowerInvariant()
            $packSha256 = (Get-FileHash -LiteralPath $pack -Algorithm SHA256).Hash.ToLowerInvariant()
            $clock = [Diagnostics.Stopwatch]::StartNew()
            try {
                $process = Start-Process -FilePath $Editor -ArgumentList $arguments -PassThru -WindowStyle Normal -WorkingDirectory $build
            } catch {
                [ordered]@{
                    executable = $Editor
                    sha256 = $sha256
                    game_pack = $pack
                    game_pack_sha256 = $packSha256
                    arguments = $arguments -join ' '
                    exit_code = $null
                    launch_error = $_.Exception.Message
                } | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $capture 'process.json')
                Write-Output $capture
                throw
            }
            $memory = [Collections.Generic.List[long]]::new()
            $firstDrawObserved = $null
            $windowSeen = $false
            while (-not $process.HasExited) {
                if ($null -eq $firstDrawObserved -and (Test-Path (Join-Path $capture 'first-draw.txt'))) {
                    $firstDrawObserved = [Math]::Round($clock.Elapsed.TotalMilliseconds, 3)
                }
                $process.Refresh()
                try {
                    $memory.Add($process.WorkingSet64)
                    $windowSeen = $windowSeen -or $process.MainWindowHandle -ne 0
                } catch [InvalidOperationException] {
                    if (-not $process.HasExited) { throw }
                }
                if ($clock.Elapsed.TotalSeconds -gt 60) {
                    $process.Kill()
                    throw 'Rendered native route exceeded 60 seconds.'
                }
                $null = $process.WaitForExit(50)
            }
            $process.WaitForExit()
            $exitCode = $process.ExitCode
            $nz = @($memory | Where-Object { $_ -gt 0 })
            $statistics = $nz | Measure-Object -Average -Maximum
            $report = [ordered]@{
                executable = $Editor
                sha256 = $sha256
                game_pack = $pack
                game_pack_sha256 = $packSha256
                native_window_observed = $windowSeen
                arguments = $arguments -join ' '
                exit_code = $exitCode
                launch_to_first_draw_marker_observed_ms = $firstDrawObserved
                launch_to_exit_ms = [Math]::Round($clock.Elapsed.TotalMilliseconds, 3)
                working_set_samples = $nz.Count
                working_set_mean_bytes = [long]$statistics.Average
                working_set_peak_sample_bytes = [long]$statistics.Maximum
            }
            $report | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $capture 'process.json')
            if (Test-Path (Join-Path $capture 'native.log')) { Get-Content (Join-Path $capture 'native.log') }
            Write-Output $capture
            if ($exitCode -eq 0 -and -not (Test-Path (Join-Path $capture 'route.json'))) { $exitCode = 1 }
        }
    }
} finally {
    $env:APPDATA = $priorRoaming
    $env:LOCALAPPDATA = $priorLocal
}
exit $exitCode


