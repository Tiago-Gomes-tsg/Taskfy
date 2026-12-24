"""Training rooms: a place to try, goals to reach, hints that open little by little, and the defence at the end."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

ATTACK, DEFENSE = "Ataque", "Proteção"
QUERY = "query"


@dataclass(frozen=True)
class Task:
    goal: str
    guide: str  # What to do, shown from the start in the guided mode.
    hints: tuple[str, ...]
    explain: str  # The whole answer and why.
    answers: tuple[str, ...] = ()
    challenge: str = ""  # A flaw of the training site, which notices by itself when it was solved.
    check: str = ""  # QUERY: the answer is a command, tested against the pretend database.


@dataclass(frozen=True)
class Room:
    key: str
    title: str
    side: str
    level: str
    minutes: int
    story: str
    tasks: tuple[Task, ...]
    defend: str
    # The file to investigate. Without it the room happens in the training site.
    name: str = ""
    text: str = ""

    def step(self, index: int) -> str:
        return f"{self.key}.{index}"


def _logins() -> str:
    """A morning of logins with one attack in the middle. The addresses are reserved for examples."""
    people = (("dona", "192.168.0.10"), ("ana", "192.168.0.14"), ("caixa", "192.168.0.21"), ("beto", "192.168.0.17"))
    lines = [f"08:{minute:02d}:12 ENTROU conta={people[minute % 4][0]} de={people[minute % 4][1]}" for minute in range(2, 50, 4)]
    lines += ["08:31:40 FALHOU conta=beto de=192.168.0.17", "08:31:52 FALHOU conta=beto de=192.168.0.17",
              "08:32:09 ENTROU conta=beto de=192.168.0.17"]
    tried = ("admin", "root", "dona", "ana", "beto", "caixa", "suporte", "teste")
    lines += [f"09:14:{second:02d} FALHOU conta={tried[second % 8]} de=203.0.113.45" for second in range(0, 40)]
    lines += ["09:14:41 ENTROU conta=caixa de=203.0.113.45", "09:15:30 LEU arquivo=clientes.csv conta=caixa de=203.0.113.45"]
    lines += [f"09:{minute:02d}:05 ENTROU conta={people[minute % 4][0]} de={people[minute % 4][1]}" for minute in range(20, 50, 5)]
    return "\n".join(sorted(lines))


MAIL = """De: Banco Exemplo <aviso@banco-exemplo.seguranca-conta.example>
Responder para: atendimento@caixa-postal.example
Para: ana@lanchonete.example
Assunto: URGENTE: sua conta sera encerrada em 2 horas
Resultados da autenticacao: spf=fail; dkim=none; dmarc=fail
Anexo: comprovante.pdf.exe

Prezado cliente,

Notamos um acesso estranho. Para nao perder a sua conta, confirme a senha agora:

Texto do link:    https://www.banco.example/entrar
Endereco do link: http://banco.example.confirma-dados.example/entrar

Nao conte a ninguem sobre esta mensagem.
"""

STARTUP = """NOME                 ASSINADO POR            CAMINHO
SecurityHealth       Microsoft Windows       C:\\Windows\\System32\\SecurityHealthSystray.exe
OneDrive             Microsoft Corporation   C:\\Program Files\\Microsoft OneDrive\\OneDrive.exe
Impressora           Fabricante Exemplo      C:\\Program Files\\Impressora\\monitor.exe
svch0st              (sem assinatura)        C:\\Users\\ana\\AppData\\Local\\Temp\\svch0st.exe
Musica               Musica Exemplo Ltda     C:\\Users\\ana\\AppData\\Local\\Programs\\Musica\\musica.exe

