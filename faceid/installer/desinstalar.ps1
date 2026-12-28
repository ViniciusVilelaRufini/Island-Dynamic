# Removes face sign-in, the stored password and the face data. Every step runs even if another fails.
$ErrorActionPreference = 'Continue'
$app = "$env:ProgramFiles\FaceHello"
$data = "$env:ProgramData\FaceHello"
$clsid = '{E071A7CE-5D7F-4063-9A10-AE39AEC64EE8}'

$admin = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $admin.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Start-Process powershell.exe "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`"" -Verb RunAs
    exit
}

# The sign-in component goes first: from here on, Windows no longer loads it.
foreach ($k in "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication\Credential Providers\$clsid",
               "HKLM:\SOFTWARE\Classes\CLSID\$clsid",
               'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\FaceID') {
    if (Test-Path -LiteralPath $k) { Remove-Item -LiteralPath $k -Recurse -Force }
}
if (Get-Service FaceHello -ErrorAction SilentlyContinue) {
    Stop-Service FaceHello -Force -ErrorAction SilentlyContinue
    & sc.exe delete FaceHello | Out-Null
}
if (Test-Path "$app\uninstall_cleanup.py") {
    Push-Location $app
    # Upstream's cleanup never fails, so ask Windows itself whether the password is gone.
    & "$app\python\python.exe" -E -s -X utf8 uninstall_cleanup.py 2>&1 | Out-Null
    & "$app\python\python.exe" -E -s -X utf8 -m faceid.setup forgotten
    $forgotten = $LASTEXITCODE -eq 0
    Pop-Location
    if (-not $forgotten) { Write-Host 'ATENÇÃO: não consegui confirmar que a senha guardada foi apagada.' -ForegroundColor Yellow }
}

Add-Type -Namespace Native -Name Files -MemberDefinition @'
[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
public static extern bool MoveFileEx(string from, string to, int flags);
'@
$later = $false
Set-Location $env:SystemRoot
foreach ($dir in $data, $app) {
    if (-not (Test-Path -LiteralPath $dir)) { continue }
    Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $dir) {
        # Still in use, usually by the sign-in screen: delete at the next restart, files before folders.
        $later = $true
        Get-ChildItem -LiteralPath $dir -Recurse -Force | Sort-Object { $_.FullName.Length } -Descending |
            ForEach-Object { [void][Native.Files]::MoveFileEx($_.FullName, $null, 4) }
        [void][Native.Files]::MoveFileEx($dir, $null, 4)
    }
}
Write-Host 'Face ID removido. Você continua entrando com o PIN.'
if ($later) { Write-Host 'Alguns arquivos em uso serão apagados quando você reiniciar o PC.' }
