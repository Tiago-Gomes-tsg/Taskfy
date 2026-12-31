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

1. Um aparelho do grupo mostra um código de 12 letras e números, que vale 10 minutos, uma vez e no máximo 50 tentativas.
2. O aparelho novo prova que conhece o código, e o outro também. As provas incluem os certificados que cada um viu, então alguém no meio da conexão não consegue entrar.
   Na mesma rede também dá para entrar sem código (`taskfy/link/knock.py`): o aparelho pede, o computador mostra o nome dele com o botão Permitir, e nada é entregue antes do clique. As duas telas mostram um número de 6 dígitos feito com os certificados que cada lado viu, e ele é diferente se houver alguém no meio. Os dois lados esperam a pessoa confirmar que o número é igual. Só endereços da rede local podem pedir, um pedido por vez, e uma recusa fecha a porta por 1 minuto.
3. Os dois guardam a impressão digital do certificado do outro e uma senha só deles. Toda conexão usa TLS, e nada é enviado antes de a impressão digital conferir.
4. Quem já é do grupo apresenta o novo aparelho aos demais. Um aparelho removido é recusado na hora por quem o removeu, e pelos outros assim que eles sincronizarem.
5. Cada aparelho guarda quem trouxe os outros (`brought`). Ao remover um, a página mostra os que entraram por ele, para saírem juntos. De quem já estava no grupo antes disso existir, a origem não é conhecida.
6. Uma remoção contada por outro computador vale na hora, mas pode ser desfeita aqui por 30 dias (`taken_out` e `bring_back`; no celular, `takenOut` e `bringBack`). A volta tem data mais nova que a remoção, então os demais também a aceitam. Um celular não remove ninguém do grupo.

A identidade e as senhas ficam em `secrets`, fora do backup. No Windows, a chave que abre as senhas é protegida para o usuário do Windows, então uma cópia da pasta não abre em outra conta ou outro computador. Depois da atualização, só esta versão ou uma mais nova abre as senhas. Quem ainda não provou ser do grupo tem poucos lugares e 20 segundos para isso (`_Guests`, em `taskfy/link/http.py`), e as datas de entrada e de remoção contadas por outro aparelho não valem quando estão no futuro. A porta é a 47810 (TCP), e a descoberta na rede local usa a 47811 (UDP). Com dois usuários do Windows usando o Taskfy ao mesmo tempo, o segundo fica com a primeira livre entre 47812 e 47819, e cada um guarda a sua em `link.port`. Os dois ouvem a descoberta. Enquanto ninguém escolhe um nome para o computador, ele aparece como "PC (pessoa)", com o nome do perfil ou o do usuário do Windows. A conexão vem desligada.

## Sincronização

`SyncEngine` compara as tabelas com a última sincronização e transforma cada diferença em uma versão nova do registro. Entre duas versões, vale a mais recente. O programa não precisa avisar que gravou algo.

