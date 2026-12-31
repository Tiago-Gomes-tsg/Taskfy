# Taskfy no celular

O aplicativo de celular usa Vite, Bootstrap e JavaScript sem framework. Os dados ficam no aparelho e são os mesmos registros que os computadores trocam entre si. O protocolo está em [docs/conexao-entre-aparelhos.md](../docs/conexao-entre-aparelhos.md).

## Usar durante o desenvolvimento

```powershell
npm install
npm run dev
```

O endereço que aparece abre no navegador do computador. Um navegador comum não confere a impressão digital de um certificado, então `ferramentas/ponte.js` faz essa parte. No Android, quem faz é o plugin nativo `TaskfyLink`, com os mesmos métodos.

`ferramentas/pc_de_teste.py --com-dados` liga um Taskfy de PC com dados inventados em uma pasta temporária. Os testes usam esse programa:

```powershell
$env:TASKFY_PYTHON = "caminho\do\venv\Scripts\python.exe"
npm test
```

Quando as cores, as sugestões ou a trilha de Segurança do programa de PC mudarem, rode `python ferramentas/temas.py`.

## Gerar o aplicativo Android

Precisa do JDK 21 e do Android SDK, com `platforms/android-37.0` e `build-tools/37.0.0`.

```powershell
$env:JAVA_HOME = "C:\Program Files\Eclipse Adoptium\jdk-21.0.12.101-hotspot"
$env:ANDROID_HOME = "caminho\do\android-sdk"
npm run build
npx cap sync android
cd android
.\gradlew.bat assembleRelease
```

O arquivo sai em `android/app/build/outputs/apk/release`.

`TASKFY_ASSINATURA` aponta para um arquivo `.properties` com `arquivo`, `senha` e `nome` da chave que assina o aplicativo. A chave fica fora do repositório. O Android só atualiza um aplicativo assinado com a mesma chave, então guarde uma cópia dela.

### O aplicativo da página do projeto

```powershell
npm run publico
```

Sai em `dist-publico/Taskfy-celular.apk`, sem o que está em `.env.local`. `ferramentas/publico.js` procura dentro dele os valores desta máquina (Client ID, e-mail, usuário, pastas, senha da assinatura) e não entrega o arquivo se achar algum. A soma do arquivo fica em `publicado.sha256`, que o GitHub confere antes de publicar. Vai para cada Release com esse nome exato, porque o computador e o celular apontam para ele (`taskfy/core/about.py` e `src/versao.js`). Tem a mesma assinatura do aplicativo comum, então um instala por cima do outro e mantém os dados.

## Onde fica cada coisa

