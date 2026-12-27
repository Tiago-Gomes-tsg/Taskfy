"""A guide for the person to install and learn the well-known tools by themselves. Nothing here installs anything.

The instructions follow the official pages, read on 2026-12-24.
"""

from __future__ import annotations

from dataclasses import dataclass

INTRO = (
    "Quem instala é você, sempre pelo site oficial. Red team é o time que ataca com autorização para testar a defesa. "
    "Blue team é o que defende. Red Hat é outra coisa: uma empresa de Linux."
)
BEFORE = (
    "Clique em Site oficial. Desconfie de site parecido e de programa em página de download genérica.",
    "Depois de baixar, abra Segurança, Pentest, Conferir arquivo, e veja quem assinou. Se não houver assinatura, compare o hash com o "
    "que o site oficial publica, quando ele publicar.",
    "Não desligue o antivírus. Se ele reclamar, pare e confira se o arquivo veio mesmo do site oficial.",
    "Use só no Site de treino, no seu PC, na sua rede ou onde o dono autorizou por escrito.",
)

WINDOWS, PARTLY, LINUX = "Funciona bem no Windows", "Funciona no Windows com limites", "Só funciona bem no Linux"


@dataclass(frozen=True)
class Tool:
    key: str
    name: str
    about: str
    system: str
    page: str
    manual: str = ""
    install: tuple[str, ...] = ()
    first: tuple[str, ...] = ()
    defense: str = ""
    # For the ones to meet later: why they wait.
    later: str = ""


