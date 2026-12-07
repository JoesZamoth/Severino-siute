# Remove o plantão automático do Severino.
$ErrorActionPreference = 'Stop'
$taskName = 'Thrive-Severino-Cascade'
Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
Write-Host "Tarefa removida (se existia): $taskName"
