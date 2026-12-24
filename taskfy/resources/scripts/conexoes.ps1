# Lista com quem os programas deste PC estão conversando agora.
Get-NetTCPConnection -State Established |
    Where-Object { $_.RemoteAddress -notin '127.0.0.1', '::1' } |
    ForEach-Object {
        [PSCustomObject]@{
            Programa = (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName
            Destino  = $_.RemoteAddress
            Porta    = $_.RemotePort
        }
    } |
    Sort-Object Programa, Destino -Unique |
    Format-Table -AutoSize

Write-Host 'Para praticar: troque Established por Listen e veja quem espera contato.'