# In the order of study.
TOOLS = (
    Tool(
        "nmap", "Nmap", "Mostra quais aparelhos e portas respondem e que programa está em cada porta. É o primeiro passo de "
        "quase todo teste.", WINDOWS, "https://nmap.org/download.html", "https://nmap.org/book/man.html",
        ("No site oficial, vá até Microsoft Windows binaries e baixe o Latest stable release self-installer, um arquivo "
         "nmap-versão-setup.exe.",
         "Abra o arquivo. O Windows pede permissão de administrador, porque ele instala também o Npcap, um driver de rede.",
         "Deixe as opções como vêm e avance até o fim.",
         "Volte ao Taskfy e abra Cibersegurança, Laboratório. O Nmap deve aparecer como Instalado."),
        ("Ligue o Site de treino em Laboratório.",
         "Abra o menu Iniciar, digite PowerShell e aperte Enter.",
         "Digite nmap -sT -p 3100 127.0.0.1 e aperte Enter. -sT faz uma conexão comum, -p escolhe a porta e 127.0.0.1 é o seu PC.",
         "Procure a linha 3100/tcp open. Open quer dizer que há um programa atendendo.",
         "Desligue o Site de treino e repita. Agora a porta deve aparecer como closed ou filtered.",
         "Depois use Segurança, Pentest, Nmap, dentro do Taskfy, com o alvo 127.0.0.1."),
        "Quem defende usa o Nmap na própria rede para achar o que ficou aberto sem querer.",
    ),
    Tool(
        "wireshark", "Wireshark", "Mostra cada pacote que passa pela sua placa de rede. Ensina o que os programas falam de verdade.",
        WINDOWS, "https://www.wireshark.org/download.html", "https://www.wireshark.org/docs/wsug_html_chunked/",
        ("No site oficial, baixe o Windows x64 Installer.",
         "Abra o arquivo e deixe as opções como vêm. O pacote oficial é assinado por Wireshark Foundation.",
         "Se você já instalou o Nmap, o Npcap já existe. O instalador do Wireshark mostra isso e deixa você manter."),
        ("Ligue o Site de treino em Laboratório.",
         "Abra o Wireshark e dê dois cliques em Adapter for loopback traffic capture, que é a conversa do PC com ele mesmo.",
         "No campo de filtro, no alto, digite tcp.port == 3100 e aperte Enter.",
         "No Site de treino, entre com ana e suco123.",
         "Pare no quadrado vermelho, clique com o botão direito num pacote e escolha Seguir, Fluxo TCP.",
         "Ache a senha no texto. Ela aparece porque o site de treino usa HTTP, sem criptografia."),
        "Mostra por que HTTPS importa e ajuda a descobrir um programa que conversa com quem não devia.",
    ),
    Tool(
        "harvester", "theHarvester", "Junta o que é público sobre um domínio: subdomínios, e-mails e endereços que já estão em "
        "buscadores e registros de certificados.", PARTLY, "https://github.com/laramies/theHarvester",
        "https://github.com/laramies/theHarvester/wiki",
        ("O projeto não traz um instalador para Windows. O caminho oficial que serve aqui é rodar o código com o uv, um "
         "instalador de Python. Eu não testei este caminho no seu PC.",
         "Abra o PowerShell e digite git --version e depois uv --version. Se o uv não existir, instale com winget install "
         "--id=astral-sh.uv -e, feche o PowerShell e abra de novo.",
         "Digite git clone https://github.com/laramies/theHarvester.git",
         "Digite cd theHarvester",
         "Digite uv sync e espere. Ele baixa o Python certo e as bibliotecas.",
         "Digite uv run theHarvester -h. Se aparecer a lista de opções, está pronto."),
        ("Na mesma pasta, digite uv run theHarvester -d example.com -b crtsh,certspotter. O example.com existe para exemplos.",
         "Leia o resultado. -d é o domínio, e -b diz quais fontes públicas consultar.",
         "Essas duas fontes não tocam no site pesquisado, mas elas ficam sabendo o nome que você pesquisou.",
         "Se você tiver um domínio seu, repita com ele e anote o que não deveria estar público.",
         "Não use as opções que falam direto com o alvo em domínio que não é seu."),
        "Uma empresa roda isso em si mesma para saber o que já entregou de graça. O que aparecer, tire do ar ou proteja.",
    ),
    Tool(
        "zap", "ZAP", "Fica entre o navegador e o site, mostra cada pedido e aponta falhas. É livre.",
        WINDOWS, "https://www.zaproxy.org/download/", "https://www.zaproxy.org/getting-started/",
        ("Digite java -version no PowerShell. O ZAP pede Java 17 ou mais novo. Se faltar, o adoptium.net é uma fonte conhecida.",
         "No site oficial, baixe o Windows (64) Installer, de uns 250 MB.",
         "O site avisa que o navegador pode marcar o ZAP como perigoso. Confira o hash na página da versão antes de continuar.",
         "Abra o arquivo, aceite a licença se concordar e escolha Standard."),
        ("Ligue o Site de treino em Laboratório e abra o ZAP.",
         "Em Quick Start, clique em Manual Explore.",
         "Em URL to explore, escreva http://127.0.0.1:3100 e clique em Launch Browser.",
         "Passeie pelo site e veja os pedidos aparecerem na aba History do ZAP.",
         "Abra Alerts e escolha um aviso. Leia a explicação e a solução.",
         "O Automated Scan é um ataque de verdade: só no Site de treino ou no Juice Shop."),
        "Rode no seu próprio site antes de publicar. Cada aviso já traz como corrigir.",
    ),
    Tool(
        "burp", "Burp Suite Community", "Faz o papel do ZAP e é o mais pedido em vagas. A versão grátis é manual.",
        WINDOWS, "https://portswigger.net/burp/communitydownload",
        "https://portswigger.net/burp/documentation/desktop/getting-started",
        ("No site oficial, baixe a Community Edition para Windows. Se a página pedir e-mail, procure o link para ir direto ao download.",
         "Abra o arquivo e avance com as opções como vêm.",
         "Ao abrir, escolha Temporary project e depois Use Burp defaults."),
        ("Ligue o Site de treino em Laboratório.",
         "No Burp, abra Proxy, Intercept, e clique em Open browser. Deixe Intercept off.",
         "Nesse navegador, abra http://127.0.0.1:3100 e clique em Meu pedido.",
         "Volte ao Burp, em Proxy, HTTP history, e ache o pedido /pedido?id=3.",
         "Clique nele com o botão direito, escolha Send to Repeater e abra Repeater.",
         "Clique em Send e compare o pedido, à esquerda, com a resposta, à direita. É a sala O pedido dos outros vista por dentro."),
        "Ver o pedido cru ensina que nada vindo do navegador é confiável. Essa é a base de um site seguro.",
    ),
    Tool("sqlmap", "sqlmap", "Automatiza a busca por injeção de SQL.", WINDOWS, "https://sqlmap.org/",
         later="Faça antes as salas Entrar sem senha e Conserte a consulta. Quem começa pelo automático não aprende o que ele faz."),
    Tool("ffuf", "ffuf", "Tenta muitos endereços de um site para achar páginas esquecidas.", WINDOWS, "https://github.com/ffuf/ffuf",
         later="Faça antes a sala A página esquecida. Ele manda muitos pedidos e pode derrubar um site frágil."),
    Tool("nuclei", "Nuclei", "Confere um site contra uma lista enorme de falhas conhecidas.", WINDOWS,
         "https://github.com/projectdiscovery/nuclei",
         later="Fica útil quando você já sabe ler o que ele acha e separar o alarme falso."),
    Tool("hashcat", "Hashcat e John the Ripper", "Testam quanto uma senha guardada resiste.", PARTLY, "https://hashcat.net/hashcat/",
         later="Faça antes a etapa 6 da trilha e o script hashes.py. O Hashcat depende dos programas certos da placa de vídeo."),
    Tool("metasploit", "Metasploit", "Reúne falhas prontas para provar que um sistema está vulnerável.", PARTLY,
         "https://www.metasploit.com/download",
         later="É para o fim da trilha. Tem versão para Windows, mas o antivírus costuma bloquear, e desligar a proteção do seu PC "
         "de uso diário não vale a pena."),
    Tool("aircrack", "Aircrack-ng", "Testa a segurança de redes Wi-Fi.", LINUX, "https://www.kali.org/tools/aircrack-ng/",
         later="Precisa de uma placa de Wi-Fi que aceite modo monitor, o que no Windows quase não funciona. Sem máquina virtual, "
         "ele fica de fora por enquanto."),
    Tool("bloodhound", "BloodHound", "Desenha quem tem poder sobre quem numa rede de empresa com Windows.", LINUX,
         "https://bloodhound.specterops.io/home",
         later="Só faz sentido numa rede com Active Directory, que você não tem em casa. Aprenda a ideia e deixe para um curso."),
)

ORDER = (
    "Faça as salas do Laboratório, começando por Quem tentou entrar?.",
    "Instale o Nmap e o Wireshark. Com os dois você enxerga a rede.",
    "Use o theHarvester para entender o que é público.",
    "Escolha ZAP ou Burp, um só, e refaça as salas de ataque olhando os pedidos.",
    "Só depois conheça as outras, uma por vez.",
)
