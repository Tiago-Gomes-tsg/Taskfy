# Mostra as tentativas de entrar neste PC que falharam nos últimos 7 dias. Precisa de administrador.
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$admin = ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Write-Host 'O registro de segurança só abre para administradores. Abra o PowerShell como administrador e rode:'
    Write-Host "  & '$PSCommandPath'"
    return
}

# O evento 4625 é "falha ao fazer logon". Muitas seguidas, de um mesmo endereço, sugerem alguém testando senhas.
$filtro = @{ LogName = 'Security'; Id = 4625; StartTime = (Get-Date).AddDays(-7) }
$eventos = Get-WinEvent -FilterHashtable $filtro -ErrorAction SilentlyContinue
if (-not $eventos) { Write-Host 'Nenhuma tentativa falhou.'; return }

$eventos | ForEach-Object {
    $dados = @{}
    ([xml]$_.ToXml()).Event.EventData.Data | ForEach-Object { $dados[$_.Name] = $_.'#text' }
    [PSCustomObject]@{ Quando = $_.TimeCreated; Conta = $dados.TargetUserName; Origem = $dados.IpAddress }
} | Format-Table -AutoSize

Write-Host 'Para praticar: troque 4625 por 4624 e veja os logons que deram certo.'
