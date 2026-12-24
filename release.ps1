$ErrorActionPreference = 'Stop'
$scriptPath = Join-Path $PSScriptRoot 'packaging/publish.py'
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 $scriptPath @args
} elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
    & python3 $scriptPath @args
} else {
    & python $scriptPath @args
}
exit $LASTEXITCODE
