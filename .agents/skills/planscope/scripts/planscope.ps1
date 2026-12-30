# No network access except for explicit setup. Preserve caller cwd and stdin.
$ErrorActionPreference = 'Stop'
$cache = Join-Path $env:LOCALAPPDATA 'Planscope/runtime312'
$cached = Join-Path $cache 'dist/tools/python.exe'
if ($args.Count -eq 1 -and $args[0] -eq 'setup') {
    if (!(Test-Path -LiteralPath $cached)) {
        $stage = New-Item -Type Directory -Path (Join-Path $cache ([guid]::NewGuid())) -Force
        try {
            $zip = Join-Path $stage.FullName 'python.zip'
            Invoke-WebRequest 'https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg' -OutFile $zip
            if ((Get-FileHash $zip).Hash -ne '0EB85C2DFCCCCF1B17352DE4C397F69194035B7D37149EACC16F1147D93DE3B8') { throw 'Runtime digest mismatch' }
            Expand-Archive $zip (Join-Path $stage.FullName 'dist')
            [IO.Directory]::Move((Join-Path $stage.FullName 'dist'), (Join-Path $cache 'dist'))
        } finally { Remove-Item -LiteralPath $stage.FullName -Recurse -Force }
    }
    & $cached --version
    exit $LASTEXITCODE
}
foreach ($name in @($env:PLANSCOPE_PYTHON, $cached, 'python3', 'python', 'py')) {
    if (!$name) { continue }
    $cmd = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (!$cmd -or $cmd.Source -like '*WindowsApps*') { continue }
    & $cmd.Source -B -X utf8 (Join-Path $PSScriptRoot 'plan.py') @args
    exit $LASTEXITCODE
}
throw 'Set PLANSCOPE_PYTHON or run planscope.ps1 setup once (Windows x64).'
