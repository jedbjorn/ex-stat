<#
  Check a built installer: signatures, then a real silent install, the installed programs,
  the Start menu shortcut, PATH, and a clean uninstall.

      ./packaging/windows/verify.ps1 -Installer dist\ex-stat-setup-0.1.0.exe -Bundle build\windows\bundle\ex-stat `
          -Version 0.1.0 -Install build\windows\installed -Unsigned

  A signed build must carry a valid, timestamped signature from $Signer on both programs, the
  uninstaller and the installer. An unsigned build must carry none.
  It refuses to run where ex-stat is already installed: it installs and removes a real copy.
#>
param(
    [Parameter(Mandatory)] [string] $Installer,
    [Parameter(Mandatory)] [string] $Bundle,
    [Parameter(Mandatory)] [string] $Version,
    [Parameter(Mandatory)] [string] $Install,
    [string] $Uninstaller,
    [switch] $Unsigned
)
$ErrorActionPreference = 'Stop'
$Signer = 'AnJ Arch-Tech LLC'
$checked = 0
$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ex-stat_is1'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'ex-stat.lnk'

function Get-Hash([string] $path) { (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash }

function Assert-Signature([string] $path, [string] $label) {
    # Authenticode picks its reader by extension. Read Inno Setup's .e32 copy as an .exe.
    $read = $path
    if ([IO.Path]::GetExtension($path) -eq '.e32') {
        $read = Join-Path $work 'uninstaller-copy.exe'
        Copy-Item -LiteralPath $path -Destination $read -Force
    }
    $sig = Get-AuthenticodeSignature -LiteralPath $read
    $kind = [Security.Cryptography.X509Certificates.X509NameType]::SimpleName
    $cn = if ($sig.SignerCertificate) { $sig.SignerCertificate.GetNameInfo($kind, $false) } else { '' }
    $ts = if ($sig.TimeStamperCertificate) { $sig.TimeStamperCertificate.GetNameInfo($kind, $false) } else { '' }
    Write-Host ("  {0,-10} signer '{1}'  timestamp '{2}'  {3}" -f $sig.Status, $cn, $ts, $label)
    if ($Unsigned) {
        if ($sig.Status -ne 'NotSigned') { throw "$label should be unsigned (status $($sig.Status))." }
    } elseif ($sig.Status -ne 'Valid' -or $cn -ne $Signer -or !$ts) {
        throw "$label needs a valid, timestamped signature from $Signer."
    }
    $script:checked++
}

function Get-UserPath {
    $value = (Get-Item -LiteralPath 'HKCU:\Environment').GetValue('Path', '', 'DoNotExpandEnvironmentNames')
    [string]$value
}

# Run a console program and return its exit code and what it printed. Not `& $exe 2>...`:
# Windows PowerShell turns a program's stderr into errors when $ErrorActionPreference is Stop.
function Invoke-Program([string] $exe, [string[]] $arguments) {
    $out = Join-Path $work ('out-' + [guid]::NewGuid().ToString('N'))
    $p = Start-Process -FilePath $exe -ArgumentList $arguments -Wait -PassThru -NoNewWindow `
        -RedirectStandardOutput "$out.txt" -RedirectStandardError "$out.err"
    $text = Get-Content -LiteralPath "$out.txt" -Raw -Encoding UTF8
    @{ Code = $p.ExitCode; Out = if ($text) { $text.Trim() } else { '' } }
}

function Invoke-Setup([string] $exe, [string[]] $arguments, [string] $what) {
    $p = Start-Process -FilePath $exe -Wait -PassThru -ArgumentList $arguments
    if ($p.ExitCode -ne 0) { throw "$what exited $($p.ExitCode)." }
}

