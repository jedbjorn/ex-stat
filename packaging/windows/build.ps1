<#
  Build the ex-stat Windows installer.

      ./packaging/windows/build.ps1 -Phase All            # unsigned, start to finish
      ./packaging/windows/build.ps1 -Phase Bundle         # the two programs (PyInstaller)
      ./packaging/windows/build.ps1 -Phase Uninstaller    # the uninstaller, written out for signing
      ./packaging/windows/build.ps1 -Phase Pack [-Signed] # the installer (Inno Setup)
      ./packaging/windows/build.ps1 -Phase Verify [-Signed]

  The release workflow runs the phases one at a time and signs between them: the two programs
  after Bundle, the uninstaller copy after Uninstaller, the installer after Pack.

  Needs uv (or -Python <python.exe> with PyInstaller installed) and Inno Setup 6 (tools.ps1).
#>
param(
    [Parameter(Mandatory)] [ValidateSet('All', 'Bundle', 'Uninstaller', 'Pack', 'Verify')] [string] $Phase,
    [string] $Work,
    [string] $Out,
    [string] $Python,
    [switch] $Signed
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
if (!$Work) { $Work = Join-Path $root 'build\windows' }
if (!$Out) { $Out = Join-Path $root 'dist' }
$Work = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Work)
$Out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
$bundle = Join-Path $Work 'bundle\ex-stat'
$uninstaller = Join-Path $Work 'uninstaller'
$signing = Join-Path $Work 'uninstaller-sign'

$match = Select-String -LiteralPath "$root\pyproject.toml" -Pattern '^version = "([0-9]+\.[0-9]+\.[0-9]+)"$' |
    Select-Object -First 1
if (!$match) { throw 'No version in pyproject.toml' }
$version = $match.Matches[0].Groups[1].Value
$installer = Join-Path $Out "ex-stat-setup-$version.exe"

