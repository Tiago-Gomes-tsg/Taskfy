# Taskfy

Taskfy e um aplicativo desktop local-first para organizar tarefas, foco, estudos e rotinas pessoais. Ele funciona offline por padrao, salva os dados no computador do usuario e deixa Google/Gemini como integracoes opcionais.

![Taskfy dashboard](docs/screenshots/taskfy-dashboard.png)

## Recursos

- Tarefas com categorias, prioridades, notas, imagens, subtarefas, recorrencia simples e timer.
- Visualizacoes Lista, Kanban e Tabela dentro da area de tarefas.
- Dashboard com indicadores locais, progresso, XP, streaks e flashcards pendentes.
- Modo foco com tempo estimado e historico local.
- Calendario Google opcional via OAuth do proprio usuario.
- Chat Gemini opcional via API key do proprio usuario, com fallback local quando a IA nao esta configurada.
- Estante local para EPUB/PDF, progresso de leitura e trechos que podem virar tarefas ou flashcards.
- Flashcards, baralhos e modo quiz com revisao simples.
- Player de musica local com fila reordenavel, volume sincronizado, shuffle e loop.
- Backup local `.zip` sem segredos, tokens ou logs.
- Lixeira para restaurar ou excluir tarefas permanentemente.
- Bandeja do sistema opcional para manter notificacoes, foco e musica em segundo plano.

## Primeiro Uso

Na primeira abertura, o Taskfy cria algumas tarefas de exemplo/tutorial. Elas mostram como abrir detalhes, concluir subtarefas, usar foco, configurar segundo plano e explorar integracoes opcionais.

Essas tarefas sao comuns, locais e apagaveis. Depois que forem excluidas, o app nao recria o tutorial automaticamente.

## Download

Para usuarios finais, baixe o executavel mais recente na pagina de Releases do GitHub.

No Windows, execute `Taskfy.exe`. O app salva dados em:

```text
%APPDATA%\Taskfy
```

Nenhuma chave de API, token Google, banco local, livro, musica, backup ou log deve ficar dentro do repositorio.

## Rodar pelo Codigo-Fonte

Requisitos:

- Python 3.11 ou superior
- Windows, Linux ou macOS com suporte ao PySide6

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m taskfy
```

No Linux/macOS:

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python -m taskfy
```

## Integracoes Opcionais

### Gemini

Abra `IA Gemini`, crie uma chave no Google AI Studio, cole no campo da tela e clique em validar.

A chave e salva localmente em arquivo criptografado. O `keyring` do sistema e opcional e so e usado quando `TASKFY_USE_KEYRING=true`.

### Google Calendar, Drive e Gmail

Abra `Calendario` ou `Conta`, importe um OAuth Client JSON do tipo Desktop App e conecte pelo navegador.

O Taskfy nao pede senha Google dentro do app. O arquivo OAuth e os tokens ficam na pasta local de dados e nao entram em backups.

## Segundo Plano

Por padrao, fechar a janela encerra o Taskfy.

Em `Configuracoes > Segundo plano`, o usuario pode ativar:

- manter rodando ao fechar;
- iniciar minimizado na bandeja;
- exibir notificacoes em segundo plano.

Quando ativado, o app fica na bandeja do sistema para manter notificacoes, foco e musica ativos.

## Privacidade

- O app e local-first e funciona sem conta.
- Dados ficam no computador do usuario.
- Backups ignoram `secrets`, tokens e logs.
- Logs mascaram padroes de chaves e tokens.
- Modo offline bloqueia integracoes opcionais de rede.
- Modo privacidade oculta dados pessoais na interface e reduz contexto enviado para IA.

## Build do Executavel

Para gerar `dist/Taskfy.exe` localmente:

```powershell
.\venv\Scripts\Activate.ps1
pip install -e ".[build]"
pyinstaller packaging\pyinstaller_taskfy.spec --clean --noconfirm
```

O icone do executavel fica em `packaging/taskfy.ico`.

## Licenca

Veja [LICENSE](LICENSE).
