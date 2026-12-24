# Conexão entre aparelhos

Os aparelhos de uma pessoa formam um grupo e falam direto uns com os outros. Não há servidor nem cadastro: a conta é o grupo. O código fica em `taskfy/link` e chega às outras partes como `services.link`.

## Como outra parte do Taskfy usa a conexão

Para atender pedidos dos outros aparelhos, registre um endereço quando criar seu serviço. Só aparelhos do grupo chegam até ele, e `request.device_id` diz qual foi.

```python
from taskfy.link.http import StreamReply

services.link.routes.add("GET", "/saude", lambda request: {"cpu": 12})
services.link.routes.add("GET", "/tarefa/<id>", lambda request: {"id": request.params["id"]})

# Resposta aos poucos, como o texto de um agente de IA: uma linha JSON por pedaço.
services.link.routes.add("POST", "/agente/mensagem", lambda request: StreamReply(pedacos(request.json())))
```

Para pedir algo a outro computador, fora da thread da interface:

```python
dados = services.link.ask(device_id, "GET", "/saude")

with services.link.request(device_id, "POST", "/agente/mensagem", {"texto": "oi"}) as resposta:
    for linha in resposta.lines():
        ...
```

- `services.link.devices()` lista os aparelhos e `online(device_id)` diz se algum falou nos últimos 90 segundos.
- `services.link.listen(funcao)` avisa quando mudam `"devices"`, `"data"` ou `"library"`. O aviso vem de outra thread.
- Falhas chegam como `LinkError`, com mensagem pronta para mostrar. `UnreachableError` é aparelho desligado ou fora de alcance.
- O celular faz pedidos, mas não atende: `request` para ele falha. O que o celular precisa saber deve estar em um endereço que ele consulte.
- Estar no grupo dá acesso a todos os endereços. Um endereço que executa comandos ou gasta dinheiro deve pedir a própria confirmação.

## Quem entra

1. Um aparelho do grupo mostra um código de 12 letras e números, que vale 10 minutos, uma vez e no máximo 5 tentativas.
2. O aparelho novo prova que conhece o código, e o outro também. As provas incluem os certificados que cada um viu, então alguém no meio da conexão não consegue entrar.
   Na mesma rede também dá para entrar sem código (`taskfy/link/knock.py`): o aparelho pede, o computador mostra o nome dele com o botão Permitir, e nada é entregue antes do clique. As duas telas mostram um número de 6 dígitos feito com os certificados que cada lado viu, e ele é diferente se houver alguém no meio. Só endereços da rede local podem pedir, um pedido por vez, e uma recusa fecha a porta por 1 minuto.
3. Os dois guardam a impressão digital do certificado do outro e uma senha só deles. Toda conexão usa TLS, e nada é enviado antes de a impressão digital conferir.
4. Quem já é do grupo apresenta o novo aparelho aos demais. Um aparelho removido é recusado na hora por quem o removeu, e pelos outros assim que eles sincronizarem.

A identidade e as senhas ficam em `secrets`, fora do backup. A porta é a 47810 (TCP), e a descoberta na rede local usa a 47811 (UDP). A conexão vem desligada.

## Sincronização

`SyncEngine` compara as tabelas com a última sincronização e transforma cada diferença em uma versão nova do registro. Entre duas versões, vale a mais recente. O programa não precisa avisar que gravou algo.

- Para sincronizar uma tabela nova, acrescente um `Kind` em `KINDS`, em `taskfy/link/sync.py`. Colunas com caminhos ou estado de um só computador vão em `skip`.
- Sincronizam: nome do perfil, categorias, prioridades, modelos, tarefas com subtarefas, foco concluído, baralhos, cartões, revisões, repositórios de leitura, séries e episódios de anime, progresso de leitura e cadernos com fontes e anotações, etapas da trilha de Segurança e títulos lidos direto do site, com a página.
- Também sincroniza a academia: exercícios, treinos com seus itens e cada série feita. Exercícios e treinos de mesmo nome viram um só. As contas ficam em `gym_service.py` e se repetem em `celular/src/academia.js`: mude nos dois.
- Também sincronizam as finanças: lançamentos, contas, metas e o que foi guardado nelas. Cada linha do extrato tem uma marca calculada do próprio conteúdo, então o mesmo extrato importado nos dois aparelhos conta uma vez, e uma conta paga nos dois também. As regras ficam em `money_service.py` e `statement.py` e se repetem em `celular/src/financas.js` e `celular/src/extrato.js`: mude nos dois. `celular/testes/financas.test.js` compara os dois lados.
- Um título lido no site espera o repositório dele chegar. As senhas dos repositórios não sincronizam.
- Não sincronizam: configurações, senhas, imagens de tarefas, notas de livros, ligações entre tarefa e livro, fila de música e séries lidas de uma pasta.
- O progresso de leitura pertence ao conteúdo do arquivo e espera o arquivo chegar.
- Restaurar um backup conta como uma edição: o que foi restaurado vale para o grupo todo.

