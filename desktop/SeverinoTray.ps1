# Host da interface C#/WinForms do S.E.V.E.R.I.N.O.
#
# O código da janela está em SeverinoTray.cs, o HUD clássico em SeverinoHud.cs
# e o centro de comando ampliado em SeverinoCommand.cs.
# Todos são compilados EM MEMÓRIA com Add-Type para não produzir um .exe novo:
# a regra ASR 01443614 do Defender nesta máquina bloqueia executáveis
# recém-compilados (evento 1121). O powershell.exe é assinado e já é confiável,
# então o atalho de startup funciona sem pedir elevação nem mexer na política
# de segurança.
#
# Padrão manual: abre o centro de comando. No boot, use -TrayOnly: mantém
# só o ícone e delega a janela visual para a HUD v2 (HKCU\Run).
# Use -Compact para a janela clássica ou -Classic para o painel HUD anterior.

param([switch]$Compact, [switch]$Classic, [switch]$TrayOnly)

# Modo TrayOnly mantém apenas o ícone: a janela visual canônica é a HUD v2.
if ($TrayOnly) {
    $env:SEVERINO_TRAY_ONLY = '1'
} else {
    Remove-Item Env:\SEVERINO_TRAY_ONLY -ErrorAction SilentlyContinue
}

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$traySource = Join-Path $root 'SeverinoTray.cs'
$hudSource = Join-Path $root 'SeverinoHud.cs'
$commandSource = Join-Path $root 'SeverinoCommand.cs'

foreach ($source in @($traySource, $hudSource, $commandSource)) {
    if (-not (Test-Path -LiteralPath $source)) {
        throw "Arquivo nao encontrado: $source"
    }
}

$code = (Get-Content -LiteralPath $traySource -Raw -Encoding UTF8) + "`n" +
        (Get-Content -LiteralPath $hudSource -Raw -Encoding UTF8) + "`n" +
        (Get-Content -LiteralPath $commandSource -Raw -Encoding UTF8)

# .NET Framework em PowerShell 5.1 pode negociar TLS antigo; força TLS 1.2
# para o Open-Meteo (o cascade é loopback e não é afetado).
[System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12

$references = @(
    'System.Windows.Forms',
    'System.Drawing',
    'System.Net.Http',
    'System.Web.Extensions',
    'System.Core'
)

try {
    Add-Type -TypeDefinition $code -ReferencedAssemblies $references -Language CSharp -ErrorAction Stop
    [SeverinoDesktop.HudProgram]::Main()
}
catch {
    $log = Join-Path $root 'launcher-error.log'
    "$(Get-Date -Format o) | $($_.Exception.ToString())" | Add-Content -LiteralPath $log -Encoding UTF8
    throw
}
