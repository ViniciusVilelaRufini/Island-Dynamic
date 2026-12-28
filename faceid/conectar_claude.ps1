# Opened by the "Conectar contas" window: installs Claude Code if it is missing and opens its own sign-in page.
$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'Conectar o Claude'
function Find-Claude {
    $found = @("$env:USERPROFILE\.local\bin\claude.exe") + @(
        '.antigravity-ide', '.antigravity', '.vscode', '.cursor' | ForEach-Object {
            "$env:USERPROFILE\$_\extensions\anthropic.claude-code-*\resources\native-binary\claude.exe" })
    Get-Item $found -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
}
try {
    $claude = Find-Claude
    if (-not $claude) {
        Write-Host 'O Claude Code, da Anthropic, ainda não está neste PC.' -ForegroundColor Cyan
        Write-Host 'Ele será baixado do site oficial: https://claude.ai/install.ps1'
        if ((Read-Host 'Digite S e aperte Enter para instalar') -notmatch '^\s*s') { exit 0 }
        Invoke-RestMethod https://claude.ai/install.ps1 | Invoke-Expression
        $claude = Find-Claude
        if (-not $claude) { throw 'A instalação não terminou. Tente de novo.' }
    }
    Write-Host "`nO navegador vai abrir. Entre com a sua conta do Claude e volte aqui." -ForegroundColor Cyan
    & $claude.FullName auth login
    if ($LASTEXITCODE -ne 0) { throw 'O login não terminou.' }
    Write-Host "`nPronto! O Claude está conectado. Pode fechar esta janela." -ForegroundColor Green
} catch {
    Write-Host "`n$_" -ForegroundColor Red
}
[void](Read-Host 'Aperte Enter para fechar')