`POST /sync` recebe e devolve registros neste formato, que o aplicativo de celular também usa:

```json
{"uid": "32 dígitos hexadecimais", "kind": "task", "version": "ms-contador-aparelho", "deleted": false, "data": {}}
```

## Arquivos

Cada aparelho publica a lista dos arquivos das pastas escolhidas, sem os caminhos. Arquivos com o mesmo conteúdo viram um item com várias cópias. `download` copia para o aparelho e confere o conteúdo, e `stream_url` dá um endereço local para usar o arquivo sem baixar.

O celular não atende pedidos, então ele mesmo envia os arquivos dele, com `POST /files/<sha256>?position=0&size=9000&name=foto.jpg`. O corpo é um pedaço do arquivo, de até 32 MB, e a resposta `{"position": 4000}` diz onde começa o próximo. Um primeiro pedido sem corpo pergunta de onde continuar. No fim o computador confere o conteúdo e guarda o arquivo em Baixados.

## Agente de IA

O agente trabalha no computador, e os outros aparelhos usam os endereços de `taskfy/ui/agent_remote.py`. Todos respondem 403 até a pessoa liberar o uso em Agente, Conexões, naquele computador.

- `GET /agente`: IAs, projetos, conversas com o estado (`waiting`, `busy` ou vazio) e tokens do mês.
- `GET /agente/conversa/<id>?desde=0`: mensagens a partir de `desde`, o texto sendo escrito (`writing`) e o pedido que espera resposta (`asked`). `next` é o `desde` da próxima consulta. Uma mensagem de ferramenta volta quando muda.
- `POST /agente/mensagem`: `{"thread": 1, "text": "oi"}`, ou `project`, `engine`, `model`, `mode` e `agent` para começar uma conversa. Com o limite do mês atingido, só aceita com `over_limit`.
- `POST /agente/resposta`: `{"thread": 1, "request": "id", "option": "allow"}`. `POST /agente/parar`: `{"thread": 1}`.
- `POST` e `DELETE /agente/conversa/<id>`, `POST /agente/projeto`, `DELETE /agente/projeto/<id>`, `GET /agente/skills/<ia>`.
- `POST /agente/conversa/<id>` muda `title`, `mode`, `model`, `project_id` e `agent`. `POST /agente/copia` com `{"thread": 1}` cria uma cópia.
- `GET`, `POST` e `DELETE /agente/perfis`: os agentes que a pessoa criou. `POST /agente/anexo` com `name` e `data` (base64, até 20 MB) guarda um arquivo no computador e devolve o `path`, que vai no texto da mensagem.
- `GET /agente/sessoes`: conversas do Claude Code feitas fora do Taskfy. `POST` com `{"id": "..."}` traz uma cópia.
- `GET /agente/plugins?busca=texto` e `POST /agente/plugins` com `{"action": "install", "id": "nome@catalogo"}`.
- `POST /agente/plugins/instalacao` com `{"ids": ["nome@catalogo"]}` instala vários, um depois do outro. `GET` no mesmo endereço mostra o andamento (`active` e `steps`, com o estado e o motivo de cada um). `DELETE` deixa de fora os que ainda estão na fila ou, com tudo terminado, limpa o resultado.

## Controle do computador

Endereços de `taskfy/ui/control_remote.py`. Todos respondem 403 até a pessoa liberar o controle em Aparelhos, naquele computador.

- `GET /controle`: música do Taskfy (`music`), som do Windows (`sound`, ou `null`), processador, memória, bateria, ações de energia que existem (`power`) e a que está esperando (`waiting`).
- `POST /controle`: `{"action": "volume", "value": 40}`, e responde com o estado novo. Ações: `music_toggle`, `music_next`, `music_previous`, `music_play`, `music_seek`, `music_volume`, `volume`, `mute`, `media_toggle`, `media_next`, `media_previous`, `open`, `lock`, `sleep`, `restart`, `shutdown` e `cancel`.
- `GET /controle/fila` e `GET /controle/programas`. `open` só aceita um `id` desta lista, nunca um comando.
- `GET /controle/janelas`: `{"windows": [{id, title, program, active, minimized, own}]}`. `POST /controle/janelas` com `{"action": "focus", "id": "..."}` responde `{done, windows}`. Ações: `focus`, `minimize` e `close`. `close` é o mesmo que clicar no X: o programa pode perguntar se quer salvar, e nesse caso `done` é falso e a janela continua aberta. Nada é encerrado à força.
- `POST /controle/tela` com `{"screen": 0}`: `{image, screens}`, um JPEG em base64 e quantas telas existem. Tem uma liberação própria em Aparelhos, desligada até a pessoa ligar.

