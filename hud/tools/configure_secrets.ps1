# Configura segredos da Fase 3 no escopo do usuario, sem gravar em config.json.
# Uso: powershell -ExecutionPolicy Bypass -File tools\configure_secrets.ps1

$ErrorActionPreference = 'Stop'

function Set-UserEnv([string]$name, [string]$value) {
    if ([string]::IsNullOrWhiteSpace($value)) { return }
    [Environment]::SetEnvironmentVariable($name, $value, 'User')
    [Environment]::SetEnvironmentVariable($name, $value, 'Process')
}

function Read-Masked([string]$prompt) {
    $secure = Read-Host $prompt -AsSecureString
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        [Runtime.InteropServices.Marshal]::PtrToStringUni($pointer)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
    }
}

Write-Host 'S.E.V.E.R.I.N.O. — segredos da Fase 3 (nao aparecem na HUD)'
Write-Host 'Gmail: use o usuario e um APP PASSWORD do Google, nunca a senha normal.'
$user = Read-Host 'SEVERINO_GMAIL_USER (ENTER mantem o atual)'
Set-UserEnv 'SEVERINO_GMAIL_USER' $user

$password = Read-Masked 'SEVERINO_GMAIL_APP_PASSWORD (ENTER mantem o atual)'
Set-UserEnv 'SEVERINO_GMAIL_APP_PASSWORD' $password

Write-Host 'Agenda: cole a URL secreta do .ics ou um caminho local.'
$agenda = Read-Masked 'SEVERINO_ICS_URL / SEVERINO_ICS_PATH (ENTER mantem o atual)'
if (-not [string]::IsNullOrWhiteSpace($agenda)) {
    if ($agenda -match '^[a-zA-Z]:\\' -or $agenda.StartsWith('\\')) {
        Set-UserEnv 'SEVERINO_ICS_PATH' $agenda
    } else {
        Set-UserEnv 'SEVERINO_ICS_URL' $agenda
    }
}

Write-Host 'Pronto. Reinicie a HUD para aplicar. Nada foi escrito em config.json.'
