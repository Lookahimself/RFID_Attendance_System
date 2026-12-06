# OPTIONAL. Builds App\RFIDAttendance\RFIDAttendance.exe from the source code.
# Close the application before building.
# The result is not digitally signed: Windows "Smart App Control" blocks it when
# that feature is on. Do not turn the protection off for this; start the system
# with the launcher files in the project folder instead.
$ErrorActionPreference = 'Stop'
$app = $PSScriptRoot
$root = Split-Path $app -Parent
$python = Join-Path $root '.venv\Scripts\python.exe'
$work = Join-Path $env:TEMP 'rfid_attendance_build'
New-Item -ItemType Directory -Force $work | Out-Null
$icon = Join-Path $work 'app.ico'

& $python (Join-Path $app 'tools\make_icon.py') $icon
if ($LASTEXITCODE -ne 0) { throw 'icon failed' }

& $python -m PyInstaller --noconfirm --clean --windowed --name RFIDAttendance `
    --icon $icon --paths $app --distpath (Join-Path $root 'App') `
    --workpath $work --specpath $work --log-level WARN `
    --exclude-module tkinter --exclude-module pytest `
    (Join-Path $app 'main.py')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }

$exe = Join-Path $root 'App\RFIDAttendance\RFIDAttendance.exe'
try {
    $test = Start-Process $exe -ArgumentList '--self-test' -Wait -PassThru
} catch {
    Write-Warning "Built, but Windows refused to run it: $($_.Exception.Message)"
    exit 2
}
if ($test.ExitCode -ne 0) { throw "the built program failed its self test ($($test.ExitCode))" }
Write-Host "Built and checked: $exe"
