# One-click setup on a new computer: Python environment, libraries, shortcuts,
# and a start-up check. Started by "تثبيت.bat" in the project folder.
# Needs Python 3.14 from python.org and an internet connection the first time.
# -Test: no message boxes, no desktop shortcuts, no browser (for automated checks).
param([switch]$Test)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms

$app = $PSScriptRoot
$root = Split-Path $app -Parent
$venv = Join-Path $root '.venv'
$python = Join-Path $venv 'Scripts\python.exe'
$title = 'تثبيت نظام الحضور الذكي'

function Show-Message($text, $icon) {
    if ($Test) { return }
    $options = [System.Windows.Forms.MessageBoxOptions]'RtlReading, RightAlign'
    [System.Windows.Forms.MessageBox]::Show($text, $title, 'OK', $icon, 'Button1', $options) | Out-Null
}

function Step($number, $text) { Write-Host "[$number/5] $text" -ForegroundColor Cyan }

function Stop-Setup($text) {
    Write-Host $text -ForegroundColor Red
    Show-Message $text 'Error'
    exit 1
}

function Test-Python314($command) {
    # True when the command runs Python 3.14. A missing command or the
    # Microsoft Store placeholder simply fails the check.
    $exe = $command[0]
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { return $false }
    $arguments = @($command | Select-Object -Skip 1) + @('-c', 'import sys; print(sys.version_info[:2] == (3, 14))')
    try { $answer = & $exe @arguments 2>$null } catch { return $false }
    return ($LASTEXITCODE -eq 0 -and "$answer".Trim() -eq 'True')
}

function Find-Python314 {
    # The launcher, then python on PATH, then the folders the python.org installer uses.
    $candidates = @(, @('py', '-3.14')) + @(, @('python')) +
        @(, @("$env:LOCALAPPDATA\Programs\Python\Python314\python.exe")) +
        @(, @("$env:ProgramFiles\Python314\python.exe"))
    foreach ($candidate in $candidates) {
        if (Test-Python314 $candidate) { return , $candidate }
    }
    return $null
}

# 1. Python 3.14 (the libraries are pinned to versions tested with it; python.org's
#    main download button may offer a newer version, so 3.14 is installed on request).
Step 1 'البحث عن Python 3.14'
$base = Find-Python314
if (-not $base -and -not $Test) {
    $question = "Python 3.14 غير مثبت على هذا الجهاز، والبرنامج يحتاجه.`n`n" +
        "هل تريد تثبيته الآن؟ يُحمَّل من مؤسسة Python الرسمية عبر winget (حوالي 30 ميغا)."
    $options = [System.Windows.Forms.MessageBoxOptions]'RtlReading, RightAlign'
    $answer = [System.Windows.Forms.MessageBox]::Show($question, $title, 'YesNo', 'Question', 'Button1', $options)
    if ($answer -eq 'Yes' -and (Get-Command winget -ErrorAction SilentlyContinue)) {
        Write-Host 'تثبيت Python 3.14...'
        winget install --id Python.Python.3.14 -e --source winget --scope user --silent `
            --accept-package-agreements --accept-source-agreements
        # The installer changes PATH for new windows only; read it again for this one.
        $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
            [Environment]::GetEnvironmentVariable('Path', 'User')
        $base = Find-Python314
    }
}
if (-not $base) {
    if (-not $Test) { Start-Process 'https://www.python.org/downloads/release/python-31410/' }
    Stop-Setup ("لم أجد Python 3.14 على هذا الجهاز.`n`n" +
        "حمّله من صفحة Python 3.14 التي فتحتها لك (Windows installer 64-bit)، " +
        "وفعّل خيار Add python.exe to PATH في أول شاشة.`n`nثم شغّل «تثبيت» مرة أخرى.")
}

# 2. The project's own Python environment. A copy brought from another
#    computer does not work here, so it is rebuilt.
Step 2 'تجهيز بيئة البرنامج'
if ((Test-Path $venv) -and -not (Test-Python314 @($python))) {
    Remove-Item -Recurse -Force $venv
}
if (-not (Test-Path $python)) {
    $arguments = @($base | Select-Object -Skip 1) + @('-m', 'venv', $venv)
    & $base[0] @arguments
    if ($LASTEXITCODE -ne 0) { Stop-Setup 'تعذّر إنشاء بيئة Python داخل مجلد المشروع.' }
}

# 3. Libraries (PySide6, pyserial, openpyxl) at the tested versions.
Step 3 'تحميل المكتبات (يحتاج إنترنت، قد يأخذ بضع دقائق)'
& $python -m pip install --disable-pip-version-check -r (Join-Path $app 'requirements.txt')
if ($LASTEXITCODE -ne 0) {
    Stop-Setup "تعذّر تحميل المكتبات.`n`nتأكد من اتصال الإنترنت ثم شغّل «تثبيت» مرة أخرى."
}

# 4. Shortcuts in the project folder, and the two everyday ones on the desktop.
Step 4 'إنشاء الاختصارات'
try { & (Join-Path $app 'create_launchers.ps1') | Out-Null }
catch { Stop-Setup "تعذّر إنشاء الاختصارات.`n`n$_" }
$run = 'تشغيل النظام'
$demo = 'تشغيل تجريبي'
if (-not $Test) {
    $desktop = [Environment]::GetFolderPath('Desktop')
    foreach ($name in @($run, $demo)) {
        Copy-Item -Force (Join-Path $root "$name.lnk") (Join-Path $desktop "$name.lnk")
    }
}

# 5. Start the program once without showing it, to prove everything loads.
Step 5 'فحص تشغيل البرنامج'
$env:QT_QPA_PLATFORM = 'offscreen'
& $python (Join-Path $app 'main.py') --self-test
$started = $LASTEXITCODE -eq 0
Remove-Item Env:QT_QPA_PLATFORM
if (-not $started) {
    Stop-Setup "اكتمل التثبيت لكن البرنامج لم يبدأ في الفحص.`n`nالتفاصيل في Database\app.log داخل مجلد المشروع في «المستندات»."
}

$done = "اكتمل التثبيت بنجاح.`n`n" +
    "على سطح المكتب الآن:`n" +
    "• ${run}: للاستخدام مع جهاز Arduino`n" +
    "• ${demo}: لتجربة البرنامج بدون جهاز`n`n" +
    "وصّل جهاز Arduino بكابل USB ثم افتح «$run». " +
    "يجد البرنامج المنفذ بنفسه.`n`n" +
    "إن لم يتعرّف ويندوز على اللوحة، ثبّت تعريف CH340 من موقع الشركة الصانعة wch-ic.com."
Write-Host 'Done.' -ForegroundColor Green
Show-Message $done 'Information'
exit 0
