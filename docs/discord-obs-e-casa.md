# Discord, OBS e casa

As três integrações rodam no computador. O celular pede a ele, e as rotinas usam as três. As senhas ficam cifradas no computador.

## OBS (`services.obs_service`)

Usa o obs-websocket 5, que já vem no OBS 28 ou mais novo, só em `127.0.0.1`.

1. No OBS, abrir **Ferramentas**, **Configurações do servidor WebSocket**, e ligar o servidor.
2. Em **Mostrar informações de conexão**, copiar a senha.
3. No Taskfy, em Conexão, Discord e OBS, escolher Conectar no cartão do OBS.

Enquanto o OBS grava, um aviso vermelho com o botão Parar fica sobre as janelas (`taskfy/ui/recording_sign.py`), mesmo quando a gravação começou no próprio OBS. Ele pede ao Windows para não aparecer em capturas. Não crie um modo de gravar sem o aviso.

## Discord (`services.discord_service`)

Usa o RPC oficial do programa, por um canal local do Windows. Regras lidas em 24/12/2026 na [documentação](https://docs.discord.com/developers/topics/rpc):

- As permissões de voz (`rpc.voice.read` e `rpc.voice.write`) são para parceiros aprovados e para quem está na lista de testadores do app. Por isso cada pessoa cadastra o próprio app. O Discord pode recusar.
- O que um app mudou na voz volta ao que era quando ele se desconecta. Se o Taskfy fecha, o microfone volta ao estado anterior.
- Automatizar a conta da pessoa é proibido. Não use o token da conta.

Cadastro: criar um app em <https://discord.com/developers/applications>, ligar **Public Client** em OAuth2, pôr `http://127.0.0.1` em **Redirects** e copiar o **Application ID** para o Taskfy. O **Client Secret** não é usado.

## Casa (`services.home_service`)

Usa a API REST do Home Assistant, com um token de longa duração criado por quem usa. Sem `https`, só aceita endereços da rede de casa, porque o token iria aberto. O token não segue redirecionamentos.

Só entram luzes, tomadas, TV e som, ventiladores e cenas (`KINDS`). Fechaduras, alarmes, portões e aquecedores ficam de fora: um toque errado ou um celular perdido não pode abrir a casa.

## Testes

`tests/fake_programs.py` tem um OBS, um Discord e uma casa simulados. `tests/conftest.py` troca o canal do Discord em todos os testes, para que nenhum fale com o programa de verdade. Nada foi testado ainda com os programas reais.