- Steam, papel de parede e Spotify (`taskfy/ui/leisure_remote.py`): `GET` e `POST /controle/jogos` (`play`, `install`, `store`), `GET` e `POST /controle/papeis` (`use`, `random`, `start` e os comandos do programa), `POST /controle/figuras` com até 24 capas por pedido, `GET` e `POST /controle/spotify` e `POST /controle/spotify/lista`. Só telas com botões podem usar os endereços do Spotify, nunca o agente nem a voz.
- Rotinas (`taskfy/ui/routine_remote.py`): `GET /controle/rotinas` responde `{"routines": [{id, name, icon, programs, volume, wallpaper, summary}]}`. `GET /controle/rotinas/opcoes` traz os programas, os papéis de parede, os desenhos e os modelos. `POST /controle/rotinas` com `run` responde `{"problems": [...]}`, com o que não funcionou, e pode levar uns 12 segundos se o Wallpaper Engine estiver fechado. `save` e `remove` respondem a lista nova. `save` só aceita `id` do que este computador ofereceu, nunca um caminho ou um comando. As rotinas ficam em cada computador e não são sincronizadas, porque os programas são dele. Os passos do Discord, do OBS e da casa são `mic` (`mute`, `unmute` ou vazio), `scene`, `record` (`start`, `stop` ou vazio) e `home` (`[{id, on}]`). Um aparelho antigo não envia esses campos, e o que estava salvo continua. As opções trazem `obs`, `scenes`, `discord` e `home`.
- Discord, OBS e casa (`taskfy/ui/live_remote.py`): `GET` e `POST /controle/transmissao` (`action`: `mic_mute`, `scene`, `record` ou `obs_mute` com `name`; e `value`), `GET` e `POST /controle/casa` (`id`, `on`). Pedem a permissão de controlar o computador. Senhas e tokens nunca saem do computador, e conectar só é possível nele.

As funções das janelas ficam em `taskfy/integrations/system/desktop.py` e servem a qualquer parte do programa, fora da thread da interface: `list_windows()`, `focus_window(id)`, `minimize_window(id)` e `close_window(id)`, que devolve falso se a janela continuou aberta.
- `restart` e `shutdown` esperam 30 segundos. Dá para cancelar pelo aparelho ou no próprio computador. Programas com algo por salvar podem impedir o desligamento, porque o Taskfy não força o fechamento.

## Tela ao vivo

Ver e usar a tela de um computador a partir do celular ou de outro computador (`taskfy/ui/screen_remote.py`). Vem desligada. Pede a permissão de controlar o computador e uma escolha por aparelho, `Só ver` ou `Ver e controlar`, feita na página Tela remota do próprio computador. Um aparelho por vez. Enquanto alguém vê, um aviso com o botão Encerrar fica por cima das janelas, e quem foi encerrado espera 60 segundos para voltar. Nenhum agente de IA tem uma ferramenta para isto, de propósito.

- `POST /controle/ao-vivo/abrir`: `{session, control, screens: [{width, height}], rate}`. Os outros pedidos levam `session`.
- `GET /controle/ao-vivo/quadro?session=&screen=&kind=&seen=`: espera até 1 segundo por uma mudança depois da imagem `seen`. `kind` é `fast`, `even` ou `sharp`. A resposta é binária: 4 bytes com o tamanho do cabeçalho, o cabeçalho em JSON (`number`, `screen`, `screens`, `cursor`, `note`, `width`, `height`, `parts: [[x, y, largura, altura, bytes]]`) e os pedaços em JPEG, na ordem. Com `seen=0` vem a tela inteira. Quem vê pede a próxima imagem só depois de desenhar, então uma rede lenta recebe menos imagens, nunca imagens atrasadas. `note` é `locked`, `administrator`, `failed` ou vazio.
- `POST /controle/ao-vivo/mao` com `{session, screen, events}`, até 200 por pedido: `move`, `down`, `up` e `click` (`x` e `y` de 0 a 1, `button`, `with`), `wheel` (`x`, `y`), `key` (`key`, `with`) e `text` (`text`). Quem envia nunca repete um pedido que talvez tenha chegado.
- `GET /controle/ao-vivo/som?session=&seen=`: no mesmo formato, com `{last, failed}` e o som em 16 bits, estéreo, a `rate` amostras por segundo.
- `POST /controle/ao-vivo/copiar` com `{session, text}` guarda um texto para colar. Sem `text`, responde o que está copiado.
- `POST /controle/ao-vivo/fechar`. Sem pedidos por 12 segundos, o acesso também termina.
- `POST /celular/tela`: um JPEG da tela do celular no corpo. Responde `{go}`, falso quando o computador parou de ver. Um corpo vazio avisa que o celular parou. O computador só vê.

