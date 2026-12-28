# Makes the island open when this person signs in to Windows. Run with -Remover to undo it.
param([switch]$Remover)
$ErrorActionPreference = 'Stop'
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Ilha.lnk'
if ($Remover) {
    if (Test-Path $link) { Remove-Item $link }
    'A ilha nao abre mais com o Windows.'
    exit 0
}
$root = Split-Path (Split-Path $PSScriptRoot)
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$program = Join-Path $root 'python\Ilha.exe'
if (-not (Test-Path -LiteralPath $program)) { $program = Join-Path $root 'python\pythonw.exe' }
$s.TargetPath = $program
$s.Arguments = '-X utf8 -m faceid.desktop'
$s.WorkingDirectory = $root
$s.Description = 'Ilha digital'
$s.Save()
"Pronto: a ilha abre com o Windows ($link)."
