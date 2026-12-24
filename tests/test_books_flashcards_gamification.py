from __future__ import annotations

import zipfile

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig


def test_epub_import_and_preview(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    epub = tmp_path / "algebra.epub"
    with zipfile.ZipFile(epub, "w") as archive:
        archive.writestr("chapter.xhtml", "<html><body><h1>Algebra</h1><p>Equacoes lineares.</p></body></html>")

    book = services.book_service.import_book(epub)
    preview = services.book_service.extract_preview(book.id)

    assert book.kind == "epub"
    assert book.title == "algebra"
    assert "Equacoes lineares" in preview
    assert services.book_service.read_text(book.id, limit=80)
    assert (services.config.books_dir / "extracted" / f"book-{book.id}-preview-12000.txt").exists()
    assert (services.config.books_dir / "extracted" / f"book-{book.id}-preview-80.txt").exists()

    updated = services.book_service.update_metadata(book.id, "Algebra Linear", "Taskfy")
    assert updated.title == "Algebra Linear"
    assert updated.author == "Taskfy"

    stored_path = services.config.books_dir / "epubs"
    assert any(stored_path.iterdir())
    services.book_service.delete(book.id)
    assert services.book_service.list_books() == []
    assert not (services.config.books_dir / "extracted" / f"book-{book.id}-preview-12000.txt").exists()


def test_task_can_link_to_imported_book(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    epub = tmp_path / "redes.epub"
    with zipfile.ZipFile(epub, "w") as archive:
        archive.writestr("chapter.xhtml", "<html><body><p>Redes locais.</p></body></html>")
    book = services.book_service.import_book(epub)

    task = services.task_service.create_task({"title": "Ler redes", "book_id": book.id})
    duplicate = services.task_service.duplicate_task(task.id)

    assert task.linked_book_id == book.id
    assert task.linked_book_title == book.title
    assert duplicate.linked_book_id == book.id


def test_bookshelf_indexes_local_library_folder(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    library_epub = services.config.books_dir / "epubs" / "redes.epub"
    with zipfile.ZipFile(library_epub, "w") as archive:
        archive.writestr("META-INF/container.xml", _epub_container("OPS/content.opf"))
        archive.writestr(
            "OPS/content.opf",
            """
            <package xmlns="http://www.idpf.org/2007/opf">
              <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
                <dc:title>Redes de Computadores</dc:title>
                <dc:creator>Taskfy Local</dc:creator>
              </metadata>
              <manifest><item id="c1" href="chapter.xhtml" media-type="application/xhtml+xml"/></manifest>
              <spine><itemref idref="c1"/></spine>
            </package>
            """,
        )
        archive.writestr("OPS/chapter.xhtml", "<html><body><p>Camada de transporte.</p></body></html>")

    books = services.book_service.list_books()

    assert len(books) == 1
    assert books[0].title == "Redes de Computadores"
    assert books[0].author == "Taskfy Local"
    assert services.book_service.extract_preview(books[0].id).startswith("Camada de transporte")


def test_pdf_import_and_text_preview(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    pdf = tmp_path / "texto.pdf"
    _write_minimal_pdf(pdf, "Texto pesquisavel do PDF Taskfy")

    book = services.book_service.import_book(pdf)
    preview = services.book_service.extract_preview(book.id)

    assert book.kind == "pdf"
    assert "Texto pesquisavel" in preview


def test_flashcard_review_flow(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    deck = services.flashcard_service.create_deck("Historia")
    card = services.flashcard_service.create_card(deck.id, "Quem descobriu o Brasil?", "Pedro Alvares Cabral")

    due_cards = services.flashcard_service.list_cards(due_only=True)
    assert [item.id for item in due_cards] == [card.id]

    reviewed = services.flashcard_service.review_card(card.id, "good")
    assert reviewed.interval_days >= 1
    assert services.flashcard_service.list_cards(due_only=True) == []

    updated_deck = services.flashcard_service.update_deck(deck.id, "Historia do Brasil", "Revisao")
    assert updated_deck.name == "Historia do Brasil"
    updated_card = services.flashcard_service.update_card(
        card.id,
        deck.id,
        "Quem chegou ao Brasil em 1500?",
        "Pedro Alvares Cabral",
    )
    assert updated_card.front == "Quem chegou ao Brasil em 1500?"

    services.flashcard_service.delete_card(card.id)
    assert services.flashcard_service.list_cards(due_only=False) == []

    new_card = services.flashcard_service.create_card(deck.id, "Independencia", "1822")
    assert new_card.id > 0
    services.flashcard_service.delete_deck(deck.id)
    assert services.flashcard_service.list_decks() == []
    assert services.flashcard_service.list_cards(due_only=False) == []


def test_gamification_uses_real_local_data(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    task = services.task_service.create_task({"title": "Concluir algo"})
    services.task_service.complete_task(task.id)
    deck = services.flashcard_service.create_deck("Python")
    services.flashcard_service.create_card(deck.id, "list comprehension", "sintaxe compacta")

    data = services.gamification_service.snapshot()

    assert data["xp"] > 0
    assert data["level"] >= 1
    assert any(item["title"] == "Primeira tarefa concluída" and item["unlocked"] for item in data["achievements"])
    assert any(item["title"] == "Primeiro flashcard criado" and item["unlocked"] for item in data["achievements"])


def _epub_container(opf_path: str) -> str:
    return f"""
    <container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
      <rootfiles>
        <rootfile full-path="{opf_path}" media-type="application/oebps-package+xml"/>
      </rootfiles>
    </container>
    """


def _write_minimal_pdf(path, text: str) -> None:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(f'BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET')} >>\n"
        f"stream\nBT /F1 12 Tf 72 720 Td ({escaped}) Tj ET\nendstream".encode("ascii"),
    ]
    content = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(content))
        content.extend(f"{index} 0 obj\n".encode("ascii"))
        content.extend(body)
        content.extend(b"\nendobj\n")
    xref_at = len(content)
    content.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    content.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        content.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    content.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_at}\n%%EOF\n".encode("ascii")
    )
    path.write_bytes(content)