CONEXOES ABERTAS
OneDrive.exe         porta 443    nuvem.example
musica.exe           porta 443    musica.example
svch0st.exe          porta 4444   198.51.100.23   a cada 60 segundos
"""

PORTS = """PORTA   ESCUTA EM      PROGRAMA                    QUEM PRECISA
80      0.0.0.0        site (so manda para o 443)  clientes
443     0.0.0.0        site da lanchonete          clientes
445     192.168.0.5    pasta compartilhada         os dois PCs da loja
3306    0.0.0.0        banco de dados              so o site, neste mesmo PC
3389    127.0.0.1      area de trabalho remota     ninguem
"""

QUERY_TEXT = """O site monta o comando assim:

    SELECT nome FROM usuarios WHERE nome = '{nome}' AND senha = '{senha}'

Quem digita  dona' --  no nome entra sem senha, porque o texto virou comando.

A tabela usuarios tem duas colunas: nome e senha.
O programa entrega ao banco, separados do comando, primeiro o nome e depois a senha.
"""


def _site(key: str, title: str, level: str, story: str, attack: Task, question: Task, defend: str) -> Room:
    return Room(key, title, ATTACK, level, 10, story, (attack, question), defend)


ROOMS = (
    _site(
        "recon", "A página esquecida", "Fácil",
        "A lanchonete tirou uma página do menu e achou que isso bastava para escondê-la.",
        Task("Ache e abra a página que não está no menu.",
             "Todo site pode ter um arquivo que diz aos buscadores o que não mostrar. Ele fica sempre no mesmo endereço: "
             "abra /robots.txt no Site de treino, leia a linha Disallow e abra o endereço que ela mostra.",
             ("Ninguém precisa invadir nada: o próprio site conta onde a página está.",
              "Procure o arquivo robots.txt, logo depois do endereço do site."),
             "O robots.txt traz Disallow: /painel-antigo. Abrir /painel-antigo mostra a página. O arquivo é público e serve só "
             "de pedido aos buscadores.", challenge="recon"),
        Task("Troque para a versão corrigida e abra o mesmo endereço. Que número de erro o servidor responde?",
             "Use o link no fim da página para trocar a versão. Abra o endereço de novo com F12, aba Rede, e olhe a coluna Status.",
             ("É o erro mais conhecido da web.", "Significa não encontrado."),
             "404, não encontrado. A página saiu do ar de verdade, em vez de só sair do menu.", ("404", "erro 404")),
        "Esconder não é proteger. Tire do ar o que não usa e exija login no que é interno. Confira o seu robots.txt.",
    ),
    _site(
        "idor", "O pedido dos outros", "Fácil",
        "Você é a Ana e consegue ver o seu pedido. Será que o site confere de quem ele é?",
        Task("Leia o pedido da dona da lanchonete.",
             "Clique em Meu pedido e olhe a barra de endereço: ela termina em id=3. Troque o 3 por outro número, aperte Enter e "
             "veja de quem é o pedido que aparece.",
             ("O endereço da página traz um número que você controla.", "São só três pedidos. O seu é o último."),
             "Com id=1 aparece o pedido da dona. O site buscou o número pedido sem comparar o dono com quem está logado. "
             "Essa falha se chama IDOR.", challenge="idor"),
        Task("Na versão corrigida, que número de erro aparece ao pedir o pedido dela?",
             "Troque a versão no fim da página, repita o pedido e olhe o Status em F12, aba Rede.",
             ("O servidor entendeu, mas não deixa.", "Fica entre 400 e 404."),
             "403, proibido. O servidor agora confere o dono antes de mostrar.", ("403", "erro 403")),
        "Confira o dono em cada pedido, no servidor. Números difíceis de adivinhar ajudam, mas não substituem a conferência.",
    ),
    _site(
        "cookie", "O crachá falso", "Médio",
        "A cozinha guarda uma receita secreta e só deixa entrar quem tem o papel certo.",
        Task("Entre na cozinha.",
             "Abra Cozinha, aperte F12 e vá em Aplicativo, ou Armazenamento no Firefox, e depois em Cookies. Mude o valor de "
             "treino_papel de cliente para cozinha e atualize a página.",
             ("O site lembra quem você é por algo guardado no seu navegador.",
              "O cookie treino_papel diz cliente. O nome da página é uma boa pista do outro valor."),
             "O cookie treino_papel=cozinha abre a página. O site acreditou num dado que estava na mão do usuário.",
             challenge="cookie"),
        Task("Onde a versão corrigida guarda o papel de cada pessoa: no navegador ou no servidor?",
             "Troque de versão, repita a mudança do cookie e veja que ela não adianta mais. Pense em qual dos dois lados você não alcança.",
             ("Tudo o que está no navegador é de quem o usa.",),
             "No servidor. O cookie passa a ser só um número de sessão, e o papel fica ligado a ele do outro lado.",
             ("servidor", "no servidor")),
        "Guarde papel, preço e saldo no servidor. Se algo precisa ir ao navegador, assine para perceber quando mudarem.",
    ),
    _site(
        "sqli", "Entrar sem senha", "Médio",
        "A tela de entrada junta o que você digita com o comando do banco de dados.",
        Task("Entre como dona sem saber a senha.",
             "Em Entrar, digite uma aspa simples no nome e veja o erro: a aspa fechou o texto antes da hora. Agora escreva dona, uma "
             "aspa simples, um espaço e dois traços. Os dois traços transformam o resto em comentário, e a senha some do comando.",
             ("O site mostra o comando que montou. Compare o que você digitou com o que apareceu.",
              "A aspa simples fecha o texto, e dois traços ignoram o resto da linha."),
             "O nome dona' -- fecha o texto e apaga a conferência da senha. O banco procurou só pelo nome. Isso é injeção de SQL.",
             challenge="sqli"),
        Task("Na versão corrigida, que sinal aparece no comando no lugar do nome e da senha?",
             "Troque de versão, tente entrar e leia o comando mostrado na página.",
             ("É um sinal de pontuação.",),
             "O ponto de interrogação. Ele marca o lugar do valor, que segue separado e nunca vira comando.",
             ("?", "interrogacao", "ponto de interrogacao")),
        "Use consultas parametrizadas sempre. A sala Conserte a consulta deixa você escrever a correção.",
    ),
    _site(
        "xss", "A busca que obedece", "Médio",
        "A busca repete na página aquilo que você digitou.",
        Task("Faça a página de busca rodar um script seu, que só mostre um aviso.",
             "Em Busca, digite <b>oi</b>. Se aparecer em negrito, o site aceitou o seu texto como código. Agora use a etiqueta "
             "script com um alert dentro.",
             ("Teste primeiro com algo inofensivo, como negrito.", "A etiqueta script roda o que estiver dentro dela. alert mostra um aviso."),
             "A busca <script>alert(1)</script> mostra o aviso. Num site real, o script rodaria com o login da vítima. Isso é XSS.",
             challenge="xss"),
        Task("Qual sinal, que abre uma etiqueta, a versão corrigida escapa antes de mostrar?",
             "Troque de versão, repita a busca e use Ver código-fonte. O sinal aparece trocado por &lt;.",
             ("É o primeiro caractere de qualquer etiqueta HTML.",),
             "O sinal de menor, <. Trocado por &lt;, ele aparece na tela como texto e não abre etiqueta.",
             ("<", "menor", "menor que", "sinal de menor")),
        "Escape o texto na hora de mostrar e use uma política de conteúdo (CSP) como segunda camada.",
    ),
    Room(
        "logs", "Quem tentou entrar?", DEFENSE, "Fácil", 15,
        "O sistema da lanchonete guardou os acessos da manhã. A dona desconfia que alguém entrou. Investigue o registro.",
        (
            Task("De qual endereço veio o ataque?",
                 "Escreva FALHOU no filtro. Um endereço aparece dezenas de vezes no mesmo minuto e não é da rede da loja, que começa "
                 "com 192.168.",
                 ("Errar a senha é normal. Errar muitas vezes por minuto não é.", "Filtre por FALHOU e olhe o que vem depois de de=."),
                 "203.0.113.45: foram 40 falhas em 40 segundos, em oito contas. Ninguém digita assim.", ("203.0.113.45",)),
            Task("Em qual conta ele conseguiu entrar?",
                 "Troque o filtro pelo endereço do ataque e procure uma linha com ENTROU.",
                 ("Filtre pelo endereço e vá até o fim da lista.",),
                 "caixa. Às 09:14:41 o mesmo endereço aparece com ENTROU, logo depois das falhas.", ("caixa",)),
            Task("Que arquivo ele leu depois?",
                 "Com o mesmo filtro, veja a última linha. O que o invasor fez depois de entrar diz o tamanho do problema.",
                 ("Procure a linha com LEU.",),
                 "clientes.csv. Agora a dona sabe que dados vazaram e quem precisa ser avisado.", ("clientes.csv", "clientes")),
            Task("Uma pessoa da loja também errou a senha. Qual conta?",
                 "Filtre por FALHOU e procure um endereço que comece com 192.168.",
                 ("Aconteceu perto de 08:31.",),
                 "beto. Foram duas falhas na própria conta, do endereço de sempre, e depois entrou. É erro comum, e saber separar evita alarme falso.",
                 ("beto",)),
        ),
        "Bloqueie por um tempo depois de várias falhas, use segundo fator e receba aviso quando uma conta entrar de um lugar "
        "novo. Aqui, o primeiro passo seria encerrar a sessão da conta caixa e trocar a senha.",
        "acessos.log", _logins(),
    ),
    Room(
        "mail", "O e-mail apressado", DEFENSE, "Fácil", 10,
        "A Ana recebeu este e-mail e pediu a sua opinião antes de clicar.",
        (
            Task("Para qual domínio o link leva de verdade? Escreva só o nome, sem http:// e sem o caminho.",
                 "Compare o texto do link com o endereço do link. No endereço, o que vale é o que vem antes da primeira barra.",
                 ("O texto de um link pode dizer qualquer coisa.", "Leia o nome de trás para a frente: o dono é o do final."),
                 "banco.example.confirma-dados.example. O começo imita o banco, mas quem manda no endereço é o final, confirma-dados.example.",
                 ("banco.example.confirma-dados.example", "confirma-dados.example")),
            Task("Qual é a extensão verdadeira do anexo?",
                 "O Windows usa só o que vem depois do último ponto.",
                 ("O nome tem dois pontos.",),
                 ".exe, um programa. O .pdf no meio existe para enganar quem não vê as extensões.", ("exe", ".exe")),
            Task("O SPF confere se o servidor podia enviar em nome daquele domínio. Qual foi o resultado?",
                 "Procure a linha Resultados da autenticacao.",
                 ("É uma palavra em inglês, depois de spf=.",),
                 "fail, falhou. Um e-mail verdadeiro do banco passaria em SPF, DKIM e DMARC. Passar não garante que é honesto, mas falhar é um alerta.",
                 ("fail", "falhou", "spf=fail")),
        ),
        "Pressa, ameaça e segredo são sinais de golpe. Não use o link: abra o site do banco digitando o endereço. Mostre as "
        "extensões no Explorador do Windows, em Exibir.",
        "mensagem.txt", MAIL,
    ),
    Room(
        "startup", "O intruso na inicialização", DEFENSE, "Médio", 10,
        "O PC da Ana ficou lento. Você listou o que inicia com o Windows e com quem cada programa conversa.",
        (
            Task("Qual item da lista é o suspeito?",
                 "Compare as três colunas. Procure alguém sem assinatura, numa pasta temporária e com um nome quase igual ao de um "
                 "programa do Windows.",
                 ("Um programa instalado direito não costuma morar na pasta Temp.", "Repare nas letras e nos números dos nomes."),
                 "svch0st, com zero no lugar do o. O verdadeiro é svchost, assinado pela Microsoft e em C:\\Windows\\System32.",
                 ("svch0st", "svch0st.exe")),
            Task("Com qual endereço ele conversa?",
                 "Veja a segunda parte da lista e ache o mesmo nome.",
                 ("Use o filtro com o nome do programa.",),
                 "198.51.100.23, de 60 em 60 segundos. Contato em intervalo certo sugere um programa esperando ordens.",
                 ("198.51.100.23", "198.51.100.23:4444")),
            Task("Qual destas ações vem primeiro: apagar o arquivo, desligar a rede ou formatar o PC?",
                 "Pense no que impede o estrago de crescer sem destruir as provas.",
                 ("Conter vem antes de limpar.",),
                 "Desligar a rede. Isso corta o contato e guarda as provas. Depois se examina, se remove e se trocam as senhas em outro aparelho.",
                 ("desligar a rede", "rede", "desligar rede")),
        ),
        "Olhe de vez em quando o que inicia no seu PC, em Gerenciador de Tarefas, Aplicativos de inicialização. Em Pentest, "
        "Conexões deste PC mostra com quem os programas falam, e Conferir arquivo diz quem assinou.",
        "inicializacao.txt", STARTUP,
    ),
    Room(
        "ports", "Portas demais", DEFENSE, "Fácil", 10,
        "O PC da lanchonete tem vários serviços ligados. Reduza o que fica exposto sem parar a loja.",
        (
            Task("Qual porta está aberta para todos, mas só este PC precisa dela?",
                 "0.0.0.0 quer dizer todos os endereços do PC. Procure essa escuta numa linha cujo serviço ninguém de fora usa.",
                 ("Compare a coluna ESCUTA EM com a coluna QUEM PRECISA.", "É a do banco de dados."),
                 "3306, o banco de dados. Quem alcança a rede pode tentar entrar nele direto, sem passar pelo site.", ("3306",)),
            Task("Em qual endereço esse serviço deveria escutar?",
                 "Existe um endereço que sempre aponta para o próprio computador. Um dos serviços da lista já o usa.",
                 ("Veja onde a porta 3389 escuta.",),
                 "127.0.0.1. Assim o site, que está no mesmo PC, continua funcionando, e a rede não alcança.", ("127.0.0.1", "localhost")),
            Task("Qual serviço pode ser desligado de vez? Escreva a porta.",
                 "Procure o que ninguém usa.",
                 ("Leia a última coluna.",),
                 "3389, a área de trabalho remota. Mesmo fechada para a rede, é um programa a mais para atualizar.", ("3389",)),
        ),
        "Faça o mesmo no seu PC: em Pentest, verifique as portas de 127.0.0.1 e explique cada uma. O que ninguém usa, desligue.",
        "servicos.txt", PORTS,
    ),
    Room(
        "query", "Conserte a consulta", DEFENSE, "Médio", 10,
        "Você já viu, ou vai ver, como se entra sem senha na lanchonete. Agora escreva a correção.",
        (
            Task("Escreva o comando de um jeito que o texto digitado nunca vire comando.",
                 "Copie o comando e troque '{nome}' e '{senha}', com as aspas, por um ponto de interrogação cada. As aspas saem "
                 "porque o banco já sabe que ali vai um valor.",
                 ("Em vez de colar o texto dentro do comando, marque o lugar dele.", "O sinal que marca o lugar é o ponto de interrogação, sem aspas."),
                 "SELECT nome FROM usuarios WHERE nome = ? AND senha = ?\nO comando é entendido antes de os valores chegarem. "
                 "Por isso a aspa digitada é só uma letra.",
                 check=QUERY),
        ),
        "Vale para qualquer linguagem: procure no seu código comandos montados com + ou f\"...\" e troque por parâmetros.",
        "entrada.sql", QUERY_TEXT,
    ),
)


def by_key(key: str) -> Room:
    return next(item for item in ROOMS if item.key == key)


def _plain(text: str) -> str:
    text = "".join(letter for letter in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(letter))
    return " ".join(text.split()).rstrip(".")


def right(task: Task, answer: str) -> bool:
    return bool(answer.strip()) and _plain(answer) in {_plain(item) for item in task.answers}
