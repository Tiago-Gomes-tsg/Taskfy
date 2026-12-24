# Ligar o Taskfy ao GitHub

O Taskfy só lê. O login é seu, no site do GitHub, e nenhuma senha passa pelo Taskfy. Faça uma vez em cada aparelho.

## Projetos e tarefas

1. No Taskfy, abra **GitHub** (no celular, **Mais**, **GitHub**) e toque em **Abrir a página do token**. O link vem preenchido só com leitura de issues e pull requests.
2. Em **Repository access**, escolha **All repositories** ou só os projetos que quer ver.
3. Escolha **Generate token** e copie o código, que começa com `github_pat_`.
4. Volte ao Taskfy e cole.

O token vale por um ano. Ele mostra os projetos de um dono só: os de uma organização pedem que ela permita esse tipo de token.

## Avisos (opcional)

O GitHub não entrega os avisos a esse tipo de token. Para vê-los, crie um segundo, do tipo antigo, pelo botão na parte **Avisos**. O link já marca só `notifications`. O Taskfy recusa um token que possa mais do que isso.

## Onde os tokens ficam

- No computador, em um arquivo cifrado na pasta do Taskfy. Não entram no backup.
- No celular, na área reservada do aplicativo, que outros aplicativos não leem e que o Android não copia para a nuvem.
- Não são sincronizados entre os aparelhos, e a Irmã Olho não os vê. Se você perguntar do GitHub a ela, a IA escolhida recebe os títulos e os nomes dos projetos.

**Desconectar** apaga os tokens daquele aparelho. Para que deixem de valer, apague também no GitHub, em **Settings**, **Developer settings**, **Personal access tokens**.
