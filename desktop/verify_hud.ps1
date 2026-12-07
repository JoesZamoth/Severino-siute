# Verificação rápida do painel: compila os três fontes em memória, sem gravar .exe.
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

$references = @(
    'System.Windows.Forms',
    'System.Drawing',
    'System.Net.Http',
    'System.Web.Extensions',
    'System.Core'
)

Add-Type -TypeDefinition $code -ReferencedAssemblies $references -Language CSharp -ErrorAction Stop
Write-Output 'COMPILACAO OK: SeverinoTray.cs + SeverinoHud.cs + SeverinoCommand.cs'
