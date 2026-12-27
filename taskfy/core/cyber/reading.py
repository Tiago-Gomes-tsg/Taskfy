"""Turns what the tools found into something a beginner can read: what it is, why it matters, what to do."""

from __future__ import annotations

import hashlib
import math
import re

from taskfy.core.cyber.protection import ORDER, Check

# port: (service, what it is and what an attacker sees in it, how to protect it, risky)
PORTS: dict[int, tuple[str, str, str, bool]] = {
    21: ("FTP", "Transfere arquivos sem criptografia: usuário e senha passam legíveis pela rede.", "Troque por SFTP.", True),
    22: ("SSH", "Terminal remoto criptografado. O ataque comum é testar senhas fracas.", "Entre com chave em vez de senha.", False),
    23: ("Telnet", "Terminal remoto sem criptografia. O botnet Mirai infectou câmeras e roteadores por aqui, usando senhas de fábrica.", "Desligue e use SSH.", True),
    25: ("SMTP", "Recebe e envia e-mail. Mal configurado, deixa qualquer um enviar mensagens por ele.", "Exija login para enviar.", False),
    53: ("DNS", "Traduz nomes em endereços. É normal no roteador. Mostra nomes internos quando mal configurado.", "Responda só à sua rede.", False),
    80: ("HTTP", "Página web sem criptografia. Quem estiver no caminho lê e muda o conteúdo.", "Use HTTPS.", False),
    110: ("POP3", "Leitura de e-mail sem criptografia.", "Use a versão criptografada, na porta 995.", True),
    135: ("RPC do Windows", "Ponto de encontro dos serviços do Windows. É normal num PC, mas só dentro da rede.", "Nunca deixe chegar à internet.", False),
    139: ("NetBIOS", "Compartilhamento antigo do Windows. Pode mostrar nome do PC e das pastas.", "Desligue NetBIOS se não usa aparelhos antigos.", False),
    143: ("IMAP", "Leitura de e-mail sem criptografia.", "Use a versão criptografada, na porta 993.", True),
    443: ("HTTPS", "Página web criptografada. O risco passa a ser o próprio site.", "Mantenha o site e o certificado em dia.", False),
    445: ("SMB", "Compartilhamento de arquivos do Windows. O WannaCry se espalhou por ela.", "Compartilhe só o necessário e nunca para a internet.", False),
    515: ("Impressora (LPD)", "Fila de impressão antiga, sem senha.", "Desligue no painel da impressora se não usa.", False),
    554: ("RTSP", "Vídeo ao vivo, quase sempre de uma câmera. Muitas saem de fábrica com senha conhecida.", "Troque a senha de fábrica.", True),
    631: ("IPP", "Impressão pela rede.", "Mantenha a impressora atualizada.", False),
    1433: ("SQL Server", "Banco de dados da Microsoft.", "Aceite só conexões do próprio servidor.", True),
    1883: ("MQTT", "Mensagens de casa inteligente. Sem senha, qualquer um na rede lê e envia comandos.", "Exija senha e criptografia.", True),
    2375: ("Docker sem senha", "Controle do Docker sem login. Quem alcança esta porta controla o computador todo.", "Desligue agora.", True),
    3000: ("Site em desenvolvimento", "Porta comum de programas em teste, como o OWASP Juice Shop.", "Deixe só no próprio PC enquanto testa.", False),
    3306: ("MySQL", "Banco de dados muito usado em sites.", "Aceite só conexões do próprio servidor.", True),
    3389: ("Área de Trabalho Remota", "Controle da tela do Windows. É um dos caminhos mais usados por ransomware.", "Desligue ou coloque atrás de uma VPN.", True),
    5000: ("UPnP ou site em teste", "Pode ser um aparelho de mídia ou um programa em desenvolvimento.", "Descubra qual programa abriu.", False),
    5357: ("Descoberta do Windows", "O PC se apresenta aos outros aparelhos da rede.", "É normal em rede particular.", False),
    5432: ("PostgreSQL", "Banco de dados.", "Aceite só conexões do próprio servidor.", True),
    5900: ("VNC", "Controle remoto de tela, muitas vezes com senha curta e sem criptografia.", "Use por dentro de uma VPN.", True),
    5938: ("TeamViewer", "Acesso remoto à tela. Golpistas pedem para a vítima instalar programas assim.", "Feche quando não usar e proteja com senha forte.", True),
    6379: ("Redis", "Banco em memória que por muito tempo vinha sem senha.", "Exija senha e aceite só o próprio servidor.", True),
    7070: ("AnyDesk", "Acesso remoto à tela, direto pela rede. Golpistas pedem para a vítima instalar programas assim.", "Feche quando não usar e proteja o acesso sem supervisão com senha forte.", True),
    8008: ("Chromecast ou web", "Costuma ser uma TV ou um Chromecast.", "Mantenha o aparelho atualizado.", False),
    8080: ("Web alternativa", "Outra página web: painel de aparelho, proxy ou site em teste.", "Troque a senha de fábrica do painel.", False),
    8443: ("HTTPS alternativo", "Painel web criptografado, comum em roteadores.", "Troque a senha de fábrica do painel.", False),
    9100: ("Impressora", "Recebe o que for enviado e imprime, sem senha.", "Deixe a impressora só na rede de casa.", False),
    9200: ("Elasticsearch", "Banco de busca. Sem senha, já causou muitos vazamentos.", "Exija senha.", True),
    27017: ("MongoDB", "Banco de dados. Versões antigas aceitavam qualquer um.", "Exija senha.", True),
    32400: ("Plex", "Servidor de filmes e músicas.", "Mantenha atualizado.", False),
    62078: ("iPhone ou iPad", "Sincronização de aparelhos da Apple.", "É normal nesses aparelhos.", False),
}
COMMON_PORTS = sorted(PORTS)
FIRST_PORTS = list(range(1, 1025))

STATES_LESSON = (
    "Para abrir uma conversa TCP, um lado envia SYN, o outro responde SYN-ACK e o primeiro confirma com ACK. "
    "Porta aberta completa os três passos. Fechada responde RST, um não. Filtrada não responde nada, o que "
    "costuma ser um firewall jogando o pacote fora."
)


def _sorted(checks: list[Check]) -> list[Check]:
    return sorted(checks, key=lambda check: ORDER[check.state])


def ports(result: dict) -> list[Check]:
    checks = []
    for item in result["ports"]:
        port = item["port"]
        name, meaning, advice, risky = PORTS.get(
            port, ("serviço desconhecido", "O número não diz qual programa é. O Nmap com -sV tenta descobrir.", "", False)
        )
        banner = f". Ele se apresentou como: {item['banner']}" if item.get("banner") else ""
        # Naming a version helps whoever looks for known flaws.
        checks.append(Check(f"port-{port}", f"Porta {port}", "warn" if risky else "unknown", f"{name}{banner}", meaning, advice))
    states = result["states"]
    text = f"{states['open']} aberta(s), {states['closed']} fechada(s), {states['filtered']} sem resposta"
    return [*_sorted(checks), Check("summary", "Resumo", "unknown", text, STATES_LESSON)]


def devices(found: list[dict], gateway: str = "") -> list[Check]:
    checks = []
    for item in found:
        name = item.get("name") or "sem nome"
        if item.get("own"):
            name += ", este computador"
        elif item["address"] == gateway:
            name += ", o roteador"
        if item.get("random"):
            why = "O endereço físico é inventado. Celulares e o Windows fazem isso para não serem seguidos de rede em rede."
        else:
            why = "Os três primeiros pares do endereço físico dizem o fabricante. Compare com a etiqueta do aparelho."
        hardware = f" ({item['hardware']})" if item.get("hardware") else ""
        checks.append(Check(f"device-{item['address']}", item["address"], "unknown", f"{name}{hardware}", why, "Não reconhece? Veja a lista no painel do roteador e troque a senha do Wi-Fi."))
    why = (
        "Usei ARP: o PC pergunta à rede quem tem cada endereço, e o dono responde com o endereço físico. Funciona "
        "mesmo com firewall, mas só dentro da própria rede. Celulares dormindo podem não responder."
    )
    return [*checks, Check("summary", "Resumo", "unknown", f"{len(found)} aparelho(s)", why)]


HEADERS = (
    ("strict-transport-security", "HSTS", "Obriga o navegador a usar sempre HTTPS. Sem ele, quem está na mesma rede pode tentar rebaixar a primeira visita para HTTP."),
    ("content-security-policy", "Content-Security-Policy", "Diz de onde a página pode carregar código. É a segunda barreira contra XSS, quando alguém consegue injetar um script."),
    ("x-content-type-options", "X-Content-Type-Options", "Impede o navegador de adivinhar o tipo de um arquivo e rodar como código algo enviado como imagem."),
    ("referrer-policy", "Referrer-Policy", "Controla quanto do endereço atual vai para o próximo site. Endereços podem carregar códigos e nomes."),
)


def site(facts: dict) -> list[Check]:
    headers = facts["headers"]
    checks = []
    if not facts["secure"]:
        target = facts.get("redirect", "")
        moved = target.startswith("https://")
        value = "leva para HTTPS" if moved else "não usa HTTPS"
        why = "Em HTTP tudo passa legível: páginas, senhas e cookies. O Wireshark mostra isso em segundos."
        checks.append(Check("https", "Criptografia", "ok" if moved else "bad", value, why, "" if moved else "Instale um certificado, por exemplo da Let's Encrypt."))
    else:
        version = facts.get("tls", "")
        why = "TLS é o que criptografa o HTTPS. As versões 1.0 e 1.1 foram aposentadas por falhas conhecidas."
        checks.append(Check("tls", "Versão do TLS", "ok" if version in {"TLSv1.2", "TLSv1.3"} else "bad", version or "desconhecida", why))
        checks.append(_certificate(facts.get("certificate") or {}))
    if 300 <= facts["status"] < 400 and facts.get("redirect"):
        why = "O site respondeu mandando para outro endereço. Os cabeçalhos abaixo são desta resposta, não da página final."
        checks.append(Check("redirect", "Desvio", "unknown", facts["redirect"], why, "Teste também o endereço de destino, se ele for seu."))
    for key, title, why in HEADERS:
        if key == "strict-transport-security" and not facts["secure"]:
            continue
        present = key in headers
        checks.append(Check(key, title, "ok" if present else "warn", "presente" if present else "ausente", why, "" if present else "Configure este cabeçalho no servidor."))
    framed = "x-frame-options" in headers or "frame-ancestors" in headers.get("content-security-policy", "")
    why = "Sem isso, outro site pode abrir a página dentro dele, invisível, e fazer você clicar sem saber. Chama-se clickjacking."
    checks.append(Check("frames", "Proteção contra molduras", "ok" if framed else "warn", "presente" if framed else "ausente", why, "" if framed else "Use frame-ancestors na Content-Security-Policy."))
    shown = [headers[key] for key in ("server", "x-powered-by") if key in headers]
    exposed = any(re.search(r"\d", value) for value in shown)
    why = "Dizer a versão ajuda quem procura falhas conhecidas (CVE) dela. Esconder não corrige a falha, só dá mais trabalho."
    checks.append(Check("server", "Programa do servidor", "warn" if exposed else "ok", ", ".join(shown) or "não informado", why, "Esconda a versão e mantenha o servidor atualizado." if exposed else ""))
    for cookie in facts["cookies"]:
        missing = [name for name, key in (("Secure", "secure"), ("HttpOnly", "httponly"), ("SameSite", "samesite")) if not cookie[key]]
        why = (
            "Secure só envia o cookie por HTTPS, HttpOnly o esconde de scripts e SameSite o segura em pedidos vindos "
            "de outros sites. Num cookie de login, a falta deles facilita roubar a conta."
        )
        checks.append(Check(f"cookie-{cookie['name']}", f"Cookie {cookie['name']}", "warn" if missing else "ok", f"sem {', '.join(missing)}" if missing else "com as três proteções", why))
    return _sorted(checks)


