# Desliga (ou, com -Ligar, liga de novo) a piscada exigida pelo Face ID no login do Windows.
# Muda so essa opcao. Rosto, senha, PIN e a verificacao automatica contra foto ficam como estao.
param([switch]$Ligar, [string]$Resultado)
$ErrorActionPreference = 'Stop'
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    $lista = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($Ligar) { $lista += ' -Ligar' }
    if ($Resultado) { $lista += " -Resultado `"$Resultado`"" }
    Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList $lista
    return
}
$casa = 'C:\Program Files\FaceHello'
$valor = if ($Ligar) { 'True' } else { 'False' }
$codigo = @"
import sys
sys.path.insert(0, r'$casa')
from face_hello.store import FaceStore
s = FaceStore().load()
before = s.get_settings()
people = len(s.list_profiles())
if not people:
    raise SystemExit('nenhum rosto cadastrado; nada mudou')
s.update_settings(liveness_enabled=$valor)
s.save()
now = FaceStore().load()
after = now.get_settings()
changed = sorted(k for k in after if after[k] != before.get(k))
print('mudou:', changed)
print('piscada ligada:', after['liveness_enabled'])
print('verificacao automatica contra foto ligada:', after['antispoof_enabled'])
print('rostos antes e depois:', people, len(now.list_profiles()))
"@
$ErrorActionPreference = 'Continue'
$saida = $codigo | & "$casa\python\python.exe" -I - 2>&1 | Out-String
$saida += "codigo de saida: $LASTEXITCODE; servico: $((Get-Service FaceHello).Status)"
$saida
if ($Resultado) { Set-Content -LiteralPath $Resultado -Value $saida -Encoding UTF8 }
Start-Sleep 3
