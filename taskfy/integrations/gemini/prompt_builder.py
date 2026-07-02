from __future__ import annotations

from taskfy.core.models.entities import Task


class PromptBuilder:
    def task_summary(self, tasks: list[Task], *, private_mode: bool = False) -> str:
        lines = ["Contexto local do Taskfy:"]
        for task in tasks[:100]:
            title = task.title if not private_mode else f"Tarefa #{task.id}"
            description = "" if private_mode else task.description[:240]
            lines.append(
                f"- {title} | status={task.status} | prioridade={task.priority_name} | "
                f"categoria={task.category_name} | prazo={task.due_datetime or task.end_datetime or 'sem prazo'}"
            )
            if description:
                lines.append(f"  descricao: {description}")
        return "\n".join(lines)

    def productivity_question(self, question: str, task_context: str) -> str:
        return (
            "Você é um assistente de produtividade. Responda com sugestões práticas, "
            "sem alterar tarefas automaticamente. Sempre peça confirmacao antes de sugerir mudancas.\n\n"
            f"{task_context}\n\nPergunta do usuario: {question}"
        )
