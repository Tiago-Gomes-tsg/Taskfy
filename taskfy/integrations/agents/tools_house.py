"""What reaches the house, Discord, OBS, the routines, the Steam games and the other devices. All of it is done by the open window."""

from __future__ import annotations

from taskfy.integrations.agents.tools_format import flag, number, text, texts, tool

LIVE_ACTIONS = ("desligar_microfone", "ligar_microfone", "trocar_cena", "gravar", "parar_de_gravar")
GAME_ACTIONS = ("instalar", "abrir_na_loja", "esconder", "mostrar", "atualizar_lista")
MICS = {"ligar": "unmute", "desligar": "mute", "nada": ""}
RECORDS = {"comecar": "start", "parar": "stop", "nada": ""}

TOOLS = [
    tool("ver_casa", "Lista os aparelhos da casa no Home Assistant e diz quais estão ligados.", True),
    tool("ligar_na_casa", "Liga ou desliga um aparelho da casa, ou usa uma cena dela.", False, ("nome", "ligado"),
         nome=text("Nome, como em ver_casa"), ligado=flag("Falso desliga")),
    tool("ver_discord_e_obs", "Mostra o microfone do Discord e, no OBS, as cenas, os microfones e a gravação.", True),
    tool("controlar_discord_e_obs", "Liga ou desliga o microfone no Discord ou no OBS, troca a cena do OBS, ou começa e para a gravação.",
         False, ("acao",), acao=text("O que fazer", *LIVE_ACTIONS),
         nome=text("A cena, ou o microfone do OBS. Um microfone sem nome é o do Discord")),
    tool("montar_rotina", "Cria uma rotina, ou muda a que tem esse nome. Ela prepara o computador e a casa com um toque. Só o que vier muda.",
         False, ("nome",), nome=text("Nome, até 40 letras"), novo_nome=text("Novo nome"),
         programas=texts("Todos os programas que ela abre, como em listar_programas", 12),
         volume=number("De 0 a 100. -1 não mexe no volume"), papel_de_parede=text("Como em listar_papeis_de_parede. Vazio não troca"),
         cena=text("Cena do OBS. Vazio não troca"), gravacao=text("Gravação do OBS", *RECORDS), microfone=text("Microfone do Discord", *MICS),
         casa={"type": "array", "maxItems": 30, "description": "Todos os aparelhos da casa que ela muda", "items": {
             "type": "object", "required": ["nome", "ligado"], "properties": {"nome": text("Como em ver_casa"), "ligado": flag("Falso desliga")}}},
         desenho=text("Ícone", "jogo", "estudo", "raio", "foco", "musica", "filme", "casa")),
    tool("mudar_jogo", "Pede à Steam para instalar um jogo ou abrir a página dele, esconde ou mostra um jogo na lista, ou atualiza a lista.",
         False, ("acao",), online=True, acao=text("O que fazer", *GAME_ACTIONS), nome=text("Nome do jogo, como em listar_jogos")),
    tool("mudar_fila", "Põe na fila de músicas do Taskfy um arquivo das pastas compartilhadas, ou tira uma música dela.", False, ("acao", "nome"),
         acao=text("O que fazer. tirar manda a cópia do Taskfy para a Lixeira", "adicionar", "tirar"),
         nome=text("Nome completo, como em buscar_arquivos ou listar_musicas")),
    tool("enviar_arquivo", "Copia um arquivo das pastas compartilhadas deste computador para outro computador ou celular do usuário.", False,
         ("nome", "aparelho"), nome=text("Nome completo, como em buscar_arquivos"), aparelho=text("Nome, como em listar_aparelhos")),
]  # fmt: skip
TITLES = {
    "ver_casa": "Ver a casa", "ligar_na_casa": "Ligar ou desligar na casa", "ver_discord_e_obs": "Ver o Discord e o OBS",
    "controlar_discord_e_obs": "Controlar o Discord ou o OBS", "montar_rotina": "Montar uma rotina", "mudar_jogo": "Mudar um jogo",
    "mudar_fila": "Mudar a fila de músicas", "enviar_arquivo": "Enviar um arquivo a outro aparelho",
}  # fmt: skip
IN_WINDOW = tuple(item["name"] for item in TOOLS)
