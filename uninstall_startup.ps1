param(
    [string]$ShortcutName = "Remote Shutdown Desktop"
)

$ErrorActionPreference = "Stop"

$startupFolder = [Environment]::GetFolderPath("Startup")
$shortcutPath = Join-Path $startupFolder "$ShortcutName.lnk"

if (Test-Path -LiteralPath $shortcutPath) {
    Remove-Item -LiteralPath $shortcutPath
    Write-Host "Startup shortcut removed:"
    Write-Host $shortcutPath
} else {
    Write-Host "Startup shortcut was not found:"
    Write-Host $shortcutPath
}