- `src/dados.js`: registros, versões e gravação no aparelho.
- `src/conexao.js`: entrada no grupo, sincronização e arquivos.
- `src/ligacao.js`: as escolhas de continuar ligado, copiar e colar e achar o celular. O trabalho com o aplicativo fechado é de `Ligacao.java`.
- `src/reposicao.js`: outro treino em uma data só, e os treinos pendentes. As mesmas regras de `workout_days.py` no PC.
- `src/descanso.js`: o descanso entre as séries da academia. Guarda só a hora em que ele acaba, e `Descanso.java` conta na notificação e avisa pelo despertador do Android.
- `src/cardio.js`: o cronômetro do cardio e dos exercícios por tempo. Guarda só a hora em que ele começou, e `Cardio.java` conta na notificação e avisa quando a meta chega.
- `src/avisos.js`: os avisos de prazo. Ele faz a lista, `Lembretes.java` decide a hora com as regras de `notification_service.py` e `ScheduleService.reminders`, e `Avisos.java` marca só o próximo no despertador do Android. Nada fica rodando.
- `src/widgets.js`: os widgets da tela inicial. Ele entrega o dia já montado, `Painel.java` escolhe o que mostrar em cada hora e `Widgets.java` desenha. O despertador deles não acorda o celular, e só é marcado com um widget na tela.
- `src/regras.js`, `src/tempo.js`, `src/adicionar.js`: as regras de tarefas, revisões e datas do PC. Uma mudança em `taskfy/core` precisa ser repetida aqui.
- `src/blocos.js` e `src/marcacao.js`: o Markdown das respostas do agente.
- `src/bases.js` e `src/expressoes.js`: as Bases, que são tabelas das notas. Repetem `taskfy/core/bases.py` e `base_language.py`, e um teste compara os dois lados.
- `src/notas.js` e `src/versoes.js`: as notas em Markdown e a memória da IA. Repetem as regras de `vault_text.py`, `vault.py`, `memory.py` e `shared_notes.py`, de `taskfy/core`, e um teste compara os dois lados.
- `src/agente/`: o agente que roda no próprio celular. `aqui.js` responde aos mesmos endereços do agente do PC, e `ferramentas.js` é o que ele pode fazer. `src/ia.js` fala com a API do Claude, com a chave que a pessoa cadastra. O histórico só cresce: mudar uma mensagem, as instruções ou as ferramentas de uma conversa faz a API recusar.
- `src/contas.js`: as contas que o computador passa para o celular, e `src/perfil.js`, o nome, a foto e o nível. Veja [Contas de um aparelho para outro](../docs/conexao-entre-aparelhos.md#contas-de-um-aparelho-para-outro). As senhas ficam cifradas por `Cofre.java`.
- `src/google.js`: a Google Agenda e os e-mails importantes, sem o computador. O acesso é pedido ao Android por `GoogleConta.java`, e não há Client ID no código. Veja o [cadastro](../docs/google-agenda-e-gmail.md).
- `src/spotify.js`: o Spotify sem o computador. Nem o agente nem a voz podem usar este arquivo: as regras do Spotify não deixam.
- `src/guardar.js`: copia sozinho os arquivos dos outros aparelhos, para abrir com eles desligados.
- `src/mundo/fontes.js` e `src/mundo/grib.js`: os dados do globo. Com um computador ligado, os pesados vêm dele. Sem ele, o celular busca direto.
- `src/internet.js`, `src/catalogo.js` e `src/anime.js`: sites e servidores que a pessoa adicionou. Repetem as regras de `taskfy/integrations/catalogs` e `taskfy/integrations/anime`.
- `src/receber.js`: guarda fotos, vídeos e arquivos escolhidos no celular.
- `src/protecao.js`: o que a proteção do celular quer dizer e o teste de senha. Repete contas de `taskfy/core/cyber/reading.py`.
- `src/trilha.json`: a trilha de estudo do PC, copiada por `ferramentas/temas.py`.
- `src/persona.js`: o nome e o jeito da IA. O texto é o de `taskfy/core/persona.py`, e um teste compara os dois.
- `src/olho/`: o olho. `estado.js` guarda o que a IA está fazendo, `desenho.js` repete as contas de `taskfy/ui/holo/eye.py` (um teste compara), `olho.js` anima e `seguir.js` acompanha uma conversa que ficou trabalhando depois que a pessoa saiu dela.
- `src/companhia.js`: leva o olho por todas as telas e procura um lugar sem botões. Onde não há lugar, ele fica fraco e o toque passa por ele.
- `src/ameaca/`: o modo ameaça. `jogo.js` repete as regras de `taskfy/ui/threat/game.py` (um teste joga os dois e compara), `som.js` faz os sons com as receitas de `sons.json`, copiadas do PC por `ferramentas/temas.py`, `tela.js` desenha e `modo.js` decide quando aparece.
- `src/holo.js`: o fundo e a luz do tema Holograma. O resto dele são as regras `[data-holo]` de `src/estilo.css`.
- `src/fala.js` e `src/dizivel.js`: falar com o agente e a resposta lida em voz alta. O segundo repete as regras de `taskfy/core/speakable.py`.
- `src/mundo/`: o globo. `globo.js` desenha, `ceu.js` e `contas.js` calculam, `fontes.js` busca os dados e `textos.js` conta sobre cada coisa. `src/mundo.json` traz os desenhos e as cores do PC, copiados por `ferramentas/temas.py`.
- `src/livro.js`: EPUB, PDF, quadrinhos e texto.
- `src/quadrinho.js`: CBZ e CBR. Um CBZ de outro aparelho é lido página por página, sem baixar inteiro. `ferramentas/rar.js` troca, na montagem, duas funções do leitor de RAR que a proteção do aplicativo (CSP) não deixa rodar.
- `src/estante.js`: as pastas Livros, Mangás e Quadrinhos. A tela é `src/telas/estante.js`. Repete as regras e a ordem de `taskfy/core/shelf.py`, e um teste compara os dois.
- `android/app/src/main/java/app/taskfy/celular/`: `Conexao`, `Internet`, `Fluxo`, `Baixar`, `Enviar`, `Volta` e `Direto` não usam o Android e são testadas no computador. `TaskfyLink` é o plugin, `Protecao` lê a proteção do celular, `Galeria` leva arquivos a outros aplicativos, `TelaService` mostra a tela do celular em um computador, `MusicaService` mantém a música com a tela apagada, `Voz` ouve e fala com o que já vem no Android, e `TelaCheia` abre os vídeos em tela cheia.
- `src/aovivo.js`: a tela do computador ao vivo, com o mouse, o teclado e o som. `src/toques.js` transforma os dedos em mouse, sem usar o navegador, e `src/telas/aovivo.js` desenha.
- `src/telas/`: uma tela por arquivo, registradas em `src/main.js`.

## O que falta

- Testar em um celular de verdade: a parte Android ainda não rodou em nenhum.
- Conectar o Google direto no aplicativo da página do projeto: o Google só aceita cada assinatura em um cadastro.
- Aumentar `versionCode` em `android/app/build.gradle` a cada instalador novo.
- Só no PC: Oficina, os testes de rede e o laboratório da Segurança, e máscaras, avatares e fundos da Câmera.

## O Client ID do Spotify

Para já vir preenchido no aplicativo, crie `.env.local` nesta pasta com `VITE_SPOTIFY_ID=` e o seu Client ID. O arquivo não vai para o repositório. Sem ele, o aplicativo pede o código na tela.
