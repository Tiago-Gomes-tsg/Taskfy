# Verifica quais portas de um aparelho seu estão abertas, uma por uma, para você ver como funciona.
import ipaddress
import socket

PORTAS = {22: "SSH", 23: "Telnet", 53: "DNS", 80: "HTTP", 139: "NetBIOS", 443: "HTTPS", 445: "SMB", 3389: "RDP", 8080: "HTTP"}


def testar(endereco, porta):
    # socket.AF_INET = IPv4. SOCK_STREAM = TCP, o protocolo que confirma cada passo da conversa.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as conexao:
        # O Windows insiste por uns 2 segundos antes de aceitar um não. Com menos, fechada parece sem resposta.
        conexao.settimeout(3)
        try:
            conexao.connect((endereco, porta))  # Aqui acontece SYN, SYN-ACK e ACK.
            return "aberta"
        except ConnectionRefusedError:
            return "fechada"  # O aparelho respondeu RST: não há programa nessa porta.
        except OSError:
            return "sem resposta"  # Um firewall costuma descartar o pacote em silêncio.


alvo = input("Endereço de um aparelho seu (Enter para este PC): ").strip() or "127.0.0.1"
try:
    particular = ipaddress.ip_address(alvo).is_private
except ValueError:
    raise SystemExit("Isso não é um endereço. Use algo como 192.168.0.1.") from None
if not particular:
    raise SystemExit("Este script é só para a sua rede. O endereço precisa ser particular, como 192.168.0.1.")
if alvo != "127.0.0.1" and input("Esse aparelho é seu ou você tem autorização? (sim/não) ").strip().lower() != "sim":
    raise SystemExit("Então paramos aqui.")

for porta, nome in PORTAS.items():
    print(f"{porta:>5}  {nome:<8} {testar(alvo, porta)}")

print("\nPara praticar: adicione outra porta em PORTAS e salve o arquivo.")