- Para sincronizar uma tabela nova, acrescente um `Kind` em `KINDS`, em `taskfy/link/sync.py`. Colunas com caminhos ou estado de um só computador vão em `skip`.
- Sincronizam: nome e foto do perfil, categorias, prioridades, modelos, tarefas com subtarefas, foco concluído, baralhos, cartões, revisões, repositórios de leitura, séries e episódios de anime, progresso de leitura e cadernos com fontes e anotações, a lista de materiais de estudo com o que foi visto e a marca "só para mim", deveres de casa, etapas da trilha de Segurança e títulos lidos direto do site, com a página.
- Também sincroniza a academia: exercícios, treinos com seus itens e cada série feita. Exercícios e treinos de mesmo nome viram um só. As contas ficam em `gym_service.py` e se repetem em `celular/src/academia.js`: mude nos dois. O que um treino planeja pode ser uma faixa: a coluna que termina em `_max` guarda o fim dela, ou 0.
- Como o peso é contado fica na coluna `counts` do exercício. Uma série ou carga só tem a dela quando foi anotada de um jeito que mudou depois (`-` é o não informado); vazia, segue o exercício. Os trechos feitos com menos peso ficam em `drops`, como `15x4 10x3`, na mesma série. As contas estão em `gym_service.py` e em `celular/src/academia.js`: mude nos dois.
- A ligação entre a tarefa de um treino e a academia não é gravada: sai dos nomes das etapas, em `workout_tasks.py`, repetido em `treinos.js`. Só o aparelho em que a pessoa marca grava, e o resultado viaja como qualquer tarefa ou série.
- Uma data com outro treino, descanso ou falta dispensada é um registro `gym_day`, com a data como chave: vai inteiro, e o mais novo vence. O que está pendente não é gravado, sai das contas de `workout_days.py` e `planner.py`, repetidas em `reposicao.js` e `planejador.js`.
- O treino que a pessoa finalizou é um registro `gym_end`, com a data como chave. Reabrir apaga só esse registro. O resumo sai sempre das séries, em `workout_end.py` e `treino_feito.js`: mude nos dois.
- As opções de um exercício do treino são registros `gym_option`, ligados ao item (`gym_item`) e ao exercício. Em um treino, cada exercício tem um lugar só: se dois aparelhos o puserem em dois, vale o primeiro. As contas estão em `options` e `places`, de `gym_service.py` e `celular/src/academia.js`: mude nos dois.
- O cronômetro do cardio não viaja: fica no aparelho em que começou (`cardio_service.py` e `celular/src/cardio.js`), e os outros recebem a série quando ele termina.
- O horário da academia que acompanha uma troca é um compromisso de uma data só (`routine_item`), com a marca começada por `gym|`. Só o aparelho em que a pessoa trocou grava, em `follow_workout` de `schedule_service.py` e em `followWorkout` de `cronograma.js`: mude nos dois.
- Da academia também vão a carga anotada à mão (`gym_load`, uma por dia), a foto do exercício (`gym_photo`, um JPEG pequeno em base64) e as medidas do corpo (`body_measure`, uma por medida e dia) com as observações da avaliação (`body_note`, uma por dia). As medidas ficam em `body_service.py` e `celular/src/corpo.js`: mude nos dois. O agente lê com `ver_relatorio` e anota com `anotar_corpo`.
- O relatório da academia não é gravado: sai das séries e das medidas, em `gym_report.py` e `celular/src/relatorio_academia.js`.
- O desenho de um exercício viaja só como texto, na coluna `drawing`: vazio segue o nome, `-` é nenhum, e o resto é uma chave de `taskfy/resources/exercicios.json`. As imagens já vão nos dois programas. A comparação de nomes fica em `gym_service.py` e em `celular/src/academia.js`: mude nos dois.
- As metas viajam como `achievement`. Os recordes não: cada aparelho calcula os seus a partir das séries, então corrigir uma série corrige a conquista. Uma área nova registra o que sabe contar em `AchievementService` e em `celular/src/conquistas.js`.
- Também sincroniza o cronograma: rotina, compromissos, matérias, semana, estudos de cada dia, sequências e pausas. Cada estudo tem uma marca feita do horário e do dia, então os dois aparelhos montam a mesma semana e criam cada tarefa uma vez só. As contas ficam em `planner.py` e `schedule_service.py` e se repetem em `celular/src/planejador.js` e `celular/src/cronograma.js`: mude nos dois. `celular/testes/cronograma.test.js` compara os resultados.
- Também sincronizam as finanças: lançamentos, contas, metas e o que foi guardado nelas. Cada linha do extrato tem uma marca calculada do próprio conteúdo, então o mesmo extrato importado nos dois aparelhos conta uma vez, e uma conta paga nos dois também. As regras ficam em `money_service.py` e `statement.py` e se repetem em `celular/src/financas.js` e `celular/src/extrato.js`: mude nos dois. `celular/testes/financas.test.js` compara os dois lados.
- O patrimônio também vai: os lugares e bens (`money_place`), o que entrou, saiu ou passou a valer (`money_move`) e a descrição e o lugar de cada valor das metas. As regras ficam em `worth_service.py` e se repetem em `celular/src/patrimonio.js`. Um aparelho com a versão anterior guarda o que não conhece e mostra depois de atualizar. As taxas do Banco Central não são sincronizadas: cada aparelho busca as suas.
- Também sincronizam as notas (`note`). No computador, `taskfy/core/shared_notes.py` compara a pasta de notas com a tabela `notes` antes de cada troca e grava na pasta o que chegou depois dela. O `uid` vem do caminho em minúsculas. `hash` são 12 dígitos do SHA-256 do texto, e `before` guarda os das últimas 200 versões. Se uma nota chega e o `hash` da que está aqui não aparece no `before` dela, as duas foram mudadas sem se conhecer: a daqui vira outra nota, com um nome que todo aparelho calcula igual. Apagar só marca `deleted_at` e esvazia o texto, então escrever em um aparelho vale mais que apagar em outro. As contas se repetem em `celular/src/versoes.js`: mude nos dois. `celular/testes/notas.test.js` compara os dois lados. Imagens e outros anexos não sincronizam.
- Um título lido no site espera o repositório dele chegar. As senhas dos repositórios só passam pelas [contas](#contas-de-um-aparelho-para-outro).
- A foto do perfil (`photo`) é um JPEG de até 384 pixels em base64, sem os dados da câmera. Vazio é sem foto, e nulo é de uma versão que ainda não a enviava. O nível não sincroniza: cada aparelho calcula o seu com os mesmos dados, em `gamification_service.py` e `celular/src/perfil.js`. Mude nos dois.
- Não sincronizam: configurações, senhas, imagens de tarefas, notas de livros, ligações entre tarefa e livro, fila de música e séries lidas de uma pasta.
- O progresso de leitura pertence ao conteúdo do arquivo e espera o arquivo chegar.
- Restaurar um backup conta como uma edição: o que foi restaurado vale para o grupo todo.

`POST /sync` recebe e devolve registros neste formato, que o aplicativo de celular também usa:

```json
{"uid": "32 dígitos hexadecimais", "kind": "task", "version": "ms-contador-aparelho", "deleted": false, "data": {}}
```

## Contas de um aparelho para outro

Uma conta conectada em um computador pode passar para os outros aparelhos da mesma pessoa. O computador está em `taskfy/link/accounts.py`, e o celular em `celular/src/contas.js`. Só vai com dois cliques: **Passar contas** no computador que tem as contas (ou a caixa no aviso de entrada de um aparelho novo, que vem desmarcada) e **Receber** no outro. Depois disso, o que for conectado ou trocado lá também passa, na sincronização, no máximo uma vez por minuto.

- `GET /contas`: a lista, com `id`, `name`, `sign_in` (falta entrar) e `mark`, que muda quando a conta muda. Nenhuma senha vai na lista. Responde 403 enquanto a pessoa não permitiu aquele aparelho.
- `POST /contas/receber` (`{"ids": ["github"]}`): os valores do que foi pedido. Responde 409 enquanto a senha do par ainda é conhecida pelo aparelho que apresentou os dois.

| Conta | O que passa | Por quê |
| --- | --- | --- |
| GitHub, Steam, Gemini, Hermes, Home Assistant, navios da Noruega, repositórios de leitura, Jellyfin | Tudo | É uma chave ou senha da própria pessoa, e funciona em mais de um aparelho |
| Spotify | Só o Client ID | O Spotify [pode trocar o acesso ao renovar](https://developer.spotify.com/documentation/web-api/tutorials/refreshing-tokens), e o antigo deixa de valer: dois aparelhos com o mesmo acesso se derrubariam |
| Google | Só o cadastro do aplicativo, entre computadores | O Google [pede um cadastro para cada plataforma](https://developers.google.com/identity/protocols/oauth2/policies). Cada aparelho entra uma vez |
| Discord | Só o Application ID | O Discord autoriza em cada computador, com um clique |
| Claude e os outros agentes com plano | Nada | A Anthropic [não deixa outro programa guardar nem repassar o login do plano](https://code.claude.com/docs/en/legal-and-compliance). O celular usa o plano pelo computador |
| OBS | Nada | A senha é do OBS de cada computador |

Regras que valem nos dois lados:

- O que a pessoa conectou no aparelho nunca é trocado, e o que ela desconectou nele não volta sozinho.
- Uma conta recebida não é oferecida adiante. Quem passa é só o aparelho em que ela foi conectada.
- A senha de um repositório ou servidor só entra se o endereço dele já está na lista do aparelho.
- O Hermes só passa com um endereço `https`.
- Remover um aparelho ou conectar de novo apaga a permissão e a escolha. O que ele já recebeu continua nele: para cortar de vez, troque a chave no site do serviço. O Taskfy avisa disso ao remover.
- O celular recebe GitHub, o Client ID do Spotify, repositórios e Jellyfin, e usa o resto pelo computador. As contas conectadas no celular não vão para o computador.

No Windows as senhas ficam em `secrets`, presas ao usuário do Windows. No Android elas são cifradas por uma chave do Android Keystore (`Cofre.java`), que não sai do celular. `tests/test_accounts.py` e `celular/testes/contas.test.js` conferem tudo isso com contas inventadas.

## Arquivos

Cada aparelho publica a lista dos arquivos das pastas escolhidas, sem os caminhos. Arquivos com o mesmo conteúdo viram um item com várias cópias. `download` copia para o aparelho e confere o conteúdo, e `stream_url` dá um endereço local para usar o arquivo sem baixar.

O celular não atende pedidos, então ele mesmo envia os arquivos dele, com `POST /files/<sha256>?position=0&size=9000&name=foto.jpg`. O corpo é um pedaço do arquivo, de até 32 MB, e a resposta `{"position": 4000}` diz onde começa o próximo. Um primeiro pedido sem corpo pergunta de onde continuar. No fim o computador confere o conteúdo e guarda o arquivo em Baixados.

## Agente de IA

O agente trabalha no computador, e os outros aparelhos usam os endereços de `taskfy/ui/agent_remote.py`. Todos respondem 403 até a pessoa liberar o uso em Agente, Conexões, naquele computador.

- `GET /agente`: IAs, projetos, conversas com o estado (`waiting`, `busy` ou vazio), tokens do mês, os modos (`modes`), o modo em que uma conversa começa (`mode`) e os limites do plano (`limits`). O modo `free` só pode ser ligado no próprio computador.
- `GET /agente/conversa/<id>?desde=0`: mensagens a partir de `desde`, o texto sendo escrito (`writing`) e o pedido que espera resposta (`asked`). `next` é o `desde` da próxima consulta. Uma mensagem de ferramenta volta quando muda.
- `POST /agente/mensagem`: `{"thread": 1, "text": "oi"}`, ou `project`, `engine`, `model`, `mode` e `agent` para começar uma conversa. Com o limite do mês atingido, só aceita com `over_limit`.
- Um pedido pode mudar sem mudar de `id`. Compare o pedido inteiro antes de manter na tela o que a pessoa vai aceitar.
- As conversas têm `light`: verdadeiro nas leves, sem skills, plugins e servidores MCP. Em `GET /agente`, `light` diz como começa uma conversa fora de um projeto. O campo também vale em `POST /agente/mensagem` e em `POST /agente/conversa/<id>`. Um computador antigo não manda esse campo.
- `POST /agente/preparar` com os mesmos campos de uma conversa nova, ou `{"thread": 1}`: abre o Claude antes da mensagem. Nada é enviado a ele.
- `POST /agente/reserva` com `{"thread": 1}` passa a última pergunta para a IA de reserva e devolve a conversa nova em `thread`. Em `GET /agente/conversa/<id>`, `reserve` traz o nome dessa IA quando o Claude não pôde responder.
- `POST /agente/modelo` com `{"place": "id"}` escolhe o computador que responde com o modelo gratuito: vazio é o automático, e `aqui`, o próprio. Em `GET /agente`, `local` traz a escolha e os computadores. Uma mensagem dele traz em `detail` quem respondeu.
- `GET /modelo`: se este computador empresta o modelo agora (`ready`, `note`), qual é, a placa e a velocidade. `POST /modelo/conversa` com `messages` e `tools` devolve as linhas do llama.cpp. Não depende da liberação do agente, porque só escreve texto e não usa ferramentas. Só aparelhos do grupo, como em todos os endereços.
- `POST /agente/resposta`: `{"thread": 1, "request": "id", "option": "allow"}`. `POST /agente/parar`: `{"thread": 1}`.
- `POST` e `DELETE /agente/conversa/<id>`, `POST /agente/projeto`, `DELETE /agente/projeto/<id>`, `GET /agente/skills/<ia>`.
- `POST /agente/conversa/<id>` muda `title`, `mode`, `model`, `project_id` e `agent`. `POST /agente/copia` com `{"thread": 1}` cria uma cópia.
- `GET`, `POST` e `DELETE /agente/perfis`: os agentes que a pessoa criou. `POST /agente/anexo` com `name` e `data` (base64, até 20 MB) guarda um arquivo no computador e devolve o `path`, que vai no texto da mensagem.
- `GET /agente/sessoes`: conversas do Claude Code feitas fora do Taskfy. `POST` com `{"ids": ["..."]}` traz uma cópia de cada e devolve `threads`.
- `GET /agente/mcp`: servidores MCP e o estado de cada um. `POST` com `name` e `address` adiciona um pelo endereço, e `DELETE /agente/mcp/<nome>` remove. Os que são programas só são adicionados no computador.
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
- Discord, OBS e casa (`taskfy/ui/live_remote.py`): `GET` e `POST /controle/transmissao` (`action`: `mic_mute`, `scene`, `record` ou `obs_mute` com `name`; e `value`), `GET` e `POST /controle/casa` (`id`, `on`). Pedem a permissão de controlar o computador. Por aqui nenhuma senha sai do computador, e conectar só é possível nele.

As funções das janelas ficam em `taskfy/integrations/system/desktop.py` e servem a qualquer parte do programa, fora da thread da interface: `list_windows()`, `focus_window(id)`, `minimize_window(id)` e `close_window(id)`, que devolve falso se a janela continuou aberta.
- `restart` e `shutdown` esperam 30 segundos. Dá para cancelar pelo aparelho ou no próprio computador. Programas com algo por salvar podem impedir o desligamento, porque o Taskfy não força o fechamento.

## Tela ao vivo

Ver e usar a tela de um computador a partir do celular ou de outro computador (`taskfy/ui/screen_remote.py`). Vem desligada. Quem entra precisa de uma escolha por aparelho, `Só ver` ou `Ver e controlar`, feita na página Tela remota do próprio computador, ou de alguém que aceite o pedido na hora. Aceitar uma vez não libera mais nada; marcar Deixar sempre guarda a escolha e liga o controle do computador. Um aparelho por vez. Enquanto alguém vê, um aviso com o botão Encerrar fica por cima das janelas, e quem foi encerrado espera 60 segundos para voltar. Nenhum agente de IA tem uma ferramenta para isto, de propósito.

- `POST /controle/ao-vivo/pedir` com `{}`: mostra o pedido no computador e responde `{state}`, `waiting` ou `allowed`. Espera até 1 segundo, e o aparelho repete. Sem repetição por 4 segundos, o pedido some. 403 quando recusado, ou quando os pedidos estão desligados.
- `POST /controle/ao-vivo/abrir` com `{key}`, a chave pública do aparelho para o acesso completo, opcional: `{session, control, screens: [{width, height}], rate, can}`. `can` diz o que este computador entende: `hold`, `copy` e `files`. Um computador antigo não manda. Os outros pedidos levam `session`.
- `GET /controle/ao-vivo/quadro?session=&screen=&kind=&seen=`: espera até 1 segundo por uma mudança depois da imagem `seen`. `kind` é `fast`, `even` ou `sharp`. A resposta é binária: 4 bytes com o tamanho do cabeçalho, o cabeçalho em JSON (`number`, `screen`, `screens`, `cursor`, `note`, `width`, `height`, `pointer`, `copied`, `spent`, `parts: [[x, y, largura, altura, bytes]]`) e os pedaços em JPEG, na ordem. Com `seen=0` vem a tela inteira. Quem vê pede a próxima imagem só depois de desenhar, então uma rede lenta recebe menos imagens, nunca imagens atrasadas. `note` é `locked`, `administrator`, `failed` ou vazio. `full` vem com um desafio quando o aparelho tem o acesso completo. `pointer` é a forma do cursor. `copied` muda quando algo é copiado lá, menos o que parece ser senha. `spent` são os milissegundos gastos no computador: o resto do tempo é da rede, e com ele quem vê escolhe a qualidade sozinho.
- `POST /controle/ao-vivo/mao` com `{session, screen, events}`, até 200 por pedido: `move`, `down`, `up` e `click` (`x` e `y` de 0 a 1, `button`, `with`), `wheel` (`x`, `y`), `key` (`key`, `with`), `press` e `release` (`key`), `free` (solta tudo) e `text` (`text`). No máximo 12 teclas apertadas, e todas são soltas quando o acesso termina. `look` não faz nada: só avisa que o aparelho continua ali. Quem envia nunca repete um pedido que talvez tenha chegado. Com `full`, o pedido é `{session, signed: {count, text, sign}}`, em que `text` é o JSON `{screen, events}` e `sign` assina `taskfy-acesso-1`, o desafio, `count` e `text`, um por linha.
- `GET /controle/ao-vivo/som?session=&seen=`: no mesmo formato, com `{last, failed}` e o som em 16 bits, estéreo, a `rate` amostras por segundo.
- `POST /controle/ao-vivo/copiar` com `{session}` responde o que está copiado: `text`, `image` (PNG em base64) ou `files: [{name, size}]`. Com `text`, `image` ou `files: [sha256]`, deixa pronto para colar. Os arquivos precisam ter chegado antes por `POST /files/<sha256>`.
- `GET /controle/ao-vivo/arquivo?session=&index=&name=`: um dos arquivos copiados no computador. Pastas não vão.
- `POST /controle/ao-vivo/fechar`. Com `back`, um acesso aceito na hora ainda vale por 5 minutos, para quem só saiu do aplicativo. Sem pedidos por 12 segundos, o acesso também termina.
- `POST /celular/tela`: um JPEG da tela do celular no corpo. Responde `{go}`, falso quando o computador parou de ver. Um corpo vazio avisa que o celular parou. O computador só vê.

Erros: 403 sem permissão ou logo depois de Encerrar, 409 com outro aparelho usando, 410 quando o acesso terminou.

O Windows não deixa um programa comum ver nem tocar na tela de bloqueio e nos pedidos de administrador, e ignora os toques nas janelas abertas como administrador. Para isso existe o [acesso completo](acesso-completo.md), que vem desligado.

No celular, a tela só é transmitida enquanto está aberta: sair da página, trocar de aplicativo ou apagar o celular encerra. O botão Encerrar fecha só a tela, e os aparelhos continuam conectados. Nos dados móveis, com a economia ligada, a qualidade automática fica no menor tamanho e vêm no máximo 6 imagens por segundo. O valor mostrado como gasto é aproximado.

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

Com os avisos de prazo ligados, o celular leva também `tasks`, a marca da última lista de prazos que recebeu. Se a do
computador é outra, a resposta traz `tasks` com `mark`, `items`, `fires` e `day`. Cada item tem o `id` e a `version` da
sincronização, então vale a versão mais nova, e `at` 0 é uma tarefa que não avisa mais. Assim o que é concluído ou adiado
no computador para de avisar no celular com o aplicativo fechado. O computador lê isso no máximo uma vez por minuto ou
quando uma tarefa muda, e só se um celular pediu (`taskfy/link/reminders.py`, `celular/src/avisos.js`, `Lembretes.java`).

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
