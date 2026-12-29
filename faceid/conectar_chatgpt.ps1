# Opened by the "Conectar contas" window: installs Codex, from OpenAI, if it is missing and opens its own sign-in page.
$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'Conectar o ChatGPT'
function Find-Codex {
    $found = @("$env:LOCALAPPDATA\Programs\OpenAI\Codex\bin\codex.exe", "$env:LOCALAPPDATA\OpenAI\Codex\bin\*\codex.exe") + @(
        '.antigravity-ide', '.antigravity', '.vscode', '.cursor' | ForEach-Object {
            "$env:USERPROFILE\$_\extensions\openai.chatgpt-*\bin\windows-x86_64\codex.exe" })
    Get-Item $found -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
}
try {
    $codex = Find-Codex
    if (-not $codex) {
        Write-Host 'O ChatGPT entra na ilha pelo Codex, programa oficial da OpenAI, que ainda não está neste PC.' -ForegroundColor Cyan
        Write-Host 'Ele será baixado do site oficial (cerca de 200 MB): https://chatgpt.com/codex/install.ps1'
        if ((Read-Host 'Digite S e aperte Enter para instalar') -notmatch '^\s*s') { exit 0 }
        $env:CODEX_NON_INTERACTIVE = '1'
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -Command 'irm https://chatgpt.com/codex/install.ps1 | iex'
        $codex = Find-Codex
        if (-not $codex) { throw 'A instalação não terminou. Tente de novo.' }
    }
    Write-Host "`nO navegador vai abrir. Entre com a sua conta do ChatGPT e volte aqui." -ForegroundColor Cyan
    & $codex.FullName login
    if ($LASTEXITCODE -ne 0) { throw 'O login não terminou.' }
    Write-Host "`nPronto! O ChatGPT está conectado. Na ilha, em Contas, clique em Usar. Pode fechar esta janela." -ForegroundColor Green
} catch {
    Write-Host "`n$_" -ForegroundColor Red
}
[void](Read-Host 'Aperte Enter para fechar')
