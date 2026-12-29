$ErrorActionPreference = 'Stop'
$launcher = Join-Path $PSScriptRoot 'launcher.py'
$projectPython = Join-Path $PSScriptRoot '.venv-restored\Scripts\python.exe'
if (Test-Path -LiteralPath $projectPython) {
    & $projectPython $launcher start
} else {
    $python = Get-Command py -ErrorAction SilentlyContinue
    if ($python) {
        & py -3.12 $launcher start
    } else {
        $python = Get-Command python -ErrorAction SilentlyContinue
        if ($python) {
            & python $launcher start
        } else {
            $runtimePython = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
            if (-not (Test-Path -LiteralPath $runtimePython)) { throw 'Python 3.12 is required. Install it or restore the Jarvis Python runtime.' }
            & $runtimePython $launcher start
        }
    }
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }