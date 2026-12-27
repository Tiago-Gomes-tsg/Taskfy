"""The study side: a path to follow, training places, programs and words to learn."""

from __future__ import annotations

from dataclasses import dataclass

RULES = (
    "Teste só o que é seu, o que o dono autorizou por escrito ou o que foi feito para treino. No Brasil, invadir "
    "aparelho dos outros é crime, pelo artigo 154-A do Código Penal, mesmo sem causar dano."
)


@dataclass(frozen=True)
class Question:
    text: str
    options: tuple[str, ...]
    right: int
    why: str


@dataclass(frozen=True)
class Lesson:
    key: str
    title: str
    about: str
    practice: tuple[str, ...]
    links: tuple[tuple[str, str], ...]
    ideas: tuple[str, ...]
    questions: tuple[Question, ...]
    # Where to practise inside Taskfy: "lab", or a tab or a Pentest tool of the Security page.
    place: str


LESSONS = (
    Lesson(
        "network", "1. Como a rede funciona",
        "Endereços, portas, TCP, UDP e DNS. Quase tudo em segurança é entender uma conversa entre dois computadores e "
        "achar onde ela confia demais.",
        ("Em Segurança, Pentest, use Descobrir aparelhos na sua rede e ache cada aparelho da sua casa.",
         "Veja Conexões deste PC e escolha três programas para descobrir com quem conversam."),
        (("Livro do Nmap", "https://nmap.org/book/toc.html"),),
        ("IP é o endereço do aparelho na rede. A porta diz com qual programa dele você quer falar.",
         "TCP confirma a entrega e a ordem. UDP só envia, por isso serve para chamadas, jogos e DNS.",
         "DNS troca um nome, como exemplo.com, pelo endereço IP. O ARP troca o IP pelo endereço físico dentro da rede.",
         "127.0.0.1 é sempre o próprio computador. O que só escuta ali não é alcançado pela rede."),
        (
            Question(
                "Um programa escuta em 127.0.0.1:8080. Quem consegue abrir?",
                ("Qualquer aparelho do Wi-Fi", "Só este computador", "Qualquer pessoa na internet"),
                1, "127.0.0.1 é o próprio aparelho. Para a rede alcançar, ele precisaria escutar em 0.0.0.0 ou no IP da rede.",
            ),
            Question(
                "O que o DNS faz?",
                ("Cifra a conexão", "Distribui endereços IP aos aparelhos", "Descobre o IP de um nome"),
                2, "Quem distribui endereços é o DHCP, e quem cifra é o TLS.",
            ),
        ),
        "discover",
    ),
    Lesson(
        "traffic", "2. Olhar o tráfego",
        "Capturar pacotes mostra a diferença entre o que você acha que o programa envia e o que ele envia mesmo.",
        ("Instale o Wireshark, capture a sua própria conexão e use o filtro dns.",
         "Abra um site em HTTP e outro em HTTPS e compare o que dá para ler com o filtro http ou tls.",
         "Sem instalar nada: ligue o Site de treino em Laboratório, rode curl.exe -v http://127.0.0.1:3100 no terminal e "
         "separe o que foi pedido do que foi respondido."),
        (("Manual do Wireshark", "https://www.wireshark.org/docs/wsug_html_chunked/"),),
        ("Cada pacote tem camadas: endereço físico, IP, TCP ou UDP e, por dentro, o conteúdo do programa.",
         "Em HTTP o conteúdo passa aberto: quem está no caminho lê páginas, senhas e cookies.",
         "Em HTTPS o conteúdo vai cifrado, mas quem está no caminho ainda vê o IP e costuma ver o nome do site.",
         "Capture só a sua conexão. Ler o tráfego dos outros sem autorização é interceptação, e é crime."),
        (
            Question(
                "Num site HTTPS, o que quem está no mesmo caminho ainda costuma ver?",
                ("O nome do site", "A senha digitada", "O texto da página"),
                0, "O nome costuma aparecer no DNS e no início do TLS. Senha e página vão cifradas.",
            ),
        ),
        "connections",
    ),
    Lesson(
        "scan", "3. Reconhecimento e varredura",
        "Antes de testar, o profissional descobre o que existe: aparelhos, portas, serviços e versões. Essa lista é a "
        "superfície de ataque.",
        ("Verifique as portas do seu roteador e explique para que serve cada uma.",
         "Repita com o Nmap e compare. Veja o que a opção -sV acrescenta."),
        (("Livro do Nmap", "https://nmap.org/book/toc.html"), ("MITRE ATT&&CK", "https://attack.mitre.org/")),
        ("Aberta: um programa aceitou. Fechada: o aparelho respondeu que não há ninguém. Filtrada: ninguém respondeu.",
         "Porta aberta não é falha. É um programa a mais para conhecer, atualizar ou desligar.",
         "A versão importa porque falhas conhecidas, os CVEs, valem para versões certas.",
         "Varredura faz barulho: aparece em registros e pode derrubar aparelho frágil. Por isso se combina antes."),
        (
            Question(
                "Você achou a porta 445 aberta num PC. O que isso prova?",
                ("Que ele foi invadido", "Que há um serviço de compartilhamento respondendo", "Que o firewall está desligado"),
                1, "A 445 é o compartilhamento de arquivos do Windows. Falta saber quem alcança, a versão e a configuração.",
            ),
            Question(
                "Uma porta não respondeu nada. O mais provável é:",
                ("Um firewall descartou o pedido", "O programa está aberto e ocupado", "A porta não existe"),
                0, "Uma porta fechada costuma responder com RST. O silêncio indica filtro ou pacote perdido.",
            ),
        ),
        "ports",
    ),
    Lesson(
        "web", "4. Como a web funciona",
        "Pedidos, respostas, cabeçalhos, cookies e sessões. Sem isso as falhas web parecem mágica.",
        ("Use Analisar site num site seu ou no Site de treino, em http://127.0.0.1:3100, e leia cada cabeçalho.",
         "Rode o script cabecalhos.py e mude uma linha para mostrar outro cabeçalho."),
        (("HTTP na MDN", "https://developer.mozilla.org/pt-BR/docs/Web/HTTP"),),
        ("O navegador pede (GET, POST) e o servidor responde com um código: 200 certo, 302 vá para outro lugar, 403 proibido, 404 não existe.",
         "O HTTP não tem memória. O cookie é o crachá que o navegador mostra a cada pedido.",
         "Tudo o que sai do navegador pode ser mudado por quem o usa: endereço, campo escondido, cookie e cabeçalho.",
         "Cabeçalhos de segurança são ordens ao navegador. Eles reduzem o estrago, mas não consertam a falha do site."),
        (
            Question(
                "Um site guarda papel=cliente num cookie e confia nele. Qual é o problema?",
                ("Cookies expiram", "O usuário pode trocar o valor", "O cookie ocupa espaço"),
                1, "O que está no navegador pertence a quem o usa. O papel deve ficar no servidor, ligado à sessão.",
            ),
        ),
        "site",
    ),
    Lesson(
        "owasp", "5. Falhas web mais comuns",
        "Injeção de SQL, XSS, controle de acesso quebrado e as outras do OWASP Top 10. Aqui começa a prática de ataque, "
        "sempre em laboratório.",
        ("Resolva os cinco desafios do Site de treino, em Laboratório. Depois troque para a versão corrigida e repita.",
         "Ligue o Juice Shop no Laboratório e ache a página de pontuação, que está escondida.",
         "Faça as lições de injeção do WebGoat, que explicam antes de pedir."),
        (("OWASP Top 10", "https://owasp.org/www-project-top-ten/"), ("Academia da PortSwigger", "https://portswigger.net/web-security")),
        ("Injeção: o texto do usuário vira comando. A defesa é separar dado de comando, com consultas parametrizadas.",
         "XSS: o texto do usuário vira código na página de outra pessoa. A defesa é escapar na hora de mostrar.",
         "Controle de acesso quebrado: o site mostra um dado sem conferir se é seu. A defesa é conferir o dono em cada pedido.",
         "O método é sempre o mesmo: ache onde você controla um valor, mude, observe a resposta e explique por que mudou."),
        (
            Question(
                "Trocar /pedido?id=3 por /pedido?id=1 mostrou o pedido de outra pessoa. Que falha é essa?",
                ("Injeção de SQL", "XSS", "Controle de acesso quebrado"),
                2, "O comando do banco funcionou como previsto. Faltou conferir se o pedido é de quem pediu. O nome comum é IDOR.",
            ),
            Question(
                "Qual é a melhor defesa contra injeção de SQL?",
                ("Bloquear a palavra SELECT", "Consultas parametrizadas", "Esconder a mensagem de erro"),
                1, "Listas de palavras proibidas são contornadas. Com parâmetros, o texto nunca vira comando.",
            ),
        ),
        "lab",
    ),
    Lesson(
        "secrets", "6. Senhas, hashes e criptografia",
        "Como senhas são guardadas, por que sal e lentidão importam e o que muda entre codificar, cifrar e gerar hash.",
        ("Teste senhas inventadas em Testar senha e veja o que mais aumenta a força: tamanho ou símbolo.",
         "Rode o script hashes.py e compare o tempo do SHA-256 com o do PBKDF2."),
        (("CyberChef", "https://gchq.github.io/CyberChef/"), ("Guias da OWASP", "https://cheatsheetseries.owasp.org/")),
        ("Codificar, como Base64, só muda o formato: qualquer um desfaz. Não protege nada.",
         "Cifrar esconde e volta com a chave. O problema vira guardar a chave.",
         "Hash não volta. Para conferir uma senha, calcula-se de novo e compara.",
         "Senha pede hash lento e com sal. SHA-256 sozinho é rápido demais: uma placa de vídeo testa bilhões por segundo."),
        (
            Question(
                "Um banco vazado traz c3VjbzEyMw==. O que é o mais provável?",
                ("Um hash SHA-256", "Texto em Base64", "Texto cifrado com AES"),
                1, "O == no fim é típico do Base64. Decodificado, dá suco123. Um SHA-256 teria 64 caracteres hexadecimais.",
            ),
            Question(
                "Para que serve o sal?",
                ("Deixar o hash secreto", "Fazer senhas iguais terem hashes diferentes", "Permitir recuperar a senha"),
                1, "O sal nem precisa ser secreto. Ele obriga a atacar uma conta por vez.",
            ),
        ),
        "password",
    ),
    Lesson(
        "defense", "7. Defesa e registros",
        "Quem defende reduz o que está exposto, registra o que acontece e percebe o que foge do normal.",
        ("Resolva um ponto de atenção em Segurança, Proteção, e analise de novo.",
         "Faça os exercícios de Segurança, Defesa: ache um segredo no código, uma biblioteca com falha e uma mensagem falsa.",
         "Rode o script logons_falhos.ps1 como administrador e explique cada tentativa."),
        (("Cartilha do CERT.br", "https://cartilha.cert.br/"), ("Sysinternals", "https://learn.microsoft.com/sysinternals/")),
        ("Menos exposto é mais seguro: desligue o serviço que não usa antes de pensar em protegê-lo.",
         "Defesa em camadas: atualização, privilégio mínimo, segundo fator e backup. Uma falha sozinha não basta.",
         "Sem registro não há como saber o que aconteceu. No Windows, 4624 é logon que deu certo e 4625 é o que falhou.",
         "Um incidente tem ordem: conter, entender, limpar, recuperar e aprender. Guarde as provas antes de apagar."),
        (
            Question(
                "Há 300 eventos 4625 em dez minutos, do mesmo endereço, em contas diferentes. O que sugere?",
                ("Alguém testando senhas", "Alguém que esqueceu a senha", "Um disco com defeito"),
                0, "Quem esquece a senha erra poucas vezes e na própria conta. Muitas contas em pouco tempo indica ataque.",
            ),
        ),
        "protection",
    ),
    Lesson(
        "report", "8. Relatório",
        "O que o cliente recebe de um pentest é o relatório: o que foi achado, como repetir, o impacto e como corrigir.",
        ("Escolha uma falha que você explorou no Site de treino e escreva: descrição, passos, impacto e correção.",
         "Peça a alguém para repetir a falha só com o seu texto."),
        (("OWASP Top 10", "https://owasp.org/www-project-top-ten/"),),
        ("Cada achado precisa de título, onde está, passos para repetir, prova, impacto, gravidade e correção.",
         "Gravidade junta facilidade e estrago. O CVSS dá uma nota de 0 a 10 para comparar.",
         "Mostre o mínimo que prova a falha. Não copie dados de pessoas, e cubra o que aparecer.",
         "Comece com um resumo que alguém sem formação técnica entenda, porque é essa pessoa que decide o conserto."),
        (
            Question(
                "Você achou uma lista de clientes exposta. O que põe no relatório?",
                ("A lista inteira, como prova", "Uma linha com os dados cobertos e os passos", "Só a frase: o site é inseguro"),
                1, "Basta provar e permitir repetir. Copiar todos os dados cria um segundo vazamento.",
            ),
        ),
        "history",
    ),
)


@dataclass(frozen=True)
class Challenge:
    key: str
    title: str
    goal: str
    hint: str
    lesson: str


# The flaws of the training site, in taskfy/integrations/cyber/practice.py.
CHALLENGES = (
    Challenge("recon", "A página esquecida", "ache uma página que não está no menu.",
              "Sites costumam dizer aos buscadores o que não mostrar, num arquivo chamado robots.txt.",
              "Esconder não é proteger. O que não deve ser aberto precisa sair do ar ou pedir login."),
    Challenge("idor", "O pedido dos outros", "leia o pedido da dona da lanchonete.",
              "Olhe o endereço de Meu pedido. O que acontece se o número mudar?",
              "O site mostrou sem conferir o dono. A correção compara o dono do pedido com quem está logado."),
    Challenge("cookie", "O crachá falso", "entre na cozinha.",
              "Abra Cozinha, aperte F12 e procure os cookies em Aplicativo ou Armazenamento. O cookie treino_papel diz "
              "quem você é. O valor que você quer é o nome da página.",
              "O site acreditou no navegador. A correção guarda o papel no servidor."),
    Challenge("sqli", "Entrar sem senha", "entre como dona sem saber a senha.",
              "O site mostra o comando que montou. Uma aspa simples fecha o texto, e dois traços transformam o resto em "
              "comentário.",
              "O nome digitado virou comando. A correção envia o comando e os valores separados."),
    Challenge("xss", "A busca que obedece", "faça a página de busca rodar um script seu.",
              "A busca repete o que você digitou. Tente primeiro <b>oi</b> e, se ficar em negrito, use a etiqueta script com "
              "um alert dentro.",
              "O texto virou código. A correção escapa os sinais < e > antes de mostrar."),
)

