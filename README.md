# Taskfy

Aplicativo de computador para organizar tarefas, foco e estudos. Funciona offline, guarda tudo no seu computador e não pede cadastro. A conexão com o Google é opcional.

![Tela Hoje do Taskfy](docs/screenshots/taskfy-hoje.png)

## O que ele faz

**Tarefas**
- Criação em uma linha: `Pagar luz amanhã 18h #casa !alta todo mês` já preenche prazo, categoria, prioridade e repetição.
- Lista, Kanban com arrastar e soltar, Tabela e Calendário mensal.
- Subtarefas, notas, imagens, modelos, repetição e lixeira. Concluir, arquivar e mover para a lixeira podem ser desfeitos.
- Avisos de prazo.

**Foco e estudo**
- Cronômetro de foco que sobrevive ao fechamento do app.
- Estante de EPUB, PDF e quadrinhos em CBZ ou ZIP. Trechos do texto viram tarefas ou flashcards.
- Repositórios de livros e mangás: navegue, busque, leia online ou baixe para a estante.
- Estudar: baralhos com revisão espaçada, múltipla escolha e resposta escrita, tudo também pelo teclado.
- Cadernos: junte PDF, EPUB, Word, texto e livros da Estante por assunto. A busca mostra o trecho e a página de origem. Com uma IA ligada, também responde perguntas, resume e cria cartões.
- Importação de cartões em CSV ou TXT (`pergunta;resposta`), inclusive o texto exportado pelo Anki.
- Player de músicas locais, com fila, ordem aleatória e pastas inteiras.

**Academia**
- Exercícios de uma lista pronta ou criados por você, e treinos com dias da semana. O treino do dia já abre sozinho.
- Registro de cada série com carga e repetições, só repetições ou tempo, ao lado do que você fez da última vez.
- Evolução por exercício: maior carga, volume, estimativa da carga máxima e últimos treinos.
- No celular, a mesma academia com botões grandes e contagem de descanso. Funciona sem internet e sincroniza com o computador depois.

**Finanças**
- Gastos e entradas do mês por categoria, contas a vencer (com repetição e parcelas) e metas: juntar um valor ou gastar no máximo tanto por mês.
- Lance à mão ou importe o extrato que você baixou do banco, em OFX ou CSV. Importar o mesmo período outra vez não repete nada.
- Nada é ligado ao banco e nenhuma senha é pedida. Os dados ficam nos seus aparelhos. Eles só saem se você perguntar das finanças à Irmã Olho, porque a IA escolhida recebe o que foi consultado, ou se fizer o backup no Google Drive.

**GitHub**
- Seus projetos, as issues e pull requests em aberto e os avisos não lidos em uma tela, no computador e no celular. O Taskfy só lê: nada é criado ou mudado lá.
- Cada aparelho usa um [token só de leitura](docs/github.md) que você cria no site do GitHub.

