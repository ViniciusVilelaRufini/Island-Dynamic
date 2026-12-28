# Instala a ilha só para este usuário do Windows. Não precisa de administrador e não mexe na tela de login.
param(
    [string]$Destino = "$env:USERPROFILE\Ilha",
    [switch]$SemIcones,   # não criar ícones
    [switch]$SemIniciar,  # não abrir junto com o Windows
    [switch]$NaoAbrir     # não abrir a ilha no fim
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'  # the progress bar makes downloads many times slower
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$voz = "$env:USERPROFILE\DeskDive"
$temp = Join-Path ([IO.Path]::GetTempPath()) "ilha-$PID"

function Step([string]$Text) { Write-Host "`n>> $Text" -ForegroundColor Cyan }
function Get-Checked([string]$Url, [string]$File, [string]$Hash) {
    # Every download has a known fingerprint: a changed or broken file is refused.
    if ((Test-Path -LiteralPath $File) -and (Get-FileHash -LiteralPath $File).Hash -eq $Hash) { return }
    New-Item -ItemType Directory -Force (Split-Path $File) | Out-Null
    Write-Host "   baixando $(Split-Path $File -Leaf)"
    Invoke-WebRequest $Url -OutFile "$File.parcial" -UseBasicParsing
    if ((Get-FileHash -LiteralPath "$File.parcial").Hash -ne $Hash) {
        Remove-Item -LiteralPath "$File.parcial"
        throw "O arquivo $(Split-Path $File -Leaf) veio diferente do esperado e foi descartado."
    }
    Move-Item -LiteralPath "$File.parcial" $File -Force
}
function Invoke-Uv {
    # uv writes its progress to stderr, which Windows PowerShell would take for an error.
    $ErrorActionPreference = 'Continue'
    & $script:uv @args
    if ($LASTEXITCODE -ne 0) { throw 'Um download falhou. Confira a internet e tente de novo.' }
}

if (-not [Environment]::Is64BitOperatingSystem) { throw 'A ilha precisa do Windows de 64 bits.' }
try {
    New-Item -ItemType Directory -Force $Destino, $temp | Out-Null
    $Destino = (Resolve-Path -LiteralPath $Destino).ProviderPath
    $python = "$Destino\python\python.exe"

    Step 'Fechando a ilha, se estiver aberta'
    $abertos = @(Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith("$Destino\python\") })
    $abertos | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

    Step 'Preparando o Python da ilha (separado de qualquer outro neste PC)'
    $uvPronto = Get-Command uv -ErrorAction SilentlyContinue
    if ($uvPronto) { $script:uv = $uvPronto.Source } else {
        Get-Checked 'https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip' "$temp\uv.zip" `
            '4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f'
        Expand-Archive "$temp\uv.zip" "$temp\uv"
        $script:uv = (Get-ChildItem "$temp\uv" -Recurse -Filter uv.exe | Select-Object -First 1).FullName
    }
    if (-not (Test-Path -LiteralPath $python)) {
        Invoke-Uv python install 3.11 --install-dir "$temp\python" --no-bin
        $base = Get-ChildItem "$temp\python" -Directory -Filter 'cpython-3.11.*' | Select-Object -First 1
        Copy-Item -LiteralPath $base.FullName "$Destino\python" -Recurse
    }
    # This Python is only the island's. The mark, also left by older versions, would refuse the update.
    Get-ChildItem "$Destino\python\Lib" -Filter EXTERNALLY-MANAGED | Remove-Item
    Invoke-Uv pip install --python $python -r "$PSScriptRoot\requisitos\ilha.txt"

    Step 'Copiando a ilha'
    foreach ($pasta in 'faceid', 'face_hello') {
        New-Item -ItemType Directory -Force "$Destino\$pasta" | Out-Null
        Copy-Item "$PSScriptRoot\$pasta\*" "$Destino\$pasta" -Recurse -Force
    }
    New-Item -ItemType Directory -Force "$Destino\models", "$Destino\data" | Out-Null
    Copy-Item "$PSScriptRoot\models\antispoof*" "$Destino\models" -Force
    Copy-Item "$PSScriptRoot\LICENSE", "$PSScriptRoot\THIRD_PARTY_LICENSES.md" $Destino -Force

    Step 'Ouvido: reconhecimento de fala, funciona sem internet (500 MB)'
    $origem = 'https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120'
    Get-Checked "$origem/config.json" "$voz\voz\small\config.json" 'b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828'
    Get-Checked "$origem/tokenizer.json" "$voz\voz\small\tokenizer.json" 'fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab'
    Get-Checked "$origem/vocabulary.txt" "$voz\voz\small\vocabulary.txt" '34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913'
    Get-Checked "$origem/model.bin" "$voz\voz\small\model.bin" '3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671'

    Step 'Voz: Dora, funciona sem internet (350 MB)'
    $origem = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0'
    Get-Checked "$origem/voices-v1.0.bin" "$voz\voz\dora\voices-v1.0.bin" 'bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d'
    Get-Checked "$origem/kokoro-v1.0.onnx" "$voz\voz\dora\kokoro-v1.0.onnx" '7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5'
    if (-not (Test-Path "$voz\voz\dora\programas\kokoro_onnx")) {
        Invoke-Uv pip install --python $python --target "$voz\voz\dora\programas" -r "$PSScriptRoot\requisitos\dora.txt"
    }

    Step 'DeskDive: deixa a IA usar o computador'
    if (-not (Test-Path "$voz\deskdive.exe")) {
        Get-Checked 'https://github.com/lymvista/DeskDive/releases/download/v0.5.2/deskdive-x86_64-pc-windows-msvc.zip' "$temp\deskdive.zip" `
            '87f4403df4c82e10c890abe1c32ebd64fa3e3fb4b57b97002eb52a923bbed8b1'
        Expand-Archive "$temp\deskdive.zip" "$temp\deskdive"
        $exe = Get-ChildItem "$temp\deskdive" -Recurse -Filter deskdive.exe | Select-Object -First 1
        Copy-Item "$($exe.DirectoryName)\*" $voz -Recurse -Force
    }

    Step 'Conferindo'
    Push-Location $Destino
    try { & $python -X utf8 -c "import faceid.desktop, faster_whisper, sounddevice, cv2; print('   tudo certo')" } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { throw 'A ilha não passou na conferência.' }
    Push-Location $Destino
    try { & $python -X utf8 -m faceid.programa } finally { Pop-Location }
    $programa = "$Destino\python\Ilha.exe"
    if (-not (Test-Path -LiteralPath $programa)) { $programa = "$Destino\python\pythonw.exe" }

    if (-not $SemIcones) {
        Step 'Criando os ícones na área de trabalho e no menu Iniciar'
        & "$Destino\faceid\installer\icones.ps1"
    }

    if (-not $SemIniciar) {
        Step 'Abrindo junto com o Windows'
        & "$Destino\faceid\installer\iniciar_com_windows.ps1"
    }
    if (-not $NaoAbrir) {
        Start-Process $programa '-X utf8 -m faceid.desktop' -WorkingDirectory $Destino
    }
    Write-Host "`nPronto! A ilha fica no topo da tela. A janela de contas abre sozinha na primeira vez." -ForegroundColor Green
    Write-Host 'Se fechar a ilha, abra de novo pelo ícone "Ilha" na área de trabalho ou no menu Iniciar.'
} catch {
    Write-Host "`nNão deu certo: $_" -ForegroundColor Red
    Write-Host 'Nada do Windows foi alterado. Você pode rodar o instalador de novo: ele continua de onde parou.'
    if ($abertos -and -not $NaoAbrir) {  # an update that failed must not leave the person without the island
        $programa = @("$Destino\python\Ilha.exe", "$Destino\python\pythonw.exe") | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
        if ($programa) { Start-Process $programa '-X utf8 -m faceid.desktop' -WorkingDirectory $Destino }
    }
    exit 1
} finally {
    Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
}