function Run([string] $exe, [string[]] $arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "$exe exited $LASTEXITCODE" }
}
function Run-Python([string[]] $arguments) {
    if ($Python) { Run $Python $arguments }
    else { Run 'uv' (@('run', '--locked', '--group', 'build', 'python') + $arguments) }
}
function Find-Iscc {
    $found = @((Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source,
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") |
        Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if (!$found) { throw 'Inno Setup 6 was not found. Run packaging/windows/tools.ps1 and add its folder to PATH.' }
    $found
}
function Get-UninstallerCopy {
    @(Get-ChildItem -LiteralPath $uninstaller -Filter 'uninst-*.e32' -File -ErrorAction SilentlyContinue)
}

function Build-Bundle {
    if (Test-Path -LiteralPath "$Work\bundle") { Remove-Item -LiteralPath "$Work\bundle" -Recurse -Force }
    $env:PYTHONPATH = "$root\src"
    Run-Python @('-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN',
        '--distpath', "$Work\bundle", '--workpath', "$Work\pyinstaller", "$PSScriptRoot\ex-stat.spec")
    Run-Python @("$PSScriptRoot\write_skill.py", "$bundle\SKILL.md")
    Copy-Item -LiteralPath "$root\LICENSE" -Destination "$bundle\LICENSE.txt"
    foreach ($name in 'ex-stat.exe', 'ex-stat-ui.exe', 'SKILL.md', '_internal') {
        if (!(Test-Path -LiteralPath "$bundle\$name")) { throw "The bundle has no $name" }
    }
    $said = (& "$bundle\ex-stat.exe" --version | Out-String).Trim()   # prints to stdout only
    if ($LASTEXITCODE -ne 0 -or $said -ne "ex-stat $version") { throw "ex-stat.exe --version said '$said', expected 'ex-stat $version'" }
    $size = (Get-ChildItem -LiteralPath $bundle -Recurse -File | Measure-Object Length -Sum).Sum
    Write-Host ("Bundle: {0} ({1:N1} MB)" -f $bundle, ($size / 1MB))
}

# Inno Setup writes the uninstaller it would embed to SignedUninstallerDir, under a name made
# from its contents, and stops. After that file is signed, the same compile uses it.
function Write-Uninstaller {
    if (Test-Path -LiteralPath $uninstaller) { Remove-Item -LiteralPath $uninstaller -Recurse -Force }
    if (Test-Path -LiteralPath $signing) { Remove-Item -LiteralPath $signing -Recurse -Force }
    New-Item -ItemType Directory $uninstaller, $signing | Out-Null
    $probe = Join-Path $Work 'uninstaller-probe'
    if (Test-Path -LiteralPath $probe) { Remove-Item -LiteralPath $probe -Recurse -Force }
    New-Item -ItemType Directory "$probe\app" | Out-Null
    try {
        Set-Content -LiteralPath "$probe\app\placeholder.txt" -Value 'placeholder'
        & (Find-Iscc) "/DAppVersion=$version" "/DBundle=$probe\app" "/DSignedUninstallerDir=$uninstaller" `
            "/O$probe\out" "$PSScriptRoot\ex-stat.iss" | Out-Host
        $code = $LASTEXITCODE
        $copies = Get-UninstallerCopy
        if ($copies.Count -ne 1) { throw "Inno Setup wrote $($copies.Count) uninstaller copies (ISCC exit $code)" }
        Copy-Item -LiteralPath $copies[0].FullName -Destination "$signing\ex-stat-uninstall.exe"
        Write-Host "Uninstaller to sign: $signing\ex-stat-uninstall.exe"
        $global:LASTEXITCODE = 0
    } finally {
        Remove-Item -LiteralPath $probe -Recurse -Force
    }
}

function Build-Installer {
    if (!(Test-Path -LiteralPath "$bundle\ex-stat.exe")) { throw 'Run -Phase Bundle first' }
    New-Item -ItemType Directory -Force $Out | Out-Null
    if (Test-Path -LiteralPath $installer) { Remove-Item -LiteralPath $installer -Force }
    $defines = @("/DAppVersion=$version", "/DBundle=$bundle")
    if ($Signed) {
        $copies = Get-UninstallerCopy
        if ($copies.Count -ne 1) { throw 'Run -Phase Uninstaller and sign its copy first' }
        Copy-Item -LiteralPath "$signing\ex-stat-uninstall.exe" -Destination $copies[0].FullName -Force
        $defines += "/DSignedUninstallerDir=$uninstaller"
    }
    Run (Find-Iscc) ($defines + @('/Qp', "/O$Out", "$PSScriptRoot\ex-stat.iss")) | Out-Host
    if ($Signed -and (Get-UninstallerCopy).Count -ne 1) { throw 'Inno Setup did not use the signed uninstaller' }
    Write-Host ("Installer: {0} ({1:N1} MB)" -f $installer, ((Get-Item -LiteralPath $installer).Length / 1MB))
}

function Verify-Installer {
    $arguments = @{ Installer = $installer; Bundle = $bundle; Version = $version
                    Install = (Join-Path $Work 'installed'); Unsigned = !$Signed }
    if ($Signed) { $arguments.Uninstaller = (Get-UninstallerCopy)[0].FullName }
    $global:LASTEXITCODE = 0
    & "$PSScriptRoot\verify.ps1" @arguments | Out-Host
    if ($LASTEXITCODE -ne 0) { throw 'Verification failed' }
    $line = '{0}  {1}' -f (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant(),
        (Split-Path -Leaf $installer)
    [IO.File]::WriteAllText("$Out\SHA256SUMS", $line + "`n")
    Get-Content -LiteralPath "$Out\SHA256SUMS"
}

switch ($Phase) {
    'Bundle' { Build-Bundle }
    'Uninstaller' { Write-Uninstaller }
    'Pack' { Build-Installer }
    'Verify' { Verify-Installer }
    'All' {
        if ($Signed) { throw '-Phase All builds unsigned. Signing happens between the phases, in the release workflow.' }
        Build-Bundle
        Build-Installer
        Verify-Installer
    }
}
