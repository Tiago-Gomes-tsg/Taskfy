# Backup e Restauração

O backup local gera um `.zip` com:

- banco SQLite;
- anexos de tarefas;
- imagem de perfil;
- manifesto do backup.

O backup não inclui:

- tokens Google;
- chave Gemini;
- chave Fernet;
- logs;
- arquivos `.env`.

Para restaurar, use `BackupService.restore_backup()` ou implemente um botão de restauração chamando o serviço. A rotina extrai em pasta temporária e copia banco/anexos/perfil para o diretório de dados.

Quando Google estiver conectado, o Taskfy pergunta antes de enviar o backup para o Drive.