def _certificate(item: dict) -> Check:
    why = "O certificado prova que você fala com o site certo. Uma autoridade confiável assina, e ele tem prazo."
    if item.get("problem"):
        advice = "Em roteador ou laboratório é normal, porque eles assinam o próprio. Num site público, não prossiga."
        return Check("certificate", "Certificado", "warn", f"o Windows não confia: {item['problem']}", why, advice)
    days = item.get("days")
    if days is None:
        return Check("certificate", "Certificado", "unknown", "não foi possível ler", why)
    value = ", ".join(part for part in (item.get("issuer"), f"vale por {days} dias", item.get("key")) if part)
    return Check("certificate", "Certificado", "warn" if days < 15 else "ok", value, why, "Renove o certificado." if days < 15 else "")


COMMON_PASSWORDS = {"123456", "123456789", "12345678", "senha", "senha123", "password", "qwerty", "brasil", "flamengo", "corinthians", "admin", "abc123", "111111", "iloveyou", "mudar123"}
GUESSES_PER_SECOND = 1e10


def password(text: str) -> list[Check]:
    """An estimate for a password made at random. Words and dates fall much sooner."""
    alphabet = sum(size for pattern, size in ((r"[a-z]", 26), (r"[A-Z]", 26), (r"\d", 10), (r"[^a-zA-Z0-9]", 33)) if re.search(pattern, text))
    bits = len(text) * math.log2(alphabet) if alphabet else 0
    seconds = 2 ** min(bits, 1000) / 2 / GUESSES_PER_SECOND
    weak = text.lower() in COMMON_PASSWORDS or len(set(text)) <= 2
    state = "bad" if weak or bits < 50 else "warn" if bits < 72 else "ok"
    why = (
        "Entropia mede quantas tentativas seriam precisas se a senha fosse sorteada. A conta supõe 10 bilhões de "
        "tentativas por segundo, o que uma placa de vídeo faz com hashes fracos. Uma senha com nome, data ou "
        "palavra comum cai muito antes, num ataque de dicionário."
    )
    value = "está nas listas mais usadas" if weak else f"{bits:.0f} bits, até {_span(seconds)} se for sorteada"
    advice = "" if state == "ok" else "Use um gerenciador de senhas ou quatro ou mais palavras sorteadas."
    return [Check("strength", "Força", state, value, why, advice)]


def leaked(count: int) -> Check:
    why = (
        "O PC calcula o SHA-1 da senha e envia só os 5 primeiros caracteres. O serviço devolve centenas de finais "
        "possíveis, e a comparação é feita aqui. Assim ele não descobre a senha. A técnica se chama k-anonimato."
    )
    if count:
        times = f"{count:,}".replace(",", ".")
        return Check("leaked", "Vazamentos", "bad", f"apareceu {times} vez(es)", why, "Troque em todo lugar onde usou. Quem ataca testa primeiro essas senhas.")
    return Check("leaked", "Vazamentos", "ok", "não apareceu nos vazamentos conhecidos", why)


def sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8"), usedforsecurity=False).hexdigest()


def _span(seconds: float) -> str:
    for size, one, many in ((31_557_600 * 1e9, "", "bilhões de anos"), (31_557_600, "ano", "anos"), (86_400, "dia", "dias"), (3600, "hora", "horas"), (60, "minuto", "minutos")):
        if seconds >= size:
            amount = seconds / size
            if one == "" and amount >= 1000:
                return "mais tempo que a idade do universo"
            if amount < 1.5 and one:
                return f"1 {one}"
            return f"{amount:,.0f} {many}".replace(",", ".")
    return "menos de um minuto"


