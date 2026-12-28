# Icons to open the island: on the desktop and in the Start menu. Run with -Remover to delete them.
param([switch]$Remover)
$ErrorActionPreference = 'Stop'
$root = Split-Path (Split-Path $PSScriptRoot)
$program = Join-Path $root 'python\Ilha.exe'
if (-not (Test-Path -LiteralPath $program)) { $program = Join-Path $root 'python\pythonw.exe' }
foreach ($place in 'Desktop', 'Programs') {
    $link = Join-Path ([Environment]::GetFolderPath($place)) 'Ilha.lnk'
    if ($Remover) {
        if (Test-Path -LiteralPath $link) { Remove-Item -LiteralPath $link }
        continue
    }
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
    $s.TargetPath = $program
    $s.Arguments = '-X utf8 -m faceid.desktop'
    $s.WorkingDirectory = $root
    $s.IconLocation = Join-Path $root 'faceid\ilha.ico'
    $s.Description = 'Ilha digital'
    $s.Save()
    "Icone criado: $link"
}
