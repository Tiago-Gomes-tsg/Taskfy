# Acesso completo da Tela remota

Sem ele, quem usa a Tela remota não vê a tela de bloqueio nem os pedidos de administrador, e as janelas abertas como
administrador ignoram os cliques e as teclas. O Windows só libera isso para um serviço. O acesso completo é esse serviço.
Vem desligado, e é ligado para um aparelho de cada vez.

## Ligar

1. No computador, em Tela remota, escolha **Ver e controlar** para o aparelho.
2. No aparelho, abra a tela do computador uma vez. Ele passa a ter uma chave própria para esse computador.
3. No computador, em Tela remota, **Acesso completo**, clique em **Ligar** e aceite o pedido do Windows. O programa se chama
   TaskfyAcesso e aparece sem fornecedor conhecido, porque o Taskfy não tem uma assinatura paga.
4. Aparece uma pergunta com um número. No aparelho, com a tela do computador aberta, toque em **Mais**. Se o número for igual,
   responda Sim. Se for outro, responda Não.

**Desligar**, na mesma página, tira o acesso de um aparelho e não pede administrador. **Remover do Windows** apaga o serviço.
Sem o Taskfy, o mesmo efeito vem de `"C:\Program Files\Taskfy\TaskfyAcesso.exe" --desligar` em um terminal de administrador.
Tirar o Ver e controlar de um aparelho, ou removê-lo do grupo, também tira o acesso completo dele.

## O que muda e o que não muda

- Um aviso com o botão Encerrar aparece também por cima da tela de bloqueio e dos pedidos de administrador. Depois dele, por
  um minuto, o serviço não obedece a ninguém.
- Um aparelho que passa 15 segundos sem dizer nada perde a vez.
- Depois de ligar ou reiniciar o computador, alguém precisa entrar no Windows uma vez. Antes disso o Taskfy não abriu.
- Ctrl+Alt+Del não pode ser enviado. Se o computador exigir essas teclas para desbloquear, não dá para desbloquear de longe.
- Só vale para quem está na frente do computador, não para uma sessão da Área de Trabalho Remota do Windows.

## Como a segurança funciona

O serviço roda com o maior poder do Windows, então ele não confia em nada que rode neste computador, nem no Taskfy.

- Cada pedido de mouse e teclado chega assinado pelo aparelho (ECDSA, P-256). A chave privada nasce e fica no aparelho, uma
  para cada computador. No celular nem o próprio aplicativo consegue lê-la. O serviço guarda só a chave pública, em
  `HKLM\SOFTWARE\Taskfy\Acesso`, onde só um administrador escreve.
- A assinatura cobre um desafio sorteado pelo serviço, um número que só cresce e o pedido inteiro. Um pedido não pode ser
  mudado, repetido nem guardado para outra visita.
- O programa fica em `C:\Program Files\Taskfy`, onde só um administrador muda arquivos.
- A conversa é por um cano local (`\\.\pipe\taskfy-acesso`), fechado para a rede, para outras pessoas do computador e para
  outras sessões. O Taskfy confere que o dono do cano é o Windows antes de mandar qualquer coisa.
- A imagem dessas telas só sai enquanto um aparelho autorizado está mandando pedidos assinados.
- Nenhum agente de IA tem uma ferramenta para isto.

**O que sobra de risco.** Quem estiver com o aparelho autorizado desbloqueado nas mãos tem poder total sobre o computador. Um
programa malicioso que já rode na sua conta não consegue criar cliques, mas pode mostrar ao aparelho uma imagem falsa e
esperar que a pessoa toque nela, ver o que é digitado pela Tela remota ou tentar trocar o programa antes de você ligar o
acesso. Por isso, ligue em um computador em que você confia, compare o número e use a página Defesa se desconfiar.

## Para quem mexe no código

`packaging/acesso/TaskfyAcesso.cs` é compilado por `packaging/acesso.py` com o `csc.exe` que vem no Windows, sem baixar nada,
e entra no programa pelo arquivo `.spec`. Para usar a partir do código-fonte: `python packaging/acesso.py`. Do lado do Taskfy
estão `taskfy/integrations/system/full_access.py` e `taskfy/link/signing.py`, e no celular `src/assinatura.js`.

O serviço (`--servico`) só abre e mantém um processo na sessão da pessoa (`--sessao`), que muda para a área de trabalho que
estiver na frente, copia a imagem e manda o mouse e o teclado. Cada pergunta é um tamanho em 4 bytes e um JSON, e a resposta
são dois tamanhos, um JSON e uma imagem. As regras do mouse e do teclado são as de `hands.py`, repetidas de propósito, porque
o serviço não pode confiar no que o Taskfy já tiver interpretado. Ao mudar o protocolo, aumente `Versao` no `.cs` e `VERSION`
no `.py`: a página passa a oferecer Atualizar.

Os testes compilam uma versão de prova (`/define:PROVA`), que só escreve o que faria e usa o registro de teste. Eles não
instalam o serviço nem abrem o pedido de administrador.