**Acompanhamento**
- Página Hoje com atrasadas, em andamento e próximos dias.
- Resumo do dia, escrito e em voz alta: tarefas, contas a vencer, treino, tempo na sua cidade e o que estudar. É feito sem IA e, no celular, funciona com o computador desligado. A previsão vem da [Open-Meteo](https://open-meteo.com) (CC BY 4.0).
- Rotinas: um toque, no computador ou no celular, abre os programas, acerta o volume e o papel de parede, fala com o Discord e o OBS e liga ou desliga aparelhos da casa. Você cria as suas, como modo jogo e modo estudo.
- Discord e OBS: desligue o microfone, troque de cena e grave, no computador ou no celular. Enquanto o OBS grava, um aviso vermelho fica na tela. [Como conectar](docs/discord-obs-e-casa.md).
- Casa: luzes, tomadas, TV, ventiladores e cenas do seu Home Assistant. Fechaduras, alarmes, portões e aquecedores ficam de fora.
- Relatórios de tarefas e foco, nível, sequência e conquistas.

**Lazer**
- Spotify: procure e toque músicas, playlists e curtidas, no programa do Spotify deste computador. Mostra o histórico e as mais ouvidas que o Spotify calcula. Pede conta Premium e um [cadastro gratuito](docs/spotify-steam-e-papel-de-parede.md).
- Jogos: os seus jogos da Steam, com capa e horas jogadas. Um clique abre ou instala.
- Papéis de parede: troque, sorteie, pause e silencie os do Wallpaper Engine.

**Ferramentas**
- Saúde do computador: espaço, discos, memória, bateria, antivírus, firewall, atualizações, quedas e drivers.
- Medições de processador, memória, disco e internet, com o resultado anterior para comparar.
- Testes de tela, teclado, som, microfone e câmera. Nada é gravado.

**Câmera**
- Foto e vídeo em MP4, com 13 filtros, 7 fundos prontos ou uma imagem sua, 9 máscaras e 6 avatares de desenho que acompanham os olhos e a boca.
- Só liga quando você clica em Ligar câmera. Enquanto está ligada, a imagem fica com moldura e aviso vermelhos. Sair da página ou minimizar a janela desliga.
- O microfone só é usado se você marcar **Gravar com som**, e só durante a gravação.
- Tudo é processado no computador. As capturas ficam em `%APPDATA%\Taskfy\camera`, fora do backup e da conexão entre aparelhos.

**Segurança**
- Proteção: mostra o que está fraco neste PC, explica por que importa e abre a página certa do Windows. O Taskfy não muda nenhuma configuração.
- Defesa: Microsoft Defender, programas desatualizados, YARA-X, Gitleaks e OSV-Scanner, usados dentro do Taskfy. Os três últimos são instalados e removidos por um botão, pelo winget. Cada um traz explicação, passo a passo e exercício.
- Pentest: aparelhos da rede, portas, análise de site, Nmap, conexões do PC, senhas e arquivos. Cada resultado vem com uma explicação.
- Laboratório: dez salas de treino, cinco de ataque no site de treino e cinco de proteção, com modo guiado, modo sozinho com dicas graduais e progresso salvo; um site de treino com cinco falhas e a correção de cada uma, sem Docker; OWASP Juice Shop e WebGoat no Docker; e scripts de estudo para ler e mudar. Tudo aberto só para este PC.
- Estudo: trilha de 8 etapas, com ideias principais, perguntas e prática dentro do Taskfy, e cartões prontos para a página Estudar.
- OpenHack: o Taskfy abre e fecha o programa se ele já estiver no PC, montado com o Bun. É um projeto separado, com licença AGPL-3.0.

Fora do próprio PC, toda varredura pede que você confirme que pode testar o alvo. São aceitos um alvo por vez e redes particulares de até 256 endereços.

**Aparelhos**
- Conecte seus computadores e o celular com um código. Tarefas, estudos, leitura e anime continuam de onde você parou em qualquer um.
- Controle um computador pelo celular ou por outro computador: música, volume, abrir programas, bloquear, suspender, reiniciar e desligar. Vem desligado e é liberado em cada computador.
- Fechar não corta a conexão. No computador, o Taskfy continua no ícone ao lado do relógio até você escolher Sair, e pode abrir junto com o Windows. No celular, um aviso fixo mantém a ligação, que volta sozinha quando cai.
- Copie em um e cole no outro, com links e fotos, e faça o celular tocar alto para achar ele. Vai direto entre os aparelhos e vem desligado. As notificações do celular ficam só nele. Do celular para o computador, o Android exige um toque para copiar.
- O celular funciona sozinho: agente, globo, Spotify, estudos, treinos, finanças, GitHub e arquivos não precisam do computador ligado. O que mudar é igualado quando os dois se encontram.
- Escolha no celular o que copiar do computador, como livros e músicas, para abrir com ele desligado.
- Fora de casa, funciona com o Tailscale. Veja o [passo a passo](docs/usar-fora-de-casa.md).

**Agente**
- Converse com o Claude Code usando a sua assinatura, com as suas skills e plugins, ou com o Hermes e o modelo que você escolher. Codex (GPT) e Grok também se conectam.
- No celular, um agente próprio trabalha sem o computador, com uma chave da Anthropic que você cadastra nele. O uso da chave é pago à parte, com limite por mês.
- Projetos com pasta e instruções, várias conversas ao mesmo tempo e pedido de confirmação antes de apagar ou enviar algo.
- Peça em uma conversa, no computador ou no celular, e ele usa o próprio Taskfy: tarefas, foco, Cadernos, cartões, livros, música, som, programas, janelas, jogos da Steam, papel de parede, arquivos dos aparelhos, saúde do computador e notas do Obsidian.
- Gastos em tokens por mês, por IA e por conversa, com limite.

**Autoevolução**
- O Taskfy sugere e escreve melhorias no próprio código com o seu Claude Code, testa em uma cópia separada e passa a abrir a versão nova. Vem desligada, com aprovação, teto de uso e volta de versão. Veja [como funciona](docs/autoevolucao.md).

**Aparência**
- 16 temas, entre escuros, claros, alto contraste e o Holograma, feito de caracteres, em Configurações, Aparência.

## Agente

Em Agente, Conexões, clique em **Entrar** no Claude Code e termine a entrada na janela que abre. O Taskfy usa o programa oficial instalado no computador e não vê a sua senha. O uso sai dos limites do seu plano.

- **Hermes**: agente aberto da [Nous Research](https://github.com/NousResearch/hermes-agent), licença MIT. O Taskfy baixa uma cópia só dele, separada de outra que exista no computador. Precisa de um modelo: OpenRouter, pago por uso, ou um servidor no próprio PC, como o Ollama.
- **Codex e Grok**: copie o comando, instale pelo PowerShell e entre com a sua conta.
- **Obsidian**: escolha a pasta das notas. Substituir uma nota guarda a versão antiga em `.trash`.
- **Projetos e conversas**: cada projeto tem pasta, instruções e agente próprios, e quantas conversas você quiser. Uma conversa muda de projeto, continua em uma cópia e recebe arquivos: use o botão de anexar, arraste ou cole.
- **Agentes**: na aba Agentes você cria os seus, com instruções, modelo e o que cada um pode fazer. Eles são arquivos do próprio Claude Code (`~/.claude/agents`), então também aparecem no terminal.
- **Trazer conversa**: continua aqui, em uma cópia, uma conversa do Claude Code feita neste computador, no terminal ou no aplicativo do Claude. As conversas e os projetos do site claude.ai não entram: a Anthropic não oferece um jeito de outro programa ler ou continuar os dois.
- **O que paga**: com a conta do plano, só os limites do plano. Se houver uma `ANTHROPIC_API_KEY` no Windows, o Claude Code usa essa chave antes do plano, e Conexões avisa.
- **Plugins e skills**: a aba Plugins busca, instala, desliga e remove os do Claude Code. Dá para instalar todos os da lista ou só os selecionados, com uma confirmação só, e ver o andamento de cada um. Os da sua conta Claude aparecem à parte. Uma skill removida vai para uma pasta guardada, não é apagada.
- **Outros aparelhos**: ligue em Conexões para usar o agente deste computador pelo celular ou por outro computador do seu grupo. O Taskfy precisa estar aberto nele. No celular, é assim que você usa o Claude do seu plano. Com o computador desligado, só funciona o agente do próprio celular, que precisa de uma chave paga à parte.
- **O que ele faz no Taskfy**: usa quase tudo o que você usa: tarefas, foco, academia, finanças, GitHub (só leitura), globo, Estante, Cadernos, cartões, anime, música, jogos, janelas, programas, arquivos dos aparelhos, Oficina, segurança, backup e aparência. Ver, tocar, abrir telas e programas e mudar a aparência acontece na hora. Criar, mudar, apagar, abrir sites e arquivos, fechar janelas e desligar o computador sempre esperam a sua confirmação, com qualquer IA. O que mexe na janela precisa do Taskfy aberto. Senhas, contas, privacidade, permissões, restaurar backup e testes de invasão continuam só com você. O Spotify fica de fora, porque as regras dele não permitem controle por IA.
- **Voz**: clique em Falar (ou Ctrl+Espaço), diga o que quer e clique de novo para enviar. A resposta é lida em voz alta, com uma voz robótica feita dentro do próprio Taskfy, sem internet e sem a voz do sistema. No computador, o [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (licença MIT) entende português sem internet, depois de baixar 199 MB uma vez, com a sua permissão. No celular, funciona o reconhecimento do próprio Android, que pode usar a internet se o português não estiver baixado nele. O microfone só liga quando você aperta, e as confirmações continuam na tela.
- **Permissões**: "Perguntar antes de agir" é o padrão. "Aceitar edições de arquivos" dispensa a pergunta só para editar. Apagar e enviar para o GitHub sempre perguntam.

A IA do Taskfy se chama Irmã Olho. O nome muda em Configurações, Sua IA, e no celular em Mais, Sua IA, onde também se controlam a velocidade, o tom e o nível de robô da voz, iguais nos dois aparelhos. No modo ameaça, ela fica mais grave e assustadora.

O rosto dela é um olho feito de caracteres, que mostra o que ela está fazendo: em repouso, ouvindo, pensando, falando, esperando a sua confirmação ou com erro. Cada IA tem uma variação. Ele acompanha você por todas as páginas do PC e do celular, em qualquer tema, desviando de botões e textos. Arraste para onde preferir, clique para conversar ou esconda na mesma configuração. No código, quem sabe o estado avisa por `window.agent_state.show(...)` (veja `taskfy/ui/agent_state.py`). Os dois programas repetem o desenho, e um teste compara. Sem animações, ele fica parado.

**Modo ameaça** é uma brincadeira: de vez em quando ela se vira contra você, a tela se rasga e fica vermelha, e abre um jogo, com sons assustadores: uma nave contra três ondas, ou uma música em que as notas descem em quatro colunas. No de música, aperte D F J K, as setas ou a tela quando a nota chegar embaixo. Se a música chegar ao fim, ela é derrotada. As músicas foram compostas para o Taskfy e são tocadas por ele, sem gravações. Esc sai na hora (no celular, Voltar), e a página continua como estava.

- Ela só aparece com o Taskfy na frente e alguém usando, e nunca com um texto pela metade ou um diálogo aberto. A frequência, o jogo, o volume dos sons, desligar e Provocar agora ficam em Configurações, Modo ameaça, e no celular em Mais.
- Fica desativado durante foco, estudo, leitura, vídeo, treino, conversa, Oficina, Segurança e outras tarefas, com um aviso no canto. A lista está em `BUSY_PAGES` (`taskfy/ui/threat/mode.py`) e em `BUSY` (`celular/src/ameaca/modo.js`).
- Um aviso de verdade do Taskfy pausa o jogo e aparece por cima dele. Um diálogo de verdade fecha o jogo. A tela diz o tempo todo que é só um jogo.
- Nada pisca rápido. Com as animações desligadas, ele só abre quando você chama.

## Anime

Em Anime, Colar link, cole o endereço e o Taskfy monta a lista de episódios, abre cada um e marca o que você já viu.

- **YouTube**: playlists e vídeos, que abrem no próprio YouTube. As playlists do canal oficial Anime Sato já estão em Onde assistir. O YouTube informa só parte das playlists longas.
- **Serviços oficiais** (Crunchyroll, Netflix, Prime Video, Pluto TV e outros): abrem no site deles, com a sua conta. Informe a quantidade de episódios para marcar os vistos.
- **Seus vídeos**: escolha uma pasta. O player tem faixas de áudio, legendas embutidas, tela cheia, e continua de onde parou.
- **Seu servidor Jellyfin**: cole o endereço com usuário e senha. A senha não é guardada. O acesso fica criptografado no computador.

Outros sites não são aceitos.

## Repositórios de leitura

Em Estante, Repositórios, adicione o endereço de um catálogo OPDS 1.x. É o formato de servidores como Komga, Kavita e Calibre, e de bibliotecas públicas como o Project Gutenberg. Se o servidor pedir usuário e senha, a senha fica criptografada no computador, fora do backup, e só é enviada para esse servidor.

- **Ler** abre as páginas direto do servidor, quando ele oferece leitura por página (OPDS-PSE).
- **Baixar** guarda o EPUB, PDF ou CBZ na estante para ler sem internet.
- No leitor: setas ou clique nas laterais viram a página, espaço rola, e **Direita para esquerda** segue a ordem dos mangás.

A lista já vem com catálogos prontos. Você pode remover qualquer um e trazer de volta em **Catálogos prontos**:

| Catálogo | Conteúdo | Idioma |
| --- | --- | --- |
| Project Gutenberg | Livros em domínio público, com uma lista só dos livros em português | Vários |
| Give My Regards to Black Jack | Mangá completo, 13 volumes de cerca de 400 MB, distribuído pelo autor, Shuho Sato | Inglês e japonês |
| Homem-Grilo | HQ de Cadu Simões, licença CC BY-SA | Português |
| Aturá Camuirá | HQ de Evaristo Ramos, licença CC BY-NC-ND | Português |
| Pepper&Carrot | HQ de David Revoy, licença CC BY | Português |
| textos.info | Biblioteca digital aberta | Espanhol |
| Unglue.it | Livros com licença livre | Principalmente inglês |

Um PDF só de imagens, como um mangá, abre página por página. Nos outros, **Ver páginas** e **Ver texto** trocam o modo de leitura.

O Taskfy não hospeda obras e só sugere catálogos livres. Repositórios de extensões do Mihon não funcionam, porque as extensões são aplicativos de Android.

## Oficina

Junta, separa e diminui PDF, tira páginas, transforma imagens em PDF e converte imagens e áudio. O resultado fica ao lado do arquivo escolhido, e o original não é alterado.

O trabalho é feito pelos programas gratuitos do projeto [ArtCraft](https://github.com/storytold/artcraft) (licenças MIT e Apache 2.0), que também abrem pela aba Programas, dentro da janela do Taskfy e com as cores do tema: PDF, textos, planilhas, slides, fotos, desenho, vídeo, som, animação e desenho técnico. Cada um é baixado só quando você clica em Instalar, direto da página oficial, e conferido com a soma SHA-256 publicada pelos autores. Eles ficam em `programs`, dentro da pasta de dados, fora do backup.

Para usar as cores do tema, o Taskfy troca as cores na cópia instalada de cada programa, no seu computador. Por isso a assinatura digital dessa cópia deixa de valer; instalar de novo traz o original. PhotoCraft, DesignCraft e FontCraft mudam de cor na hora, e os outros na próxima vez que abrirem. O código está em `taskfy/integrations/craft/looks.py`, e as cores de cada programa em `tables.py`.

## Atalhos

| Tecla | Ação |
| --- | --- |
| `Ctrl+K` | Buscar tarefas, páginas e comandos |
| `Ctrl+N` | Nova tarefa |
| `Ctrl+F` | Buscar na página de tarefas |
| `Esc` | Fechar a janela aberta |
| `Espaço`, `1` a `4` | Em Estudar: mostrar a resposta e avaliar o cartão |

## Baixar

Baixe o executável na página de Releases do GitHub e abra. Na primeira vez, o Taskfy cria algumas tarefas de exemplo, que podem ser excluídas.

Os dados ficam em `%APPDATA%\Taskfy` no Windows. Para usar outra pasta, defina a variável `TASKFY_DATA_DIR`.

## Backup

A página Backup cria um `.zip` com tarefas, livros, flashcards, músicas e fotos, e também restaura esse arquivo. Antes de restaurar, o Taskfy guarda uma cópia do que existe. Ele também faz uma cópia diária do banco de dados e mantém as sete mais recentes.

Senhas, chaves, tokens e logs não entram no backup.

## Google (opcional)

**Google Agenda e Gmail.** Os compromissos e os e-mails importantes entram no resumo do dia, no computador e no celular, e a assistente cria e muda eventos com a sua confirmação. Ela não envia nem apaga e-mail. O cadastro é seu e é feito uma vez: veja o [passo a passo](docs/google-agenda-e-gmail.md).

**Google Drive.** Marque Cópias no Google Drive na mesma página para enviar os backups.

O token é salvo criptografado no computador. O `keyring` do sistema só é usado com `TASKFY_USE_KEYRING=true`. O modo offline, em Configurações, bloqueia essas conexões, os repositórios de leitura e a instalação de programas da Oficina.

## Rodar pelo código

Precisa de Python 3.11 ou mais novo.

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m taskfy
```

No Linux e no macOS, ative com `source venv/bin/activate`.

## Desenvolvimento

```powershell
pip install -e ".[dev]"
ruff check .
pytest
```

| Pasta | Conteúdo |
| --- | --- |
| `taskfy/core` | Regras, banco de dados e serviços, sem interface |
| `taskfy/integrations` | Google, agentes e catálogos de leitura |
| `taskfy/ui` | Janela, páginas, componentes e temas |
| `tests` | Testes de regras e de interface |

Para gerar `dist/Taskfy.exe`:

```powershell
pip install -e ".[build]"
pyinstaller packaging\pyinstaller_taskfy.spec --clean --noconfirm
```

## Licença

Veja [LICENSE](LICENSE).
