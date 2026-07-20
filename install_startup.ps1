param(
    [string]$ShortcutName = "Remote Shutdown Desktop"
)

$ErrorActionPreference = "Stop"

$appDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$mainPy = Join-Path $appDir "main.py"

if (-not (Test-Path -LiteralPath $mainPy)) {
    throw "Could not find main.py at $mainPy"
}

$pythonCommand = Get-Command pythonw.exe -ErrorAction SilentlyContinue
if (-not $pythonCommand) {
    $pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
}
if (-not $pythonCommand) {
    $pythonCommand = Get-Command py.exe -ErrorAction SilentlyContinue
}
if (-not $pythonCommand) {
    throw "Could not find pythonw.exe, python.exe, or py.exe on PATH."
}

$targetPath = $pythonCommand.Source
$arguments = "`"$mainPy`" --startup"

if ([System.IO.Path]::GetFileName($targetPath).Equals("py.exe", [System.StringComparison]::OrdinalIgnoreCase)) {
    $arguments = "-3 `"$mainPy`" --startup"
}

$startupFolder = [Environment]::GetFolderPath("Startup")
$shortcutPath = Join-Path $startupFolder "$ShortcutName.lnk"

$wscript = New-Object -ComObject WScript.Shell
$shortcut = $wscript.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $targetPath
$shortcut.Arguments = $arguments
$shortcut.WorkingDirectory = $appDir
$shortcut.Description = "Start Remote Shutdown Desktop when Windows signs in."
$shortcut.IconLocation = "$targetPath,0"
$shortcut.Save()

Write-Host "Startup shortcut created:"
Write-Host $shortcutPath
Write-Host "Target:"
Write-Host "$targetPath $arguments"
