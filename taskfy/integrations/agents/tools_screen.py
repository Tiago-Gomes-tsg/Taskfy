"""The screen, the mouse and the keyboard of this computer for the agents. The person turns them on in Conexões."""

from __future__ import annotations

from taskfy.integrations.agents.tools_format import number, text, tool

IMAGE = "data:image/jpeg;base64,"  # An answer that begins with this is a picture, and the text is in the next lines.
MOUSE = ("mover", "clicar", "clicar_duas_vezes", "botao_direito", "arrastar", "rolar")

TOOLS = [
    tool("ver_tela", "Mostra uma imagem da tela do computador, como ela está agora. Os pontos dela servem para usar_mouse.",
         False, tela=number("Qual monitor. O normal é 1, o principal")),
    tool("usar_mouse", "Usa o mouse do computador. Os pontos são os pixels da última imagem de ver_tela.", False,
         ("acao", "x", "y"), acao=text("O que fazer", *MOUSE), x=number("Coluna do ponto"), y=number("Linha do ponto"),
         ate_x=number("Só para arrastar: coluna de onde soltar"), ate_y=number("Só para arrastar: linha de onde soltar"),
         quantidade=number("Só para rolar: quanto. Negativo sobe, positivo desce")),
    tool("usar_teclado", "Digita um texto na janela da frente, ou aperta teclas juntas. Use um ou outro.", False,
         texto=text("O que digitar. Quebra de linha aperta Enter"),
         teclas=text("Teclas juntas, separadas por +, como Ctrl+S, Alt+Tab, Enter, F5 ou Win")),
]  # fmt: skip
TITLES = {
    "ver_tela": "Olhar a tela do computador", "usar_mouse": "Usar o mouse", "usar_teclado": "Usar o teclado",
}  # fmt: skip
