# Google Agenda e Gmail no Taskfy

Os compromissos e os e-mails importantes entram no resumo do dia, e a assistente cria e muda eventos quando você pede. Funciona no computador e no celular, cada um com o seu próprio acesso: um não depende do outro.

O cadastro é seu, no site do Google, e é feito uma vez só. Leva uns dez minutos.

## 1. Cadastro no Google

Use a mesma conta do Google da sua agenda.

1. Abra [Criar projeto](https://console.cloud.google.com/projectcreate), escreva **Taskfy** e crie.
2. Abra [Ativar as APIs](https://console.cloud.google.com/flows/enableapi?apiid=calendar-json.googleapis.com,gmail.googleapis.com), confira se o projeto é o Taskfy e ative a Google Calendar API e a Gmail API.
3. Abra [Google Auth Platform](https://console.cloud.google.com/auth/overview) e comece a configuração. Nome: **Taskfy**. E-mail: o seu. Em **Audience** (público), escolha **Personal**. Assim só a sua conta entra, e o Google não pede verificação.
   - Se Personal não aparecer, escolha **External** e, depois de salvar, **Publish app**. Sem publicar, o acesso vence a cada 7 dias. Nesse caso o Google mostra um aviso de app não verificado na hora de conectar, porque o app é só seu.

## 2. No computador

1. Abra [Clients](https://console.cloud.google.com/auth/clients), **Create client**, tipo **Desktop app** (App para computador), nome **Taskfy PC**.
2. Baixe o JSON nessa mesma tela. O Google só entrega o arquivo nessa hora.
3. No Taskfy, abra **Agenda e e-mails**, clique em **Escolher o arquivo JSON** e depois em **Conectar**.
4. Na página que abrir, escolha a conta, marque todas as caixas e continue.

Depois de conectar, apague o JSON da pasta de downloads. O Taskfy guarda uma cópia, fora dos backups.

## 3. No celular

O Google libera cada aplicativo (nome e assinatura) para um cadastro só. Por isso, o aplicativo pronto da página do projeto, que é o mesmo para todo mundo, não conecta direto: use a agenda e os e-mails no computador. Os passos abaixo valem para o aplicativo [gerado com a sua assinatura](../celular/README.md#gerar-o-aplicativo-android).

1. No aplicativo, abra **Mais**, **Agenda e e-mails**. A tela mostra o nome do pacote e o SHA-1, com um botão de copiar em cada um.
2. Em [Clients](https://console.cloud.google.com/auth/clients), no mesmo projeto, **Create client**, tipo **Android**, e cole os dois. Não há arquivo para baixar.
3. Espere uns minutos, volte ao aplicativo e toque em **Conectar com o Google**.

O SHA-1 é o da assinatura do aplicativo. Se um dia ele for assinado com outra chave, crie outro cliente Android com o SHA-1 novo.

## O que o Taskfy pode fazer

| Acesso | Para quê | O que não dá para fazer |
| --- | --- | --- |
| `calendar.events.owned` | Ver, criar e mudar eventos da sua agenda principal | O Taskfy não apaga eventos nem convida pessoas |
| `gmail.metadata` | Ver quem mandou e o assunto | Ler o texto, enviar, responder ou apagar |
| `drive.file`, só se você marcar no PC | Guardar as cópias de segurança que você mandar | Ver arquivos que o Taskfy não criou |

- **E-mail importante** é o que o próprio Gmail marcou assim, ainda sem ler, dos últimos três dias.
- **A assistente pergunta** antes de criar ou mudar um evento e mostra o que vai fazer. Para dispensar a pergunta, ligue **Criar e mudar eventos sem perguntar** em Agenda e e-mails, Conexão (PC). No celular, escolha **Perguntar só antes de apagar** na conversa.
- **O que está escrito em e-mails e convites** chega à assistente marcado como texto de outras pessoas, que ela não deve obedecer.
- **O acesso** fica criptografado pelo Windows no PC, preso ao seu usuário. No celular, quem guarda é o próprio Android, e o Taskfy só tem uma chave de uma hora na memória.
- **Com IA**, o que você pedir sobre a agenda e os e-mails passa pela IA que você escolheu na conversa. O resumo do dia não usa IA.

## Problemas

- **"Ative a Google Calendar API"**: faltou o passo 2 do cadastro, ou ele tem poucos minutos.
- **"O Google não reconheceu este aplicativo"**, no celular: confira o nome do pacote e o SHA-1.
- **"O acesso venceu ou foi retirado"**: conecte de novo. Se acontece toda semana, o projeto ficou em teste: publique em Audience.
- **Parou depois de meses sem usar**: o Google apaga clientes parados por 6 meses. Crie outro.
- **Tirar o acesso de todos os aparelhos**: na sua conta do Google, em Segurança, conexões com apps de terceiros.
