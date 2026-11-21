<#
Build a local single-file Qt test EXE (entry: qt_app.py) without touching the old repo or publishing.
All build artifacts stay inside build-qt/ and dist-qt/.
#>
param(
    [string]$Python = "",
    [switch]$Console,
    [switch]$SkipGuideHost,
    [switch]$NoDesktopCopy
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$vendor = Join-Path $project 'vendor'
$vendorQt = Join-Path $project 'vendor-qt'
$python = if ($Python) { $Python } else { Join-Path $project '.runtime\python312\python.exe' }

if (-not (Test-Path -LiteralPath $python)) { throw "Python not found: $python" }
if (-not (Test-Path -LiteralPath (Join-Path $vendor 'PyInstaller'))) { throw "PyInstaller not found in $vendor" }
if (-not (Test-Path -LiteralPath (Join-Path $vendorQt 'PySide6'))) { throw "PySide6 not found in $vendorQt" }

$workRoot = Join-Path $project 'build-qt'
$distRoot = Join-Path $project 'dist-qt'
$guideRuntime = Join-Path $workRoot 'parallel-guide-runtime'
New-Item -ItemType Directory -Force -Path $workRoot, $distRoot | Out-Null

# Build ParallelGuideHost.exe locally inside build-qt/ (never writes into .runtime junction).
if (-not $SkipGuideHost) {
    $sdkVersion = '1.0.4258.31'
    $sdkHash = '56F7F4B8BF9AEE4B8EFEFBBDD4F67D5F74EBD1B100ED0806DA71BF76AF481AA9'
    $sdkZip = Join-Path $workRoot "webview2-$sdkVersion.zip"
    $sdkDir = Join-Path $workRoot "webview2-$sdkVersion"
    New-Item -ItemType Directory -Force -Path $guideRuntime | Out-Null
    if (-not (Test-Path -LiteralPath $sdkZip)) {
        Invoke-WebRequest -Uri "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$sdkVersion/microsoft.web.webview2.$sdkVersion.nupkg" -OutFile $sdkZip
    }
    if ((Get-FileHash -LiteralPath $sdkZip -Algorithm SHA256).Hash -ne $sdkHash) {
        throw 'WebView2 SDK SHA-256 mismatch.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $sdkDir 'lib/net462/Microsoft.Web.WebView2.Core.dll'))) {
        Expand-Archive -LiteralPath $sdkZip -DestinationPath $sdkDir -Force
    }
    $loader = Join-Path $sdkDir 'runtimes/win-x64/native/WebView2Loader.dll'
    $sig = Get-AuthenticodeSignature -LiteralPath $loader
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Microsoft Corporation') {
        throw 'WebView2 Microsoft signature verification failed.'
    }
    foreach ($name in @('Microsoft.Web.WebView2.Core.dll', 'Microsoft.Web.WebView2.WinForms.dll')) {
        Copy-Item -LiteralPath (Join-Path $sdkDir "lib/net462/$name") -Destination $guideRuntime -Force
    }
    Copy-Item -LiteralPath $loader -Destination $guideRuntime -Force
    foreach ($name in @('LICENSE.txt', 'NOTICE.txt')) {
        Copy-Item -LiteralPath (Join-Path $sdkDir $name) -Destination (Join-Path $guideRuntime "WebView2-$name") -Force
    }
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    if (-not (Test-Path -LiteralPath $compiler)) { throw 'Windows .NET Framework C# compiler is required.' }
    & $compiler '/nologo' '/target:winexe' '/platform:x64' '/optimize+' '/utf8output' `
        "/out:$(Join-Path $guideRuntime 'ParallelGuideHost.exe')" `
        '/reference:System.dll' '/reference:System.Core.dll' '/reference:System.Windows.Forms.dll' `
        '/reference:System.Drawing.dll' '/reference:System.Web.Extensions.dll' `
        "/reference:$(Join-Path $guideRuntime 'Microsoft.Web.WebView2.Core.dll')" `
        "/reference:$(Join-Path $guideRuntime 'Microsoft.Web.WebView2.WinForms.dll')" `
        (Join-Path $project 'desktop-guide/Program.cs')
    if ($LASTEXITCODE -ne 0) { throw 'ParallelGuideHost compilation failed.' }
}

$pythonRoot = (& $python -c "import sys; print(sys.prefix)").Trim()
$tkinterBinary = Join-Path $pythonRoot 'DLLs\_tkinter.pyd'
$tclBinary = Join-Path $pythonRoot 'DLLs\tcl86t.dll'
$tkBinary = Join-Path $pythonRoot 'DLLs\tk86t.dll'
$speciesData = Join-Path $project 'data'
$uiAssets = Join-Path $project 'assets'
$appIcon = Join-Path $uiAssets 'app-icon.ico'
$versionFile = Join-Path $project 'version_info.txt'
$appSource = Get-Content -LiteralPath (Join-Path $project 'app.py') -Raw -Encoding UTF8
$versionMatch = [regex]::Match($appSource, '(?m)^APP_VERSION = "([^"\r\n]+)"')
$appVersion = if ($versionMatch.Success) { $versionMatch.Groups[1].Value } else { '0.0.0' }
$bundleName = 'Pokemmo孵蛋助手'
$windowMode = if ($Console) { '--console' } else { '--windowed' }

