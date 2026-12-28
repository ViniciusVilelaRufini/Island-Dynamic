# Monta o Instalar-Ilha.exe com o que está no último commit. Usa só o git e o compilador que já vem no Windows.
param([string]$Saida = "$PSScriptRoot\Instalar-Ilha.exe", [string]$Fotos)
$ErrorActionPreference = 'Stop'
$raiz = Split-Path $PSScriptRoot
$temp = Join-Path ([IO.Path]::GetTempPath()) "ilha-montar-$PID"
New-Item -ItemType Directory -Force $temp | Out-Null
try {
    git -C $raiz archive HEAD --format=zip -o "$temp\pacote.zip" -- faceid face_hello models requisitos instalar.ps1 desinstalar.ps1 LICENSE NOTICE THIRD_PARTY_LICENSES.md
    if ($LASTEXITCODE -ne 0) { throw 'git archive falhou' }
    $csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    $extra = if ($Fotos) { '/define:PICTURES', '/main:Pictures' } else { '/main:Program' }
    & $csc /nologo /codepage:65001 /target:winexe /optimize+ /warnaserror $extra "/out:$Saida" "/win32icon:$raiz\faceid\ilha.ico" `
        "/win32manifest:$PSScriptRoot\instalador.manifest" "/resource:$temp\pacote.zip,pacote.zip" /reference:System.IO.Compression.dll `
        /reference:System.IO.Compression.FileSystem.dll /reference:System.Windows.Forms.dll /reference:System.Drawing.dll "$PSScriptRoot\Instalador.cs"
    if ($LASTEXITCODE -ne 0) { throw 'a compilação falhou' }
    "{0}  {1:N1} MB  SHA-256 {2}" -f (Split-Path $Saida -Leaf), ((Get-Item $Saida).Length / 1MB), (Get-FileHash $Saida).Hash.ToLower()
} finally { Remove-Item -LiteralPath $temp -Recurse -Force }
