# Mostra os cabeçalhos de segurança que um site envia, com um pedido comum de navegador.
import urllib.error
import urllib.request

PROCURADOS = {
    "Strict-Transport-Security": "obriga o uso de HTTPS",
    "Content-Security-Policy": "limita de onde a página carrega código",
    "X-Content-Type-Options": "impede o navegador de adivinhar o tipo do arquivo",
    "X-Frame-Options": "impede que outro site abra a página dentro dele",
    "Referrer-Policy": "controla o que o próximo site fica sabendo",
}

endereco = input("Endereço de um site seu ou de laboratório (Enter para o Site de treino, http://127.0.0.1:3100): ").strip()
endereco = endereco or "http://127.0.0.1:3100"
if not endereco.startswith(("http://", "https://")):
    endereco = "https://" + endereco

pedido = urllib.request.Request(endereco, headers={"User-Agent": "Estudo de seguranca"})
try:
    resposta = urllib.request.urlopen(pedido, timeout=10)
except urllib.error.HTTPError as erro:
    resposta = erro  # Uma página de erro também traz cabeçalhos.
except OSError as erro:
    raise SystemExit(f"\nO site não respondeu: {erro}\nSe for um laboratório, ligue em Cibersegurança, Laboratório.") from None
with resposta:
    print(f"\nResposta {resposta.status} de {resposta.url}\n")
    for nome, papel in PROCURADOS.items():
        valor = resposta.headers.get(nome)
        print(f"{'TEM  ' if valor else 'FALTA'} {nome}: {papel}")
        if valor:
            print(f"      {valor[:100]}")

print("\nPara praticar: troque PROCURADOS por resposta.headers.items() e veja todos.")
