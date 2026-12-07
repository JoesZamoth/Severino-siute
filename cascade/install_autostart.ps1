# Registra o plantão do Severino no logon do usuário atual (sem SYSTEM, sem admin).
$ErrorActionPreference = 'Stop'

$taskName = 'Thrive-Severino-Cascade'
$runner = 'C:\empresa\03-SERVICOS\cascade\start_always_on.cmd'
$userId = "$env:USERDOMAIN\$env:USERNAME"

if (-not (Test-Path -LiteralPath $runner)) {
    throw "Arquivo não encontrado: $runner"
}

$action = New-ScheduledTaskAction -Execute $runner -WorkingDirectory 'C:\empresa\03-SERVICOS'
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $userId
$principal = New-ScheduledTaskPrincipal -UserId $userId -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero)

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force -Description 'Severino plantão always-on: site, assistente, voz, wake word e estação PC na mesma máquina.'

Write-Host "Tarefa registrada: $taskName"
Write-Host "Para remover: powershell -NoProfile -ExecutionPolicy Bypass -File C:\empresa\03-SERVICOS\cascade\uninstall_autostart.ps1"