$runner = "import sys, runpy; sys.path.insert(0, r'$vendorQt'); sys.path.insert(0, r'$vendor'); runpy.run_module('PyInstaller', run_name='__main__')"
$pyinstallerArgs = @(
    '--noconfirm',
    '--clean',
    $windowMode,
    '--onefile',
    '--name', $bundleName,
    '--distpath', $distRoot,
    '--workpath', (Join-Path $workRoot 'pyinstaller'),
    '--specpath', $workRoot,
    '--version-file', $versionFile,
    '--icon', $appIcon,
    '--paths', $vendorQt,
    '--paths', $vendor,
    '--additional-hooks-dir', (Join-Path $project 'hooks'),
    '--collect-all', 'rapidocr_onnxruntime',
    '--hidden-import', 'tkinter',
    '--hidden-import', 'tkinter.ttk',
    '--hidden-import', 'tkinter.filedialog',
    '--hidden-import', 'tkinter.messagebox',
    '--hidden-import', '_tkinter',
    '--hidden-import', 'PySide6.QtCore',
    '--hidden-import', 'PySide6.QtGui',
    '--hidden-import', 'PySide6.QtWidgets',
    '--exclude-module', 'PySide6.QtQml',
    '--exclude-module', 'PySide6.QtQuick',
    '--exclude-module', 'PySide6.QtQuickWidgets',
    '--exclude-module', 'PySide6.QtDesigner',
    '--exclude-module', 'PySide6.QtHelp',
    '--exclude-module', 'PySide6.QtSql',
    '--exclude-module', 'PySide6.QtTest',
    '--exclude-module', 'PySide6.QtOpenGL',
    '--exclude-module', 'PySide6.QtOpenGLWidgets',
    '--exclude-module', 'PySide6.QtPrintSupport',
    '--exclude-module', 'PySide6.Qt3DCore',
    '--exclude-module', 'PySide6.QtMultimedia',
    '--add-binary', "${tkinterBinary};.",
    '--add-binary', "${tclBinary};.",
    '--add-binary', "${tkBinary};.",
    '--add-data', "${speciesData};data",
    '--add-data', "${uiAssets};assets"
)
if (Test-Path -LiteralPath (Join-Path $guideRuntime 'ParallelGuideHost.exe')) {
    $pyinstallerArgs += @('--add-data', "${guideRuntime};parallel-guide-runtime")
}
$pyinstallerArgs += (Join-Path $project 'qt_app.py')

& $python -c $runner @pyinstallerArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

$exePath = Join-Path $distRoot "$bundleName.exe"
if (-not (Test-Path -LiteralPath $exePath)) { throw "Expected Qt EXE not found: $exePath" }

$reportPath = Join-Path $distRoot 'self-test.json'
if (Test-Path -LiteralPath $reportPath) { Remove-Item -LiteralPath $reportPath -Force }
& $python (Join-Path $project 'scripts\qt_dev\run_limited.py') --timeout 60 -- $exePath --self-test $reportPath
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $reportPath)) {
    throw "Qt EXE self-test failed; inspect $reportPath"
}
$selfTest = Get-Content -LiteralPath $reportPath -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not $selfTest.ok -or -not $selfTest.frozen) {
    throw "Qt EXE self-test did not pass: $reportPath"
}

$zipName = "Pokemmo孵蛋助手V$appVersion-Qt测试版.zip"
$zipPath = Join-Path $distRoot $zipName
if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }
Compress-Archive -LiteralPath @($exePath) -DestinationPath $zipPath -CompressionLevel Optimal -Force
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
try {
    if ($archive.Entries.Count -ne 1 -or $archive.Entries[0].FullName -ne "$bundleName.exe") {
        throw 'ZIP must contain only the root-level Pokemmo孵蛋助手.exe.'
    }
} finally {
    $archive.Dispose()
}

$exeHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $exePath).Hash.ToLowerInvariant()
$zipHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $zipPath).Hash.ToLowerInvariant()
$checksumsPath = Join-Path $distRoot 'SHA256SUMS.txt'
@(
    "$exeHash  $bundleName.exe"
    "$zipHash  $zipName"
) | Set-Content -LiteralPath $checksumsPath -Encoding UTF8

$desktopZipPath = $null
if (-not $NoDesktopCopy) {
    $desktopDir = [Environment]::GetFolderPath('Desktop')
    if ($desktopDir -and (Test-Path -LiteralPath $desktopDir)) {
        $desktopZipPath = Join-Path $desktopDir $zipName
        Copy-Item -LiteralPath $zipPath -Destination $desktopZipPath -Force
    }
}

$exeMB = [math]::Round((Get-Item -LiteralPath $exePath).Length / 1MB, 1)
$zipMB = [math]::Round((Get-Item -LiteralPath $zipPath).Length / 1MB, 1)
Write-Host "Built Qt test EXE: $exePath ($exeMB MB)"
Write-Host "Built Qt test ZIP: $zipPath ($zipMB MB)"
if ($desktopZipPath) {
    Write-Host "Desktop ZIP copy:  $desktopZipPath"
}
Write-Host "Self-test report:  $reportPath"
Write-Host "Checksums:         $checksumsPath"
