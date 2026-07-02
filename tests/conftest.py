from __future__ import annotations

import logging

import pytest


@pytest.fixture(autouse=True)
def close_logging_handlers():
    yield
    logging.shutdown()
