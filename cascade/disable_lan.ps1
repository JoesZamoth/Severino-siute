# Fecha o acesso pela rede local. Exige administrador.
$ErrorActionPreference = 'Stop'
$rule = 'Thrive Cascade (LAN 8080)'
Remove-NetFirewallRule -DisplayName $rule -ErrorAction SilentlyContinue
Write-Host "Regra removida (se existia): $rule"
