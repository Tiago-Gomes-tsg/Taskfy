from __future__ import annotations

from taskfy.core.models.entities import TaskTemplate
from taskfy.core.repositories.task_template_repository import TaskTemplateRepository


class TaskTemplateService:
    def __init__(self, templates: TaskTemplateRepository):
        self.templates = templates

    def list_templates(self) -> list[TaskTemplate]:
        return self.templates.list_all()

    def get(self, template_id: int) -> TaskTemplate | None:
        return self.templates.get(template_id)
