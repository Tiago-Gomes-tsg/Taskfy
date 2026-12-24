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

`TASKFY_ASSINATURA` aponta para um arquivo `.properties` com `arquivo`, `senha` e `nome` da chave que assina o aplicativo. A chave fica fora do repositório. O Android só atualiza um aplicativo assinado com a mesma chave, então guarde uma cópia dela.

## Onde fica cada coisa

- `src/dados.js`: registros, versões e gravação no aparelho.
- `src/conexao.js`: entrada no grupo, sincronização e arquivos.
- `src/regras.js`, `src/tempo.js`, `src/adicionar.js`: as regras de tarefas, revisões e datas do PC. Uma mudança em `taskfy/core` precisa ser repetida aqui.
- `src/blocos.js` e `src/marcacao.js`: o Markdown das respostas do agente, que trabalha no computador.
- `src/internet.js`, `src/catalogo.js` e `src/anime.js`: sites e servidores que a pessoa adicionou. Repetem as regras de `taskfy/integrations/catalogs` e `taskfy/integrations/anime`.
- `src/receber.js`: guarda fotos, vídeos e arquivos escolhidos no celular.
- `src/protecao.js`: o que a proteção do celular quer dizer e o teste de senha. Repete contas de `taskfy/core/cyber/reading.py`.
- `src/trilha.json`: a trilha de estudo do PC, copiada por `ferramentas/temas.py`.
- `src/fala.js` e `src/dizivel.js`: falar com o agente e a resposta lida em voz alta. O segundo repete as regras de `taskfy/core/speakable.py`.
- `src/mundo/`: o globo. `globo.js` desenha, `ceu.js` e `contas.js` calculam, `fontes.js` busca os dados e `textos.js` conta sobre cada coisa. `src/mundo.json` traz os desenhos e as cores do PC, copiados por `ferramentas/temas.py`.
- `src/livro.js`: EPUB, PDF, CBZ e texto.
- `android/app/src/main/java/app/taskfy/celular/`: `Conexao`, `Internet`, `Fluxo`, `Baixar` e `Enviar` não usam o Android e são testadas no computador. `TaskfyLink` é o plugin, `Protecao` lê a proteção do celular, `Galeria` leva arquivos a outros aplicativos, `MusicaService` mantém a música com a tela apagada, `Voz` ouve e fala com o que já vem no Android, e `TelaCheia` abre os vídeos em tela cheia.
- `src/telas/`: uma tela por arquivo, registradas em `src/main.js`.

## O que falta

- Testar em um celular de verdade: a parte Android ainda não rodou em nenhum.
- Aumentar `versionCode` em `android/app/build.gradle` a cada instalador novo.
- Só no PC: Oficina, os testes de rede e o laboratório da Segurança, e máscaras, avatares e fundos da Câmera.
