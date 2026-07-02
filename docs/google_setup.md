# Configuração Google

1. Acesse o Google Cloud Console.
2. Crie um projeto ou selecione um existente.
3. Ative Calendar API, Drive API e Gmail API.
4. Configure a tela de consentimento OAuth.
5. Crie um OAuth Client ID do tipo Desktop App.
6. Baixe o `client_secret.json`.
7. Defina `TASKFY_GOOGLE_CLIENT_SECRET` apontando para esse arquivo.
8. Abra o Taskfy e use Calendário > Conectar Google.

O Taskfy usa navegador externo para OAuth, não armazena senha Google e guarda tokens usando armazenamento seguro local.

Escopos usados:

- Calendar events para tarefas sincronizadas.
- Drive file para enviar backups criados pelo Taskfy.
- Gmail send para enviar e-mails somente após confirmação.
- User info para exibir conta conectada.

Veja também o passo a passo detalhado em `docs/google_auth_passo_a_passo.txt`.
