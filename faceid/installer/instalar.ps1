# Installs face sign-in. Must run elevated. Any failure undoes everything.
# The sign-in component is registered last, only after the face, password and service all work.
param([Parameter(Mandatory)][string]$Cadastro)
$ErrorActionPreference = 'Stop'
$erro = "$(Split-Path $PSScriptRoot)\erro.txt"
$env:FACEID_MOTIVO = "$(Split-Path $PSScriptRoot)\motivo.txt"
Remove-Item $erro, $env:FACEID_MOTIVO -ErrorAction SilentlyContinue
$app = "$env:ProgramFiles\FaceHello"
$data = "$env:ProgramData\FaceHello"
$key = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\FaceID'

function Invoke-Step([string]$Text, [scriptblock]$Action) {
    $script:etapa = $Text
    Write-Host "`n>> $Text" -ForegroundColor Cyan
    & $Action
}
function Invoke-Python {
    Push-Location $app
    try { & "$app\python\python.exe" -E -s -X utf8 @args } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { throw 'A etapa acima falhou.' }
}

$admin = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $admin.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Execute como administrador.' }
if (-not (Test-Path -LiteralPath $Cadastro)) { throw 'Cadastro do rosto não encontrado.' }
# The test window and the island leave an empty folder here. Recreated below with safe permissions.
if ((Test-Path $data) -and -not (Get-ChildItem $data -Force)) { Remove-Item $data }
if ((Test-Path $app) -or (Test-Path $data) -or (Get-Service FaceHello -ErrorAction SilentlyContinue)) {
    throw 'Já existe uma instalação. Rode o desinstalador primeiro.'
}

# Without a restore point nothing is changed.
Invoke-Step 'Criando ponto de restauração' {
    $before = @(Get-ComputerRestorePoint -ErrorAction SilentlyContinue).Count
    $last = @(Get-ComputerRestorePoint -ErrorAction SilentlyContinue) | Select-Object -Last 1
    Checkpoint-Computer -Description 'Antes do Face ID' -RestorePointType MODIFY_SETTINGS
    $now = @(Get-ComputerRestorePoint) | Select-Object -Last 1
    if (-not $now) { throw 'O Windows não criou o ponto de restauração.' }
    if ($last -and $now.SequenceNumber -eq $last.SequenceNumber) {
        # Windows makes at most one per day by default; a recent one serves the same purpose.
        Write-Host "O Windows manteve o ponto recente: $($now.Description)"
    }
}

try {
    Invoke-Step 'Copiando arquivos' {
        New-Item -ItemType Directory $app | Out-Null
        Copy-Item "$PSScriptRoot\*" $app -Recurse
        New-Item -ItemType File "$app\.installed" | Out-Null
    }
    Invoke-Step 'Protegendo a pasta de dados' {
        New-Item -ItemType Directory $data | Out-Null
        # SYSTEM and Administrators only: anyone able to write here could enrol their own face.
        & icacls.exe $data /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' /q | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Não foi possível proteger a pasta de dados.' }
        New-Item -ItemType Directory "$data\data" | Out-Null
    }
    Invoke-Step 'Rosto e senha' { Invoke-Python -m faceid.setup configure $Cadastro }
    Invoke-Step 'Instalando o serviço de reconhecimento' {
        Invoke-Python winservice_main.py --startup auto install
        Invoke-Python winservice_main.py start
        Invoke-Python -m faceid.setup wait
    }
    Invoke-Step 'Adicionando à lista de aplicativos' {
        New-Item $key -Force | Out-Null
        $values = @{ DisplayName = 'Face ID para o PC'; DisplayVersion = '1.0'; Publisher = 'Uso pessoal'
            InstallLocation = $app
            UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$app\desinstalar.ps1`"" }
        foreach ($v in $values.GetEnumerator()) { Set-ItemProperty $key $v.Key $v.Value }
    }
    Invoke-Step 'Ativando na tela de bloqueio' {
        $dll = (Get-ChildItem "$app\FaceHelloCP-*.dll" | Select-Object -First 1).FullName
        $p = Start-Process regsvr32.exe "/s `"$dll`"" -Wait -PassThru
        if ($p.ExitCode -ne 0) { throw "O Windows recusou o componente (código $($p.ExitCode))." }
    }
} catch {
    Write-Host "`nERRO: $_" -ForegroundColor Red
    Write-Host 'Desfazendo tudo...'
    Set-Content $erro "$etapa : $_" -Encoding UTF8
    if (Test-Path $env:FACEID_MOTIVO) { Get-Content $env:FACEID_MOTIVO | Add-Content $erro -Encoding UTF8 }
    & "$PSScriptRoot\desinstalar.ps1"
    [void](Read-Host 'Aperte Enter para fechar')
    exit 1
}
Write-Host "`nPronto. Aperte Win+L para testar. Seu PIN continua funcionando." -ForegroundColor Green
