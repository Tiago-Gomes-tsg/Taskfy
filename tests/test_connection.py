"""Connections to the database that are kept open between queries."""

from __future__ import annotations

import sqlite3

import pytest

from taskfy.core.database import connection as module


@pytest.fixture()
def database(tmp_path):
    path = tmp_path / "dados.db"
    with module.connection_scope(path) as connection:
        connection.execute("CREATE TABLE notes (text TEXT)")
    yield path
    module.close_connections(path)


def test_the_same_connection_serves_the_next_query(database):
    with module.connection_scope(database) as first:
        pass
    with module.connection_scope(database) as second:
        assert second is first
        with module.connection_scope(database) as inside:
            assert inside is not second


def test_an_error_undoes_the_change_and_closes_the_connection(database):
    with pytest.raises(ValueError), module.connection_scope(database) as broken:
        broken.execute("INSERT INTO notes VALUES ('metade')")
        raise ValueError
    with pytest.raises(sqlite3.ProgrammingError):
        broken.execute("SELECT 1")
    with module.connection_scope(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 0


def test_closed_connections_let_the_file_go(database):
    with module.connection_scope(database):
        pass
    module.close_connections(database)
    database.unlink()
    assert not database.exists()
