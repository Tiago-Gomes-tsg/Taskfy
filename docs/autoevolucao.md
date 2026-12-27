# Autoevolução

O Taskfy procura o que melhorar, muda o próprio código em uma cópia separada, testa e passa a abrir a versão nova. Fica em **Autoevolução**, no menu Sistema.

## Preparar

1. Em **Agente**, entre com a sua conta no Claude Code. É ele que escreve as mudanças.
2. Instale o Git, se ainda não tiver: `winget install Git.Git`.
3. Em **Autoevolução, Ajustes**, monte o ambiente de testes. São cerca de 500 MB. Quem já tem um Python com as dependências do Taskfy e o pytest pode apontar para ele.

## Como uma melhoria entra

1. A ideia vem de você, de um erro no registro, de uma versão nova ou da revisão que o Claude faz do código.
2. O Claude Code muda uma cópia do código. Ele só lê e edita arquivos dela: não roda comandos e não usa a internet.
3. O Taskfy desfaz o que foi mudado em partes travadas e procura o que é arriscado.
4. Todos os testes rodam, com pastas pessoais vazias e sem as suas chaves. Se falharem, o Claude tem mais duas tentativas.
5. Você aprova, ou o modo livre aprova por você.
6. O banco de dados é copiado para **Backup**, e a versão nova é aberta escondida, com uma cópia dos dados, passando por todas as páginas.
7. Ela vale quando o Taskfy abrir de novo. Se não abrir, ou fechar sozinha duas vezes no primeiro minuto, o Taskfy volta para a anterior.

## Autonomia

As duas opções vêm desligadas e são independentes.

- **Procurar e fazer melhorias sozinho**: uma por vez, com no mínimo uma hora entre elas, na tomada e com memória livre. Para quando há três esperando aprovação.
- **Modo livre**: instala sem perguntar. Com o computador parado há 10 minutos, o Taskfy se reabre sozinho na versão nova.

Mesmo no modo livre ele pergunta quando a mudança apaga algo, usa a internet, abre programas, mexe em permissões, contas, backups ou no formato dos dados, muda um teste que já existia, vem do repositório ou passa de 400 linhas. Nesses casos os testes só rodam depois da aprovação, porque testar já é executar.

## O que ele nunca muda

O motor da autoevolução (`taskfy_evolution/`), esta página, a abertura do programa, o empacotamento e as dependências. O motor fica fora da pasta que as versões novas trazem, então vem sempre do programa instalado.

## Teto

O teto é em tokens por mês, contando o que foi lido e escrito, sem o que veio do cache. Ao passar dele, o Claude Code é fechado na hora. Os gastos aparecem também em **Agente, Gastos**, e o limite de lá vale junto.

## Limites

- A verificação de risco pega enganos e o que é visível no código. Ela não é uma barreira contra código feito para enganar.
- Os testes separam os seus dados, mas não são uma máquina isolada: rodam com o seu usuário do Windows.
- Voltar de versão não desfaz mudanças nos dados. Para isso, use a cópia em **Backup**.
- Dependências novas e mudanças no motor precisam de um executável novo. Ao instalar um, as melhorias antigas entram na lista para serem juntadas a ele.
- O aplicativo de celular não participa.

## Para quem gera o executável

O `.spec` guarda o código dentro do executável (`fonte.zip`) e abre pelo `taskfy_evolution`. Os arquivos ficam em `%APPDATA%\Taskfy\evolucao`: `estado.json`, a cópia de trabalho (`oficina`), o histórico do Git e as cinco últimas versões.
