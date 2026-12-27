"""Training rooms: a place to try, goals to reach, hints that open little by little, and the defence at the end."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

ATTACK, DEFENSE = "Ataque", "Proteção"
QUERY = "query"


@dataclass(frozen=True)
class Task:
    goal: str
    guide: tuple[str, ...]  # What to click and type, shown from the start in the guided mode.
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
    # For who never did one: what this is, where to begin and the words that will come up.
    what: str
    start: str
    words: tuple[tuple[str, str], ...]
    # The file to investigate. Without it the room happens in the training site.
    name: str = ""
    text: str = ""

    @property
    def before(self) -> tuple[tuple[str, str], ...]:
        """Everything to know before beginning."""
        sends = any(not task.challenge for task in self.tasks)
        notices = any(task.challenge for task in self.tasks)
        end = []
        if notices:
            end.append("No objetivo feito no site, o próprio site mostra uma faixa verde e o Taskfy marca Certo! sozinho em dois segundos.")
        if sends:
            end.append("Onde há um campo, escreva a resposta e clique em Conferir.")
        end.append("A sala termina quando todos os objetivos mostram Certo! e aparece o quadro Como se defender.")
        return (
            ("O que é", self.what),
            ("O que você vai fazer", "\n".join(f"{index}. {task.goal}" for index, task in enumerate(self.tasks, 1))),
            ("Por onde começar", self.start),
            ("Como saber que terminou", " ".join(end)),
            ("Palavras desta sala", "\n".join(f"{word}: {meaning}" for word, meaning in self.words)),
        )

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


SITE_START = (
    "Clique em Abrir o Site de treino. Ele abre no seu navegador. Role até o fim da página e confira se está escrito Versão "
    "vulnerável. Se estiver Versão corrigida, clique no link ao lado para trocar, senão o ataque não funciona. Deixe o Taskfy e "
    "o navegador lado a lado e siga o objetivo 1."
)
FILE_START = (
    "Você não precisa sair do Taskfy nem instalar nada. O arquivo está no quadro logo abaixo deste. Leia as primeiras linhas, "
    "depois escreva uma palavra em Filtrar linhas para ver só as linhas que a contêm. Siga o objetivo 1."
)
VERSIONS = ("Versão corrigida", "o mesmo site com a falha consertada. O link para trocar fica no fim de cada página.")
F12 = ("F12", "a tecla que abre as ferramentas do navegador, onde se vê o que o site e o navegador trocam.")


def _site(
    key: str, title: str, level: str, story: str, attack: Task, question: Task, defend: str, what: str,
    *words: tuple[str, str],
) -> Room:
    return Room(key, title, ATTACK, level, 10, story, (attack, question), defend, what, SITE_START, (*words, VERSIONS))


ROOMS = (
    _site(
        "recon", "A página esquecida", "Fácil",
        "A lanchonete tirou uma página do menu e achou que isso bastava para escondê-la.",
        Task("Ache e abra a página que não está no menu.",
             ("No navegador, clique na barra de endereço, no alto.",
                  "Apague o que vier depois de 3100 e escreva /robots.txt. Fica http://127.0.0.1:3100/robots.txt. Aperte Enter.",
                  "Leia a linha que começa com Disallow. Ela mostra um endereço que não está no menu.",
                  "Troque /robots.txt por esse endereço e aperte Enter."),
             ("Ninguém precisa invadir nada: o próprio site conta onde a página está.",
              "Procure o arquivo robots.txt, logo depois do endereço do site."),
             "O robots.txt traz Disallow: /painel-antigo. Abrir /painel-antigo mostra a página. O arquivo é público e serve só "
             "de pedido aos buscadores.", challenge="recon"),
        Task("Troque para a versão corrigida e abra o mesmo endereço. Que número de erro o servidor responde?",
             ("Role até o fim da página e clique em Trocar para a versão corrigida.",
                  "Aperte F12 e escolha a aba Rede, ou Network.",
                  "Abra de novo o endereço que você achou no objetivo 1.",
                  "Na lista, olhe o número da coluna Status, ou Estado, na linha dessa página.",
                  "Escreva o número aqui e clique em Conferir."),
             ("É o erro mais conhecido da web.", "Significa não encontrado."),
             "404, não encontrado. A página saiu do ar de verdade, em vez de só sair do menu.", ("404", "erro 404")),
        "Esconder não é proteger. Tire do ar o que não usa e exija login no que é interno. Confira o seu robots.txt.",
        "Um site esconde uma página em vez de protegê-la. Você vai achá-la só lendo o que o próprio site publica.",
        ("robots.txt", "arquivo público que diz aos buscadores o que não mostrar."),
        ("Reconhecimento", "olhar o que existe antes de testar."),
        F12,
    ),
    _site(
        "idor", "O pedido dos outros", "Fácil",
        "Você é a Ana e consegue ver o seu pedido. Será que o site confere de quem ele é?",
        Task("Leia o pedido da dona da lanchonete.",
             ("No menu do site, clique em Meu pedido.",
                  "Olhe a barra de endereço: ela termina em id=3. Esse é o número do seu pedido.",
                  "Troque o 3 por outro número e aperte Enter.",
                  "Veja o nome em Cliente. Pare quando for a dona."),
             ("O endereço da página traz um número que você controla.", "São só três pedidos. O seu é o último."),
             "Com id=1 aparece o pedido da dona. O site buscou o número pedido sem comparar o dono com quem está logado. "
             "Essa falha se chama IDOR.", challenge="idor"),
        Task("Na versão corrigida, que número de erro aparece ao pedir o pedido dela?",
             ("No fim da página, clique em Trocar para a versão corrigida.",
                  "Aperte F12 e escolha a aba Rede, ou Network.",
                  "Abra de novo o endereço do pedido da dona, com o mesmo id.",
                  "Olhe o número da coluna Status e escreva aqui."),
             ("O servidor entendeu, mas não deixa.", "Fica entre 400 e 404."),
             "403, proibido. O servidor agora confere o dono antes de mostrar.", ("403", "erro 403")),
        "Confira o dono em cada pedido, no servidor. Números difíceis de adivinhar ajudam, mas não substituem a conferência.",
        "Um site mostra dados sem conferir de quem eles são. Você vai ver o pedido de outra pessoa só mudando um número.",
        ("IDOR", "falha em que trocar um número no endereço mostra dados dos outros."),
        ("Status", "o número com que o servidor responde: 200 deu certo, 403 proibido, 404 não existe."),
        F12,
    ),
    _site(
        "cookie", "O crachá falso", "Médio",
        "A cozinha guarda uma receita secreta e só deixa entrar quem tem o papel certo.",
        Task("Entre na cozinha.",
             ("No menu do site, clique em Cozinha. Ela recusa você e guarda um cookie com o seu papel.",
                  "Aperte F12 e abra a aba Aplicativo, ou Armazenamento no Firefox. Se não a vir, clique em >>.",
                  "À esquerda, abra Cookies e clique em http://127.0.0.1:3100.",
                  "Na linha treino_papel, dê dois cliques no valor cliente, escreva cozinha e aperte Enter.",
                  "Atualize a página com F5."),
             ("O site lembra quem você é por algo guardado no seu navegador.",
              "O cookie treino_papel diz cliente. O nome da página é uma boa pista do outro valor."),
             "O cookie treino_papel=cozinha abre a página. O site acreditou num dado que estava na mão do usuário.",
             challenge="cookie"),
        Task("Onde a versão corrigida guarda o papel de cada pessoa: no navegador ou no servidor?",
             ("No fim da página, clique em Trocar para a versão corrigida.",
                  "Mude o cookie de novo e atualize. Agora a cozinha continua fechada.",
                  "Pense: se mudar o navegador não adianta, de que lado está o papel verdadeiro?",
                  "Escreva navegador ou servidor."),
             ("Tudo o que está no navegador é de quem o usa.",),
             "No servidor. O cookie passa a ser só um número de sessão, e o papel fica ligado a ele do outro lado.",
             ("servidor", "no servidor")),
        "Guarde papel, preço e saldo no servidor. Se algo precisa ir ao navegador, assine para perceber quando mudarem.",
        "Um site acredita num dado guardado no seu navegador. Você vai mudar esse dado e ganhar um papel que não é seu.",
        ("Cookie", "um bilhete que o site guarda no navegador para lembrar de você."),
        ("Servidor", "o computador onde o site roda. Você não alcança o que está guardado lá."),
        F12,
    ),
    _site(
        "sqli", "Entrar sem senha", "Médio",
        "A tela de entrada junta o que você digita com o comando do banco de dados.",
        Task("Entre como dona sem saber a senha.",
             ("No menu do site, clique em Entrar.",
                  "No nome, digite só uma aspa simples, a tecla ', e clique em Entrar. Aparece um erro do banco: a aspa fechou o texto antes da hora.",
                  "Agora escreva no nome: dona, uma aspa simples, um espaço e dois traços. Na senha, escreva qualquer coisa.",
                  "Clique em Entrar e leia o comando mostrado. Tudo depois dos dois traços virou comentário, e a senha sumiu da conta."),
             ("O site mostra o comando que montou. Compare o que você digitou com o que apareceu.",
              "A aspa simples fecha o texto, e dois traços ignoram o resto da linha."),
             "O nome dona' -- fecha o texto e apaga a conferência da senha. O banco procurou só pelo nome. Isso é injeção de SQL.",
             challenge="sqli"),
        Task("Na versão corrigida, que sinal aparece no comando no lugar do nome e da senha?",
             ("No fim da página, clique em Trocar para a versão corrigida.",
                  "Clique em Entrar no menu e use ana e suco123.",
                  "Leia o quadro com o comando que o site mandou ao banco.",
                  "No lugar do nome e da senha há um sinal. Escreva esse sinal aqui."),
             ("É um sinal de pontuação.",),
             "O ponto de interrogação. Ele marca o lugar do valor, que segue separado e nunca vira comando.",
             ("?", "interrogacao", "ponto de interrogacao")),
        "Use consultas parametrizadas sempre. A sala Conserte a consulta deixa você escrever a correção.",
        "A tela de entrada cola o que você digita dentro de um comando do banco de dados. Você vai fazer o texto virar comando.",
        ("Banco de dados", "onde o site guarda contas e pedidos."),
        ("SQL", "a linguagem dos comandos do banco."),
        ("Injeção", "quando o texto digitado vira parte do comando."),
    ),
    _site(
        "xss", "A busca que obedece", "Médio",
        "A busca repete na página aquilo que você digitou.",
        Task("Faça a página de busca rodar um script seu, que só mostre um aviso.",
             ("No menu do site, clique em Busca.",
                  "Digite <b>oi</b> e clique em Buscar. Se oi aparecer em negrito, o site tratou o seu texto como código.",
                  "Agora digite <script>alert(1)</script> e clique em Buscar.",
                  "Um aviso com o número 1 aparece. Clique em OK."),
             ("Teste primeiro com algo inofensivo, como negrito.", "A etiqueta script roda o que estiver dentro dela. alert mostra um aviso."),
             "A busca <script>alert(1)</script> mostra o aviso. Num site real, o script rodaria com o login da vítima. Isso é XSS.",
             challenge="xss"),
        Task("Qual sinal, que abre uma etiqueta, a versão corrigida escapa antes de mostrar?",
             ("No fim da página, clique em Trocar para a versão corrigida.",
                  "Repita a busca com <b>oi</b>. Desta vez as etiquetas aparecem escritas.",
                  "Clique com o botão direito na página e escolha Ver código-fonte.",
                  "Ache a sua busca. O primeiro sinal da etiqueta foi trocado por &lt;. Escreva aqui o sinal original."),
             ("É o primeiro caractere de qualquer etiqueta HTML.",),
             "O sinal de menor, <. Trocado por &lt;, ele aparece na tela como texto e não abre etiqueta.",
             ("<", "menor", "menor que", "sinal de menor")),
        "Escape o texto na hora de mostrar e use uma política de conteúdo (CSP) como segunda camada.",
        "A busca repete o que você digita sem tratar. Você vai fazer a página obedecer ao seu texto. Nada sai do seu PC.",
        ("HTML", "a linguagem das páginas. As etiquetas ficam entre < e >."),
        ("Script", "código que roda dentro da página."),
        ("XSS", "falha em que o texto de alguém roda como código na página de outra pessoa."),
    ),
    Room(
        "logs", "Quem tentou entrar?", DEFENSE, "Fácil", 15,
        "O sistema da lanchonete guardou os acessos da manhã. A dona desconfia que alguém entrou. Investigue o registro.",
        (
            Task("De qual endereço veio o ataque?",
                 ("Em Filtrar linhas, escreva FALHOU. Sobram só as tentativas erradas.",
                  "Olhe o que vem depois de de= em cada linha. É o endereço de quem tentou.",
                  "Ache o endereço que se repete muitas vezes no mesmo minuto e não começa com 192.168, que é a rede da loja.",
                  "Escreva esse endereço no campo e clique em Conferir."),
                 ("Errar a senha é normal. Errar muitas vezes por minuto não é.", "Filtre por FALHOU e olhe o que vem depois de de=."),
                 "203.0.113.45: foram 40 falhas em 40 segundos, em oito contas. Ninguém digita assim.", ("203.0.113.45",)),
            Task("Em qual conta ele conseguiu entrar?",
                 ("Apague o filtro e escreva o endereço que você achou.",
                  "Role até o fim da lista.",
                  "Procure uma linha com ENTROU. O nome depois de conta= é a resposta."),
                 ("Filtre pelo endereço e vá até o fim da lista.",),
                 "caixa. Às 09:14:41 o mesmo endereço aparece com ENTROU, logo depois das falhas.", ("caixa",)),
            Task("Que arquivo ele leu depois?",
                 ("Mantenha o endereço do ataque no filtro.",
                  "Vá até a última linha, a que tem LEU.",
                  "Escreva o que vem depois de arquivo=."),
                 ("Procure a linha com LEU.",),
                 "clientes.csv. Agora a dona sabe que dados vazaram e quem precisa ser avisado.", ("clientes.csv", "clientes")),
            Task("Uma pessoa da loja também errou a senha. Qual conta?",
                 ("Troque o filtro por FALHOU.",
                  "Procure as linhas em que o endereço começa com 192.168.",
                  "Escreva o nome que vem depois de conta=."),
                 ("Aconteceu perto de 08:31.",),
                 "beto. Foram duas falhas na própria conta, do endereço de sempre, e depois entrou. É erro comum, e saber separar evita alarme falso.",
                 ("beto",)),
        ),
        "Bloqueie por um tempo depois de várias falhas, use segundo fator e receba aviso quando uma conta entrar de um lugar "
        "novo. Aqui, o primeiro passo seria encerrar a sessão da conta caixa e trocar a senha.",
        "Você faz o papel de quem defende. O registro é o diário do sistema: cada linha diz a hora, o que aconteceu, a conta e de onde veio.",
        FILE_START,
        (("Registro, ou log", "arquivo em que o sistema anota o que acontece."),
         ("Endereço IP", "o número que identifica um aparelho na rede."),
         ("FALHOU e ENTROU", "senha errada e senha certa.")),
        "acessos.log", _logins(),
    ),
    Room(
        "mail", "O e-mail apressado", DEFENSE, "Fácil", 10,
        "A Ana recebeu este e-mail e pediu a sua opinião antes de clicar.",
        (
            Task("Para qual domínio o link leva de verdade? Escreva só o nome, sem http:// e sem o caminho.",
                 ("Ache no arquivo as linhas Texto do link e Endereco do link.",
                  "O texto é só o que aparece escrito. O endereço é para onde o clique leva.",
                  "No endereço, copie o que fica entre http:// e a barra seguinte."),
                 ("O texto de um link pode dizer qualquer coisa.", "Leia o nome de trás para a frente: o dono é o do final."),
                 "banco.example.confirma-dados.example. O começo imita o banco, mas quem manda no endereço é o final, confirma-dados.example.",
                 ("banco.example.confirma-dados.example", "confirma-dados.example")),
            Task("Qual é a extensão verdadeira do anexo?",
                 ("Ache a linha Anexo.",
                  "Olhe o nome do arquivo e encontre o último ponto.",
                  "Escreva o que vem depois dele."),
                 ("O nome tem dois pontos.",),
                 ".exe, um programa. O .pdf no meio existe para enganar quem não vê as extensões.", ("exe", ".exe")),
            Task("O SPF confere se o servidor podia enviar em nome daquele domínio. Qual foi o resultado?",
                 ("Ache a linha Resultados da autenticacao.",
                  "Procure spf= nessa linha.",
                  "Escreva a palavra que vem logo depois."),
                 ("É uma palavra em inglês, depois de spf=.",),
                 "fail, falhou. Um e-mail verdadeiro do banco passaria em SPF, DKIM e DMARC. Passar não garante que é honesto, mas falhar é um alerta.",
                 ("fail", "falhou", "spf=fail")),
        ),
        "Pressa, ameaça e segredo são sinais de golpe. Não use o link: abra o site do banco digitando o endereço. Mostre as "
        "extensões no Explorador do Windows, em Exibir.",
        "Você recebe um e-mail suspeito e procura as provas de que é golpe, sem clicar em nada. É tudo de mentira.",
        FILE_START,
        (("Phishing", "mensagem falsa feita para roubar senha ou dinheiro."),
         ("Domínio", "o nome de um site, como banco.example."),
         ("Extensão", "o final do nome de um arquivo, que diz o tipo dele.")),
        "mensagem.txt", MAIL,
    ),
    Room(
        "startup", "O intruso na inicialização", DEFENSE, "Médio", 10,
        "O PC da Ana ficou lento. Você listou o que inicia com o Windows e com quem cada programa conversa.",
        (
            Task("Qual item da lista é o suspeito?",
                 ("Olhe a primeira tabela, uma linha por programa.",
                  "Na coluna ASSINADO POR, procure quem não tem assinatura.",
                  "Confira o CAMINHO: a pasta Temp guarda coisas passageiras, não programas.",
                  "Leia o nome letra por letra e escreva como está."),
                 ("Um programa instalado direito não costuma morar na pasta Temp.", "Repare nas letras e nos números dos nomes."),
                 "svch0st, com zero no lugar do o. O verdadeiro é svchost, assinado pela Microsoft e em C:\\Windows\\System32.",
                 ("svch0st", "svch0st.exe")),
            Task("Com qual endereço ele conversa?",
                 ("Em Filtrar linhas, escreva o nome do suspeito.",
                  "Olhe a linha que veio da parte CONEXOES ABERTAS.",
                  "Escreva o endereço, que são quatro números com pontos."),
                 ("Use o filtro com o nome do programa.",),
                 "198.51.100.23, de 60 em 60 segundos. Contato em intervalo certo sugere um programa esperando ordens.",
                 ("198.51.100.23", "198.51.100.23:4444")),
            Task("Qual destas ações vem primeiro: apagar o arquivo, desligar a rede ou formatar o PC?",
                 ("Imagine cada ação sendo a primeira.",
                  "Apagar ou formatar destrói as provas, e enquanto isso o programa continua conversando.",
                  "Escreva a ação que corta essa conversa sem apagar nada."),
                 ("Conter vem antes de limpar.",),
                 "Desligar a rede. Isso corta o contato e guarda as provas. Depois se examina, se remove e se trocam as senhas em outro aparelho.",
                 ("desligar a rede", "rede", "desligar rede")),
        ),
        "Olhe de vez em quando o que inicia no seu PC, em Gerenciador de Tarefas, Aplicativos de inicialização. Em Segurança, Pentest, "
        "Conexões deste PC mostra com quem os programas falam, e Conferir arquivo diz quem assinou.",
        "Você examina a lista de programas que abrem junto com o Windows e acha o que não deveria estar lá.",
        FILE_START,
        (("Assinatura", "prova de quem fez o programa."),
         ("Pasta Temp", "lugar de arquivos passageiros."),
         ("Conter", "impedir que o problema cresça, antes de limpar.")),
        "inicializacao.txt", STARTUP,
    ),
    Room(
        "ports", "Portas demais", DEFENSE, "Fácil", 10,
        "O PC da lanchonete tem vários serviços ligados. Reduza o que fica exposto sem parar a loja.",
        (
            Task("Qual porta está aberta para todos, mas só este PC precisa dela?",
                 ("Olhe a coluna ESCUTA EM. 0.0.0.0 quer dizer que qualquer aparelho da rede alcança.",
                  "Nessas linhas, leia a coluna QUEM PRECISA.",
                  "Ache a linha em que só o próprio PC precisa e escreva o número da porta."),
                 ("Compare a coluna ESCUTA EM com a coluna QUEM PRECISA.", "É a do banco de dados."),
                 "3306, o banco de dados. Quem alcança a rede pode tentar entrar nele direto, sem passar pelo site.", ("3306",)),
            Task("Em qual endereço esse serviço deveria escutar?",
                 ("Existe um endereço que sempre significa este mesmo computador.",
                  "Um dos serviços da tabela já o usa. Procure na coluna ESCUTA EM.",
                  "Escreva esse endereço."),
                 ("Veja onde a porta 3389 escuta.",),
                 "127.0.0.1. Assim o site, que está no mesmo PC, continua funcionando, e a rede não alcança.", ("127.0.0.1", "localhost")),
            Task("Qual serviço pode ser desligado de vez? Escreva a porta.",
                 ("Leia a coluna QUEM PRECISA até achar ninguem.",
                  "Escreva o número da porta dessa linha."),
                 ("Leia a última coluna.",),
                 "3389, a área de trabalho remota. Mesmo fechada para a rede, é um programa a mais para atualizar.", ("3389",)),
        ),
        "Faça o mesmo no seu PC: em Segurança, Pentest, verifique as portas de 127.0.0.1 e explique cada uma. O que ninguém usa, desligue.",
        "Você decide o que um computador deve deixar aberto. Cada porta é um programa esperando contato.",
        FILE_START,
        (("Porta", "número que diz com qual programa do computador se quer falar."),
         ("0.0.0.0", "aceita contato de qualquer aparelho que alcance o PC."),
         ("Escutar", "esperar contato numa porta.")),
        "servicos.txt", PORTS,
    ),
    Room(
        "query", "Conserte a consulta", DEFENSE, "Médio", 10,
        "Você já viu, ou vai ver, como se entra sem senha na lanchonete. Agora escreva a correção.",
        (
            Task("Escreva o comando de um jeito que o texto digitado nunca vire comando.",
                 ("Copie do arquivo a linha que começa com SELECT e cole no campo.",
                  "Apague '{nome}', com as aspas, e escreva ? no lugar.",
                  "Faça o mesmo com '{senha}'.",
                  "Clique em Conferir. O Taskfy testa o seu comando num banco de mentira, com a senha certa, com a errada e com o ataque."),
                 ("Em vez de colar o texto dentro do comando, marque o lugar dele.", "O sinal que marca o lugar é o ponto de interrogação, sem aspas."),
                 "SELECT nome FROM usuarios WHERE nome = ? AND senha = ?\nO comando é entendido antes de os valores chegarem. "
                 "Por isso a aspa digitada é só uma letra.",
                 check=QUERY),
        ),
        "Vale para qualquer linguagem: procure no seu código comandos montados com + ou f\"...\" e troque por parâmetros.",
        "Você conserta a falha da sala Entrar sem senha. Não precisa saber programar: é trocar dois pedaços de uma linha.",
        FILE_START,
        (("Consulta", "um comando que pergunta algo ao banco de dados."),
         ("Parâmetro", "valor entregue separado do comando, no lugar marcado por ?."),
         ("SELECT", "a palavra que começa uma consulta.")),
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
