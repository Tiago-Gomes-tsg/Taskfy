# Spotify, Steam e papel de parede

Cada parte tem um serviço, e a tela, o celular e o que vier depois chamam as mesmas ações. Todas podem demorar, então rode fora da thread da interface. As falhas chegam como `TaskfyError`, com a mensagem pronta para mostrar.

## Spotify (`services.spotify_service`)

A música toca no programa do Spotify da pessoa, que o Taskfy comanda pela Web API. Por isso tudo conta na conta dela. Se nenhum Spotify estiver aberto, `play` abre o programa.

- `playing()`, `devices()`, `play(uris)`, `play(context=playlist)`, `pause()`, `next()`, `previous()`, `seek(ms)`, `set_volume(0 a 100)`, `set_shuffle(bool)`, `move_to(aparelho)`, `add_to_queue(uri)`.
- `search(texto)`, `playlists()`, `tracks(playlist)`, `is_liked(uri)`, `set_liked(uri, bool)`, `top("tracks", "short_term")`, `recent()`.

Regras do Spotify, lidas em 24/12/2026 na [política para desenvolvedores](https://developer.spotify.com/personal/documentation/policy):

- **Um agente ou assistente de IA não pode controlar o Spotify, nem comandos de voz.** Não ofereça este serviço ao agente do Taskfy.
- Não é permitido calcular estatísticas a partir do que foi ouvido. O ranking e o histórico aparecem como o Spotify envia.
- O que aparece precisa citar o Spotify e ter um link para lá.
- O acesso vence 6 meses depois do login, e a pessoa conecta de novo.
- A conta que cadastra o app precisa ser Premium.

### Cadastro, feito uma vez pela pessoa

1. Entrar em <https://developer.spotify.com/dashboard> com a conta normal e escolher **Create app**.
2. Nome e descrição: `Taskfy`. O campo do site fica vazio.
3. Em **Redirect URIs**, colar `http://127.0.0.1:47815/callback` e escolher **Add**.
4. Marcar **Web API**, aceitar os termos e salvar.
5. Copiar o **Client ID** e colar no Taskfy, em Spotify, Conectar. O **Client secret** não é usado.

## Steam (`services.steam_service`)

`games()`, `cover(id)`, `play(id)`, `install(id)`, `open_store(id)`, `set_hidden(id, bool)`. Os jogos instalados, as horas e as capas vêm dos arquivos da Steam neste computador, que o Taskfy só lê. `play` só aceita um jogo instalado.

A biblioteca inteira precisa de uma chave, que a pessoa cria em <https://steamcommunity.com/dev/apikey>. `connect(chave)` guarda a chave criptografada e fora do backup.

## Papel de parede (`services.wallpaper_service`)

`wallpapers()`, `current(tela)`, `use(id, tela)`, `use_random(tela)`, `command("pause" | "play" | "mute" | "unmute" | "stop")`, `is_open()`, `open_program()`. Usa os [comandos do Wallpaper Engine](https://help.wallpaperengine.io/en/functionality/cli.html), que precisa estar aberto. O programa não informa se está pausado ou sem som.

O caminho enviado ao Wallpaper Engine precisa ter as maiúsculas do Windows: ele guarda os ajustes de cada papel de parede pelo caminho exato.
