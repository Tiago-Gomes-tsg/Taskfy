# Privacidade

O Taskfy é local-first. Tarefas, categorias, prioridades, foco, relatórios e backups locais funcionam sem login Google e sem Gemini.

Dados só saem da máquina quando o usuário ativa uma integração:

- Google Calendar: somente tarefas marcadas para sincronização.
- Google Drive: somente backups confirmados.
- Gmail: somente e-mails revisados e confirmados.
- Gemini: somente contexto confirmado pelo usuário.

Boas práticas implementadas:

- armazenamento seguro via `keyring`;
- fallback criptografado com Fernet;
- logs com mascaramento de tokens/chaves;
- `.gitignore` para bancos, tokens, logs e `.env`;
- modo privacidade para ocultar descrições em prompts e tela.