TRAINING = (
    ("OverTheWire", "Jogos por terminal, do zero. Comece pelo Bandit.", "https://overthewire.org/wargames/"),
    ("Academia da PortSwigger", "Aulas e laboratórios de falhas web, de graça.", "https://portswigger.net/web-security"),
    ("TryHackMe", "Trilhas guiadas no navegador. Parte é paga.", "https://tryhackme.com"),
    ("picoCTF", "Competição para iniciantes, com desafios abertos o ano todo.", "https://picoctf.org"),
    ("Hack The Box Academy", "Mais avançado. Parte é paga.", "https://academy.hackthebox.com"),
)


@dataclass(frozen=True)
class Program:
    key: str
    name: str
    about: str
    page: str
    paths: tuple[str, ...]


PROGRAMS = (
    Program("nmap", "Nmap", "O varredor de rede mais usado. Descobre portas, serviços e versões.",
            "https://nmap.org/download.html", ("nmap.exe", r"%ProgramFiles(x86)%\Nmap\nmap.exe", r"%ProgramFiles%\Nmap\nmap.exe")),
    Program("wireshark", "Wireshark", "Mostra cada pacote que passa pela sua placa de rede.",
            "https://www.wireshark.org/download.html", (r"%ProgramFiles%\Wireshark\Wireshark.exe",)),
    Program("zap", "ZAP", "Fica entre o navegador e o site e aponta falhas. É livre e bom para começar.",
            "https://www.zaproxy.org/download/", (r"%ProgramFiles%\ZAP\Zed Attack Proxy\ZAP.exe",)),
    Program("burp", "Burp Suite Community", "O mesmo papel do ZAP. É o mais usado no mercado.",
            "https://portswigger.net/burp/communitydownload",
            (r"%LOCALAPPDATA%\Programs\BurpSuiteCommunity\BurpSuiteCommunity.exe", r"%ProgramFiles%\BurpSuiteCommunity\BurpSuiteCommunity.exe")),
    Program("autoruns", "Autoruns (Sysinternals)", "Lista tudo o que inicia com o Windows, onde malware costuma se prender.",
            "https://learn.microsoft.com/sysinternals/downloads/autoruns",
            ("autoruns64.exe", "autoruns.exe", r"%LOCALAPPDATA%\Microsoft\WindowsApps\autoruns.exe")),
)