# The installed picker, started as the Start menu starts it, with a stand-in for the browser.
function Assert-Picker([string] $app) {
    $state = Join-Path $work 'state'
    New-Item -ItemType Directory $state | Out-Null
    $saved = $env:LOCALAPPDATA, $env:BROWSER
    $env:LOCALAPPDATA = $state                                   # its lock file and log go here
    $env:BROWSER = 'C:/Windows/System32/cmd.exe /c rem %s'       # opens nothing
    $picker = $null
    try {
        $picker = Start-Process -FilePath "$app\ex-stat-ui.exe" -PassThru
        $lock = Join-Path $state 'ex-stat\ui.lock'
        foreach ($i in 1..100) { if (Test-Path -LiteralPath $lock) { break }; Start-Sleep -Milliseconds 200 }
        if (!(Test-Path -LiteralPath $lock)) { throw 'The picker did not start (no lock file).' }
        $info = Get-Content -LiteralPath $lock -Raw | ConvertFrom-Json
        $base = "http://127.0.0.1:$($info.port)"
        $headers = @{ 'X-Ex-Stat-Token' = $info.token }
        $ping = Invoke-RestMethod -Uri "$base/api/ping" -Headers $headers
        if ($ping.app -ne 'ex-stat' -or $ping.version -ne $Version) { throw "Unexpected picker answer: $($ping | ConvertTo-Json -Compress)" }
        $page = Invoke-WebRequest -UseBasicParsing -Uri "$base/?t=$($info.token)"
        if ($page.Content -notmatch '<title>ex-stat</title>') { throw 'The picker page did not load.' }
        $sessions = Invoke-RestMethod -Uri "$base/api/sessions" -Headers $headers
        if (@($sessions.harnesses).Count -ne 4) { throw 'The picker did not list the four harnesses.' }
        try { Invoke-WebRequest -UseBasicParsing -Uri "$base/api/sessions" | Out-Null; $open = $true } catch { $open = $false }
        if ($open) { throw 'The picker answered a request that had no token.' }
        # A second launch finds the first and exits.
        $second = Start-Process -FilePath "$app\ex-stat-ui.exe" -PassThru
        if (!$second.WaitForExit(20000)) { $second.Kill(); throw 'A second picker did not exit.' }
        if ($picker.HasExited) { throw 'The first picker exited when the second started.' }
        Write-Host "  picker     port $($info.port), version $($ping.version), second launch exited $($second.ExitCode)"
    } finally {
        if ($picker -and !$picker.HasExited) { $picker.Kill(); $picker.WaitForExit(10000) | Out-Null }
        $env:LOCALAPPDATA, $env:BROWSER = $saved
    }
}

