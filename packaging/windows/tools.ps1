<#
  Put a pinned Inno Setup on PATH for the steps that follow (GitHub Actions), or just print
  where it went (local use: add that folder to PATH yourself).

      ./packaging/windows/tools.ps1 -Work $env:RUNNER_TEMP
#>
param([Parameter(Mandatory)] [string] $Work)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Work = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Work)
New-Item -ItemType Directory -Force $Work | Out-Null

$version = '6.4.3'
$sha256 = 'F3C42116542C4CC57263C5BA6C4FEABFC49FE771F2F98A79D2F7628B8762723B'
$setup = Join-Path $Work "innosetup-$version.exe"
$dir = Join-Path $Work 'inno'
if (!(Test-Path -LiteralPath "$dir\ISCC.exe")) {
    $tag = 'is-' + $version.Replace('.', '_')
    Invoke-WebRequest -UseBasicParsing -OutFile $setup `
        -Uri "https://github.com/jrsoftware/issrc/releases/download/$tag/innosetup-$version.exe"
    if ((Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash -ne $sha256) { throw 'Inno Setup SHA-256 mismatch.' }
    # Portable: no Start menu entries and no uninstall entry on the build machine.
    $p = Start-Process $setup -Wait -PassThru -ArgumentList @(
        '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER', '/PORTABLE=1', "/DIR=`"$dir`"")
    if ($p.ExitCode -or !(Test-Path -LiteralPath "$dir\ISCC.exe")) { throw "Inno Setup setup failed ($($p.ExitCode))." }
    Remove-Item -LiteralPath $setup
}
if ($env:GITHUB_PATH) { Add-Content -LiteralPath $env:GITHUB_PATH -Value $dir }
Write-Host "Inno Setup ${version}: $dir"
