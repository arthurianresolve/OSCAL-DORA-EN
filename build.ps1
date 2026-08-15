[CmdletBinding()]
param(
    [switch]$Check,
    [switch]$Offline
)

$ErrorActionPreference = 'Stop'
$arguments = @('tools/build.py')
if ($Check) {
    $arguments += '--check'
}
if ($Offline) {
    $arguments += '--offline'
}

& python @arguments
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