$mode = if ($Unsigned) { 'unsigned' } else { "signed by CN=$Signer, timestamped" }
Write-Host "Expecting ex-stat $Version, $mode"
$Install = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Install)
if (Test-Path -LiteralPath $Install) { throw "$Install exists; give -Install a new folder." }
if (Test-Path -LiteralPath $uninstallKey) { throw 'ex-stat is already installed in this profile. Uninstall it first.' }
if (!$Unsigned -and !$Uninstaller) { throw 'A signed build needs -Uninstaller (the signed copy).' }
$work = Join-Path ([IO.Path]::GetTempPath()) ('ex-stat-verify-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory $work | Out-Null
$pathBefore = Get-UserPath
$installed = $false
try {
    $installerHash = Get-Hash $Installer
    Assert-Signature $Installer (Split-Path -Leaf $Installer)
    foreach ($name in 'ex-stat.exe', 'ex-stat-ui.exe') { Assert-Signature (Join-Path $Bundle $name) "built $name" }
    if ($Uninstaller) { Assert-Signature $Uninstaller 'uninstaller copy' }
    if ((Get-Item -LiteralPath $Installer).VersionInfo.ProductVersion.Trim() -ne $Version) { throw 'The installer has the wrong version.' }

    Invoke-Setup $Installer @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/TASKS=path',
        "/DIR=`"$Install`"", "/LOG=`"$work\setup.log`"") 'Silent install'
    $installed = $true
    if ((Get-Hash $Installer) -ne $installerHash) { throw 'The installer changed while it ran.' }

    foreach ($name in 'ex-stat.exe', 'ex-stat-ui.exe') {
        if ((Get-Hash "$Install\$name") -ne (Get-Hash (Join-Path $Bundle $name))) { throw "Installed $name differs from the build." }
        Assert-Signature "$Install\$name" "installed $name"
    }
    $uninstallers = @(Get-ChildItem -LiteralPath $Install -Filter 'unins*.exe' -File -Force)
    if ($uninstallers.Count -ne 1) { throw "Expected one uninstaller in $Install." }
    if ($Uninstaller -and (Get-Hash $uninstallers[0].FullName) -ne (Get-Hash $Uninstaller)) {
        throw 'The installed uninstaller is not the signed copy.'
    }
    Assert-Signature $uninstallers[0].FullName "installed $($uninstallers[0].Name)"
    foreach ($name in 'SKILL.md', 'LICENSE.txt') {
        if (!(Test-Path -LiteralPath "$Install\$name" -PathType Leaf)) { throw "No installed $name." }
    }

    # Start menu shortcut, PATH, uninstall entry.
    if (!(Test-Path -LiteralPath $shortcut)) { throw "No Start menu shortcut at $shortcut." }
    $target = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut).TargetPath
    if ($target -ne "$Install\ex-stat-ui.exe") { throw "The Start menu shortcut opens $target." }
    if (@((Get-UserPath) -split ';') -notcontains $Install) { throw 'The install folder is not on the user PATH.' }
    $entry = Get-ItemProperty -LiteralPath $uninstallKey
    if ($entry.DisplayName -ne 'ex-stat' -or $entry.DisplayVersion -ne $Version) { throw 'Unexpected uninstall entry.' }

    # The installed command line, on a machine with no chats: four harnesses, none found, exit 0.
    $empty = Join-Path $work 'empty'
    New-Item -ItemType Directory $empty | Out-Null
    $saved = $env:EX_STAT_CLAUDE_DIR, $env:EX_STAT_CODEX_DIR, $env:EX_STAT_OPENCODE_DB, $env:EX_STAT_KIMI_DIR
    $env:EX_STAT_CLAUDE_DIR = "$empty\claude"; $env:EX_STAT_CODEX_DIR = "$empty\codex"
    $env:EX_STAT_OPENCODE_DB = "$empty\opencode.db"; $env:EX_STAT_KIMI_DIR = "$empty\kimi"
    try {
        $said = Invoke-Program "$Install\ex-stat.exe" @('--version')
        if ($said.Code -ne 0 -or $said.Out -ne "ex-stat $Version") { throw "Installed ex-stat --version said '$($said.Out)'." }
        $listed = Invoke-Program "$Install\ex-stat.exe" @('list', '--json')
        $list = $listed.Out | ConvertFrom-Json
        if ($listed.Code -ne 0 -or @($list.harnesses).Count -ne 4 -or @($list.harnesses | Where-Object found).Count -ne 0) {
            throw 'Installed ex-stat list --json gave an unexpected answer.'
        }
        $missing = Invoke-Program "$Install\ex-stat.exe" @('report', 'claude:none', '--no-open')
        if ($missing.Code -ne 3) { throw "A missing session should exit 3, got $($missing.Code)." }
        Write-Host "  command    $($said.Out), list and exit codes as expected"
        Assert-Picker $Install
    } finally {
        $env:EX_STAT_CLAUDE_DIR, $env:EX_STAT_CODEX_DIR, $env:EX_STAT_OPENCODE_DB, $env:EX_STAT_KIMI_DIR = $saved
    }

    Invoke-Setup $uninstallers[0].FullName @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART',
        "/LOG=`"$work\uninstall.log`"") 'Silent uninstall'
    $installed = $false
    foreach ($i in 1..50) { if (!(Test-Path -LiteralPath $Install)) { break }; Start-Sleep -Milliseconds 200 }
    if (Test-Path -LiteralPath $Install) { throw "Uninstall left files in $Install." }
    if (Test-Path -LiteralPath $shortcut) { throw 'Uninstall left the Start menu shortcut.' }
    if (Test-Path -LiteralPath $uninstallKey) { throw 'Uninstall left its registry entry.' }
    if ((Get-UserPath) -cne $pathBefore) { throw 'Uninstall did not put the user PATH back as it was.' }
    Write-Host '  uninstall  folder, shortcut, uninstall entry and PATH all back as before'
} catch {
    Write-Host "::error::$($_.Exception.Message)"
    Write-Host "Details kept in $work"
    if ($installed) {
        # Do not leave a half-checked copy on PATH and in the Start menu.
        $left = @(Get-ChildItem -LiteralPath $Install -Filter 'unins*.exe' -File -Force -ErrorAction SilentlyContinue)
        if ($left.Count -eq 1) {
            Start-Process -FilePath $left[0].FullName -Wait -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'
            Write-Host 'The test installation was removed.'
        } else {
            Write-Host "The test installation was left in $Install"
        }
    }
    exit 1
}
Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "$checked files checked: $mode."
