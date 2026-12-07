# Remove o atalho da interface do S.E.V.E.R.I.N.O. da pasta Inicializar.
$ErrorActionPreference = 'Stop'

$startup = [Environment]::GetFolderPath('Startup')
$lnk = Join-Path $startup 'SeverinoTray.lnk'

if (Test-Path -LiteralPath $lnk) {
    Remove-Item -LiteralPath $lnk -Force
    Write-Host "Atalho removido: $lnk"
}
else {
    Write-Host "Nenhum atalho encontrado: $lnk"
}