@dataclass(frozen=True)
class Lab:
    key: str
    name: str
    about: str
    image: str
    size: str
    ports: tuple[int, ...]
    path: str
    memory: int  # Megabytes it usually needs.


# Fixed versions, so that what was studied does not change by itself.
LABS = (
    Lab("juice-shop", "OWASP Juice Shop", "Uma loja cheia de falhas de propósito, com placar de desafios.",
        "bkimminich/juice-shop:v20.5.0", "uns 120 MB", (3000,), "/", 600),
    Lab("webgoat", "OWASP WebGoat", "Lições que explicam a falha e depois pedem para você explorar.",
        "webgoat/webgoat:v2026.5", "uns 300 MB", (8080, 9090), "/WebGoat", 1200),
)

SCANS = {
    "nmap_services": ("Serviços e versões", ("-sT", "-sV", "--top-ports", "100", "-T3"),
                      "-sT completa a conexão, -sV pergunta a versão, --top-ports 100 olha as 100 portas mais comuns e -T3 mantém o ritmo normal."),
    "nmap_ports": ("Mil portas mais comuns", ("-sT", "-T3"),
                   "Sem outras opções o Nmap olha as mil portas TCP mais comuns."),
}

DECK = "Segurança"
CARDS = (
    ("O que é superfície de ataque?", "Tudo o que alguém de fora consegue alcançar: portas, páginas, contas e programas expostos."),
    ("Quais são os três passos para abrir uma conexão TCP?", "SYN, SYN-ACK e ACK."),
    ("Qual a diferença entre porta fechada e filtrada?", "A fechada responde RST. A filtrada não responde, porque um firewall costuma descartar o pacote."),
    ("O que o ARP faz?", "Descobre o endereço físico (MAC) de quem tem um endereço IP na mesma rede."),
    ("O que é XSS?", "Quando um site mostra texto de um usuário como código, e esse script roda no navegador de outra pessoa."),
    ("O que é injeção de SQL?", "Quando o texto digitado vira parte do comando do banco de dados. Evita-se com consultas parametrizadas."),
    ("O que é CSRF?", "Um site malicioso faz o seu navegador enviar um pedido a outro site onde você está logado."),
    ("O que é clickjacking?", "Uma página invisível por cima de outra, para você clicar no que não vê."),
    ("Para que serve o HSTS?", "Obriga o navegador a usar sempre HTTPS naquele site."),
    ("O que faz HttpOnly num cookie?", "Impede que scripts da página leiam o cookie."),
    ("Codificar, cifrar e gerar hash: qual a diferença?", "Codificar só muda o formato. Cifrar esconde e volta com a chave. O hash não volta."),
    ("Para que serve o sal numa senha guardada?", "Faz senhas iguais terem hashes diferentes e inutiliza tabelas prontas."),
    ("Por que o hash de senha deve ser lento?", "Para que cada tentativa de adivinhar custe caro. Argon2 e bcrypt fazem isso."),
    ("O que é um CVE?", "O número público de uma falha conhecida num programa."),
    ("O que é escalar privilégios?", "Passar de um acesso limitado para um maior, como administrador."),
    ("O que é movimento lateral?", "Usar um computador invadido para chegar a outros da mesma rede."),
    ("O que é phishing?", "Enganar alguém para entregar senha ou abrir um arquivo, fingindo ser de confiança."),
    ("O que é o princípio do menor privilégio?", "Cada pessoa ou programa recebe só o acesso de que precisa."),
    ("O que precisa existir antes de um pentest?", "Autorização do dono, com o escopo e o período combinados por escrito."),
    ("O que vai num relatório de pentest?", "O que foi achado, como repetir, o impacto e como corrigir."),
)
