# Abre a porta 8080 somente para a sub-rede local. Exige administrador.
$ErrorActionPreference = 'Stop'
$rule = 'Thrive Cascade (LAN 8080)'
$subnet = (Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -like '192.168.*' -and $_.IPAddress -notlike '169.254.*' } |
    Select-Object -First 1).IPAddress

if (-not $subnet) { throw 'Nenhum IP privado 192.168.x.x encontrado.' }
$rede = $subnet.Substring(0, $subnet.LastIndexOf('.')) + '.0/24'

$existente = Get-NetFirewallRule -DisplayName $rule -ErrorAction SilentlyContinue
if ($existente) {
    Remove-NetFirewallRule -DisplayName $rule
}

New-NetFirewallRule -DisplayName $rule -Direction Inbound -Protocol TCP -LocalPort 8080 -RemoteAddress $rede -Action Allow -Profile Private | Out-Null
Write-Host "Regra de firewall criada: $rule -> $rede"
Write-Host "No celular (mesmo Wi-Fi): http://$subnet`:8080/"
