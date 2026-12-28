# Remove a ilha deste usuário. Pergunta antes de apagar. Não mexe no login do Windows.
param([string]$Destino = "$env:USERPROFILE\Ilha", [switch]$Sim)  # -Sim: a pessoa já confirmou na janela
$ErrorActionPreference = 'Stop'
$voz = "$env:USERPROFILE\DeskDive"
if (-not (Test-Path -LiteralPath "$Destino\faceid\desktop.py")) { Write-Host 'A ilha não está instalada aqui.'; exit 0 }
Write-Host "Serão apagados:`n  $Destino`n  $voz  (voz, ouvido e contas conectadas na ilha)"
if (-not $Sim -and (Read-Host 'Digite S e aperte Enter para apagar') -notmatch '^\s*s') { exit 0 }
Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith("$Destino\python\") } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 1
& "$Destino\faceid\installer\iniciar_com_windows.ps1" -Remover
& "$Destino\faceid\installer\icones.ps1" -Remover
Remove-Item -LiteralPath $Destino -Recurse -Force
if (Test-Path -LiteralPath $voz) { Remove-Item -LiteralPath $voz -Recurse -Force }
Write-Host 'Pronto, a ilha foi removida.' -ForegroundColor Green