HASHES = (
    (r"\$2[aby]\$\d\d\$.{53}", "bcrypt", "Lento de propósito e com sal. É uma boa escolha para guardar senhas."),
    (r"\$argon2(id|i|d)\$.+", "Argon2", "Lento e pesado em memória. É a recomendação atual para senhas."),
    (r"[0-9a-fA-F]{32}", "MD5 ou NTLM", "MD5 está quebrado, e o NTLM guarda senhas do Windows sem sal. Os dois são rápidos demais para senhas."),
    (r"[0-9a-fA-F]{40}", "SHA-1", "Tem colisões conhecidas desde 2017. Não serve mais para assinaturas."),
    (r"[0-9a-fA-F]{64}", "SHA-256", "Bom para conferir arquivos. Sozinho é rápido demais para guardar senhas."),
    (r"[0-9a-fA-F]{128}", "SHA-512", "Bom para conferir arquivos. Sozinho é rápido demais para guardar senhas."),
)


def hash_kind(text: str) -> tuple[str, str]:
    for pattern, name, meaning in HASHES:
        if re.fullmatch(pattern, text.strip()):
            return name, meaning
    return "", ""


def file(name: str, digest: str, found: dict) -> list[Check]:
    why = (
        "Um hash é a impressão digital do arquivo: muda um bit, muda tudo. Compare com o que o site oficial "
        "publica para saber se o download chegou inteiro e sem troca."
    )
    checks = [Check("hash", f"SHA-256 de {name}", "unknown", digest, why)]
    status, signer = found.get("status", ""), found.get("signer", "")
    company = re.search(r'(?:^|, )(?:O|CN)=("[^"]+"|[^,]+)', signer)
    signed_by = company.group(1).strip('"') if company else ""
    why = "A assinatura digital diz quem fez o programa e prova que ninguém mexeu nele depois. Assinado não quer dizer seguro, mas dá um responsável."
    if status == "Valid":
        checks.append(Check("signature", "Assinatura", "ok", f"válida, de {signed_by}", why))
    elif status == "HashMismatch":
        checks.append(Check("signature", "Assinatura", "bad", "o arquivo mudou depois de assinado", why, "Não abra. Baixe de novo do site oficial."))
    elif status == "NotTrusted":
        checks.append(Check("signature", "Assinatura", "bad", "o Windows não confia em quem assinou", why, "Não abra. Baixe de novo do site oficial."))
    elif status in {"NotSigned", "UnknownError"}:
        checks.append(Check("signature", "Assinatura", "warn", "sem assinatura", why, "É comum em programas pequenos e documentos. Confira de onde veio."))
    else:
        state = "warn" if status else "unknown"
        checks.append(Check("signature", "Assinatura", state, "não foi possível confirmar", why))
    return checks


def connections(items: list[dict]) -> list[Check]:
    checks = []
    for item in items:
        name, meaning, _advice, risky = PORTS.get(item["port"] if item["listening"] else item["remote_port"], ("", "", "", False))
        if item["listening"]:
            reach = "aberta para a rede" if item["exposed"] else "só para este PC"
            value = f"espera contato na porta {item['port']}{f' ({name})' if name else ''}, {reach}"
            why = meaning or "Um programa pediu ao Windows para receber conversas nesta porta."
            checks.append(Check("connection", item["program"], "warn" if item["exposed"] and risky else "unknown", value, why))
        else:
            value = f"conversa com {item['remote']} na porta {item['remote_port']}{f' ({name})' if name else ''}"
            why = "Um programa que você não conhece conversando com um endereço estranho o tempo todo é o que se procura num PC infectado."
            checks.append(Check("connection", item["program"], "unknown", value, why))
    return _sorted(checks)
