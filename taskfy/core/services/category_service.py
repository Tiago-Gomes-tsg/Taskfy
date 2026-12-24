from __future__ import annotations

from taskfy.core.errors import NotFoundError, unique_name
from taskfy.core.file_validation import (
    MAX_CATEGORY_NAME_LENGTH,
    clean_limited_text,
    normalize_hex_color,
)
from taskfy.core.models.entities import Category
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.category_repository import CategoryRepository


class CategoryService:
    def __init__(self, categories: CategoryRepository, activity: ActivityRepository):
        self.categories = categories
        self.activity = activity

    def list_categories(self) -> list[Category]:
        return self.categories.list_all()

    def create_category(self, name: str, color: str, icon_name: str | None = "category") -> Category:
        name = clean_limited_text(
            name,
            MAX_CATEGORY_NAME_LENGTH,
            "um nome para a categoria",
            required=True,
        )
        with unique_name("uma categoria"):
            category = self.categories.create(name, normalize_hex_color(color, "#EFA1B5"), icon_name)
        self.activity.record("created", "category", category.id, category.name)
        return category

    def update_category(
        self, category_id: int, name: str, color: str, icon_name: str | None = "category"
    ) -> Category:
        with unique_name("uma categoria"):
            category = self.categories.update(
                category_id,
                clean_limited_text(
                    name,
                    MAX_CATEGORY_NAME_LENGTH,
                    "um nome para a categoria",
                    required=True,
                ),
                normalize_hex_color(color, "#EFA1B5"),
                icon_name,
            )
        if not category:
            raise NotFoundError("Categoria não encontrada.")
        self.activity.record("updated", "category", category.id, category.name)
        return category

    def delete_category(self, category_id: int) -> None:
        self.categories.delete(category_id)
        self.activity.record("deleted", "category", category_id)

    def reorder(self, ordered_ids: list[int]) -> None:
        self.categories.reorder(ordered_ids)
        self.activity.record("reordered", "category")
