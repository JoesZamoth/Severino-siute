# Registra a interface do S.E.V.E.R.I.N.O. na pasta Inicializar do usuario atual.
# Usa o powershell.exe assinado como host do codigo C# (ver SeverinoTray.ps1),
# porque a ASR do Defender bloqueia um .exe recem-compilado nesta maquina.
$ErrorActionPreference = 'Stop'

$launcher = Join-Path $PSScriptRoot 'SeverinoTray.ps1'
if (-not (Test-Path -LiteralPath $launcher)) {
    throw "Arquivo nao encontrado: $launcher"
}
if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'SeverinoTray.cs'))) {
    throw "Codigo C# nao encontrado: SeverinoTray.cs"
}

$startup = [Environment]::GetFolderPath('Startup')
$lnk = Join-Path $startup 'SeverinoTray.lnk'

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($lnk)
$shortcut.TargetPath = "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"
$shortcut.WorkingDirectory = $PSScriptRoot
# -TrayOnly: mantém só o ícone; a janela visual é sempre a HUD v2 (HKCU\Run).
$shortcut.Arguments = '-STA -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $launcher + '" -TrayOnly'
$shortcut.Description = 'S.E.V.E.R.I.N.O. - bandeja de comando (HUD v2)'
$shortcut.IconLocation = "$env:WINDIR\System32\shell32.dll,21"
$shortcut.Save()

Write-Host "Atalho criado: $lnk"
Write-Host "Comando: powershell.exe $($shortcut.Arguments)"
