# Taskfy

Taskfy é um aplicativo desktop local para tarefas, foco, relatórios e organização pessoal. Esta versão foi reconstruída do zero com Python moderno, PySide6, SQLite e uma arquitetura local-first: o app abre e funciona sem Google e sem Gemini.

## Recursos

- CRUD de tarefas com categorias, prioridades, prazo, imagem, notas, recorrência simples e timer.
- Visualizações Dashboard, Minhas tarefas, Kanban, Lista, Tabela, Conversa, Calendário, Foco, Relatórios, IA Gemini, Backup e Configurações.
- Timer de foco que continua em negativo após o tempo estimado acabar.
- Backup local `.zip` com banco, anexos e perfil, sem tokens/chaves/logs sensíveis.
- Google OAuth, Calendar, Drive e Gmail opcionais, bloqueados quando a conta não está conectada.
- Gemini opcional, bloqueado quando a chave não está configurada.
- Chaves/tokens via `keyring` quando disponível e fallback criptografado com Fernet.
- Tema escuro cartoon como padrão, tema claro opcional, bordas pretas grossas, sombras desenhadas e SVGs próprios em `currentColor`.
- Gráficos com `matplotlib==3.11.0` e UI com `PySide6==6.11.1`.

Prévia visual:

![Taskfy redesign dark](docs/screenshots/taskfy-redesign-dark.png)

## Instalação

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m taskfy
```

Também é possível rodar:

```powershell
python -m taskfy
```

Se preferir executar o arquivo diretamente durante desenvolvimento:

```powershell
python taskfy/app/main.py
```

## Estrutura

```text
taskfy/
  app/              bootstrap, config e logging
  core/             banco, modelos, repositórios, serviços, segurança
  integrations/     Google e Gemini opcionais
  ui/               janelas, páginas, componentes, diálogos, temas e ícones
  resources/svg/    biblioteca SVG própria
tests/              testes do núcleo local
docs/               guias de configuração e QA
packaging/          preparação para executável
```

## Configuração

Copie `.env.example` para `.env` se quiser customizar caminhos:

```env
TASKFY_DATA_DIR=
TASKFY_LOG_LEVEL=INFO
TASKFY_GOOGLE_CLIENT_SECRET=
```

Por padrão os dados ficam fora da pasta do executável, em `%APPDATA%\Taskfy` no Windows.

## Google

O Taskfy não pede senha Google no app. Para Calendar, Drive e Gmail, crie um OAuth Client do tipo Desktop App no Google Cloud e defina:

```powershell
$env:TASKFY_GOOGLE_CLIENT_SECRET="C:\caminho\client_secret.json"
```

Ative apenas as APIs necessárias: Calendar API, Drive API e Gmail API. Veja [docs/google_auth_passo_a_passo.txt](docs/google_auth_passo_a_passo.txt) ou [docs/google_setup.md](docs/google_setup.md).

## Gemini

Acesse o Google AI Studio, crie uma API Key, cole na aba IA Gemini e valide. A chave é opcional e não deve ser publicada. Veja [docs/gemini_setup.md](docs/gemini_setup.md).

## Testes e qualidade

```powershell
python -m pytest
ruff check .
black .
python -m compileall taskfy tests
```

## Empacotamento

Windows primeiro:

```powershell
pyinstaller packaging/pyinstaller_taskfy.spec
```

O banco e os dados do usuário ficam no diretório de dados do sistema, não dentro do temporário do executável.

## Segurança

- `.env`, bancos reais, tokens, chaves e logs ficam fora do versionamento.
- Backups não incluem segredos.
- Gemini e Google só recebem dados quando o usuário ativa e confirma.
- Logs mascaram padrões comuns de tokens e API keys.
