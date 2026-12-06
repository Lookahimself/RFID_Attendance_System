# Creates the double-click shortcuts in the project folder. Run again if the
# project folder is moved.
$ErrorActionPreference = 'Stop'
$app = $PSScriptRoot
$root = Split-Path $app -Parent
$pythonw = Join-Path $root '.venv\Scripts\pythonw.exe'
$main = Join-Path $app 'main.py'
$icon = Join-Path $app 'app.ico'

& (Join-Path $root '.venv\Scripts\python.exe') (Join-Path $app 'tools\make_icon.py') $icon
if ($LASTEXITCODE -ne 0) { throw 'icon failed' }

$shell = New-Object -ComObject WScript.Shell
function New-Launcher($name, $script, $extra) {
    # WScript.Shell cannot save a non-ANSI file name directly, so save then rename.
    $temporary = Join-Path $root '_launcher.lnk'
    $link = $shell.CreateShortcut($temporary)
    $link.TargetPath = $pythonw
    $link.Arguments = "`"$script`" $extra".Trim()
    $link.WorkingDirectory = $app
    $link.IconLocation = $icon
    $link.Save()
    Move-Item -Force $temporary (Join-Path $root "$name.lnk")
}

# The Arabic names are built from code points so this file stays plain ASCII.
function ArabicName([int[]]$codes) { -join ($codes | ForEach-Object { [char]$_ }) }
$run  = ArabicName 0x062A,0x0634,0x063A,0x064A,0x0644,0x20,0x0627,0x0644,0x0646,0x0638,0x0627,0x0645
$demo = ArabicName 0x062A,0x0634,0x063A,0x064A,0x0644,0x20,0x062A,0x062C,0x0631,0x064A,0x0628,0x064A
$check = ArabicName 0x0641,0x062D,0x0635,0x20,0x0627,0x0644,0x0642,0x0637,0x0639
New-Launcher $run $main ''
New-Launcher $demo $main '--demo'
New-Launcher $check (Join-Path $app 'tools\bringup.py') ''
Write-Host 'Launchers created.'