Erros: 403 sem permissão ou logo depois de Encerrar, 409 com outro aparelho usando, 410 quando o acesso terminou.

O Windows não deixa um programa comum ver nem tocar na tela de bloqueio e nos pedidos de administrador, e ignora os toques nas janelas abertas como administrador.

## Continuar ligado, copiar e colar e achar o celular

O celular só pergunta, nunca atende. Por isso ele deixa uma pergunta aberta no computador, que responde quando tem algo
a dizer ou depois de 50 segundos. No PC, isso fica em `taskfy/link/phones.py` e `taskfy/ui/phone_door.py`. No celular,
em `Linha.java` (a conversa), `Ligacao.java` (as escolhas e o que fazer) e `LigacaoService.java` (o aviso fixo que
mantém tudo vivo com o aplicativo fechado).

**No computador**, fechar a janela esconde o Taskfy no ícone ao lado do relógio, e a conexão continua. Sair do Taskfy,
no menu do ícone ou em Configurações, encerra de verdade. Abrir junto com o Windows é opcional
(`taskfy/integrations/system/startup.py`).

**No celular**, a ligação começa sozinha com o primeiro computador e pode ser desligada em Mais, Celular e computador.
Se ela cai, tenta de novo em segundos, depois a cada 2 minutos e, passada meia hora, a cada 10. Acender a tela, trocar de
rede ou reiniciar o celular faz tentar na hora. O Android ainda pode encerrar tudo com Forçar parada, com Parar na lista
de aplicativos ativos ou pelo limite de bateria do fabricante. Os dados sincronizam com o aplicativo aberto e no momento
em que ele sai da tela.

| Pedido | O que faz |
|---|---|
| `POST /celular/ligacao` | Conta as novidades e espera por pedidos do computador |
| `POST /celular/copiar` | Copia no computador o texto de `text` |
| `POST /celular/copiar/imagem` | Copia no computador a imagem do corpo |
| `GET /celular/imagem/<id>` | Entrega a imagem que o computador copiou |

A ligação leva `line` (a conversa conhecida), `done` (o último pedido feito), `wants` (o que o computador queria),
`allows` (o que o celular permite), `results` e `wait` (quanto a resposta pode esperar). A resposta traz `line`,
`wants` e `events`: `ring`, `quiet` e `clip`. Um pedido volta até
o celular confirmar o número dele, e o celular faz cada número uma vez só. `results` vai com
`wait` 0, porque só vale como entregue depois da resposta.

Copiar e colar precisa estar ligado nos dois aparelhos. O que parece ser uma senha não é copiado sozinho: as regras estão em `taskfy/core/private_text.py` e `Segredos.java`, conferidas com os mesmos exemplos.

As notificações do celular não são lidas nem mandadas, por escolha. Um aplicativo antigo que ainda as mande é ignorado, e
elas não são guardadas.

## Fora de casa

Cada computador informa os próprios endereços a cada sincronização, com o do Tailscale (100.64.0.0/10) entre os primeiros. Quem pede tenta um por um. O passo a passo está em [usar-fora-de-casa.md](usar-fora-de-casa.md).

## Saúde dos aparelhos

A página Ferramentas pede `GET /saude` aos computadores e recebe `{"facts": {...}}`. O celular não atende pedidos, então envia a própria análise com `POST /saude` e o mesmo formato. Cada computador guarda a última análise recebida.

```json
{"facts": {
  "kind": "phone", "name": "Celular", "system": "Android 16", "processor": "", "booted_at": "2026-12-20T08:00:00+00:00",
  "volumes": [{"name": "Interno", "free": 1000, "total": 9000}],
  "memory": {"total": 8000, "available": 3000},
  "battery": {"design": 5000, "full": 4600}, "reboot_pending": false
}}
```

Tamanhos em bytes. O que o aparelho não souber fica de fora e aparece como "não foi possível verificar". As regras estão em `taskfy/core/tools/health.py`.
