<div align="center">

<img src="docs/screenshots/icone.png" width="128" alt="Ícone do Taskfy: um olho com um sinal de feito na íris">

# Taskfy

**Tarefas, foco, estudos, treinos, finanças e uma IA que usa tudo isso com você.**

Para Windows. Funciona sem internet, guarda os dados no seu computador e não pede cadastro.

[**Baixar para Windows**](https://github.com/Tiago-Gomes-tsg/Taskfy/releases/latest) · [Tudo o que ele faz](docs/recursos.md) · [Conectar as suas contas](#conecte-as-suas-contas)

</div>

![Tela Hoje, com o resumo do dia, as tarefas e o olho da assistente](docs/screenshots/hoje.png)

As pessoas, os valores e as conversas das imagens são inventados.

## O que ele faz

- **Tarefas e foco**: escreva `Pagar luz amanhã 18h #casa !alta todo mês` e ele entende. Lista, Kanban, tabela, calendário e cronômetro de foco.
- **Cronograma de estudos**: conte a sua rotina e as suas matérias, e ele encaixa o estudo no tempo que sobra.
- **Estudo**: cartões com revisão espaçada, cadernos com as suas fontes, notas em Markdown, videoaulas, livros e quadrinhos.
- **Academia**: treinos, cargas, evolução, medidas e conquistas.
- **Finanças**: gastos, contas, metas e patrimônio. Importa o extrato do banco e não pede nenhuma senha dele.
- **Irmã Olho**: a assistente do Taskfy, com texto ou voz. Usa o Claude Code, Codex, Grok ou Hermes com a sua conta e pede a sua confirmação antes de mudar algo.
- **Casa e computador**: globo com aviões, navios e satélites, rotinas de um toque, Spotify, jogos da Steam, Home Assistant, Discord, OBS, limpeza e saúde do PC.
- **Celular e outros computadores**: os aparelhos conversam direto entre si, sem servidor no meio.

A lista completa está em [Tudo o que o Taskfy faz](docs/recursos.md).

| | |
| --- | --- |
| ![Cronograma de estudos da semana](docs/screenshots/cronograma.png) | ![Conversa com a assistente no tema Holograma](docs/screenshots/agente.png) |
| ![Finanças do mês](docs/screenshots/financas.png) | ![Treino do dia na Academia](docs/screenshots/academia.png) |

## Baixar

Precisa do Windows 10 ou 11 de 64 bits.

1. Abra a [versão mais recente](https://github.com/Tiago-Gomes-tsg/Taskfy/releases/latest) e baixe o arquivo `Taskfy-….exe`.
2. Abra o arquivo. Ele não instala nada: pode ficar na pasta que você quiser.
3. O Windows pode dizer que o editor é desconhecido, porque o programa não tem uma assinatura digital paga. Confira se baixou desta página. Se quiser ter certeza, compare o arquivo com o SHA-256 escrito na Release:

   ```powershell
   Get-FileHash .\Taskfy-*.exe
   ```

   Se for igual, clique em **Mais informações** e em **Executar assim mesmo**.

O Taskfy começa vazio, só com algumas tarefas de exemplo que você pode excluir. Os seus dados ficam em `%APPDATA%\Taskfy`. Para atualizar, baixe a versão nova e abra: ela usa os mesmos dados.

## Conecte as suas contas

Nenhuma conta vem dentro do programa, e nenhuma é obrigatória. Cada pessoa conecta as próprias, no seu computador. Chaves e senhas ficam criptografadas nele e não entram no backup.

| Para usar | Do que você precisa | Onde conectar |
| --- | --- | --- |
| Assistente com IA | Uma conta do Claude, ChatGPT ou Grok com o programa oficial dela, ou o Hermes com o modelo que escolher | Agente, Conexões ([como funciona](docs/recursos.md#agente)) |
| Google Agenda, Gmail e cópias no Drive | Um cadastro gratuito seu no Google, feito uma vez | Agenda e e-mails ([passo a passo](docs/google-agenda-e-gmail.md)) |
| Spotify | Conta Premium e um Client ID seu, gratuito | Spotify ([passo a passo](docs/spotify-steam-e-papel-de-parede.md)) |
| GitHub | Um token seu, só de leitura | GitHub ([passo a passo](docs/github.md)) |
| Discord, OBS e Home Assistant | Os programas abertos e uma chave de cada um | Discord e OBS, e Casa ([passo a passo](docs/discord-obs-e-casa.md)) |
| Outro computador ou celular | Os dois na mesma rede, e um código ou um clique em Permitir | Aparelhos ([fora de casa](docs/usar-fora-de-casa.md)) |

Jogos da Steam e papéis de parede do Wallpaper Engine aparecem sozinhos, se os programas estiverem no computador.

## No celular

![O aplicativo do celular: Hoje, Academia, Cronograma e Mundo](docs/screenshots/celular.png)

O aplicativo para Android funciona sozinho e se iguala com o computador quando os dois se encontram. Precisa do Android 8 ou mais novo.

1. No Taskfy do computador, abra **Aparelhos** e aponte a câmera do celular para o QR code de **Taskfy no celular**. Ou baixe direto: [Taskfy-celular.apk](https://github.com/Tiago-Gomes-tsg/Taskfy/releases/latest/download/Taskfy-celular.apk).
2. Abra o arquivo. O Android pede para permitir a instalação pelo navegador, porque o aplicativo não vem da Play Store.
3. No computador, clique em **Conectar um aparelho** e siga a tela.

Para atualizar, faça o mesmo: o arquivo novo instala por cima e mantém os seus dados. Ele também pode ser [gerado pelo código](celular/README.md#gerar-o-aplicativo-android).

## Privacidade

- Não há servidor do Taskfy, conta do Taskfy nem coleta de uso.
- O que sai do computador vai só para os serviços que você conectar ou usar. Os dados públicos do globo, da previsão do tempo e das taxas do Banco Central vêm direto dos sites deles.
- O modo offline, em Configurações, bloqueia as conexões com serviços de fora.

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

Para lançar uma versão, escreva as novidades em `docs/versoes/X.Y.Z.md` e envie a etiqueta `vX.Y.Z`. O GitHub monta o executável, abre uma vez com um perfil vazio e publica. O aplicativo do celular vai antes, em `refs/apk/vX.Y.Z`, com a soma em `celular/publicado.sha256`.

## Licença

O código do Taskfy tem a [licença MIT](LICENSE). O executável leva bibliotecas de outros projetos, como o Qt (LGPL 3.0): veja [as licenças](docs/licencas.md).
