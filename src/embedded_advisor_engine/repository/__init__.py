"""Persistence backends — the ABC, in-memory + JSON file, and an optional seam.

``PostgresRepository`` is intentionally NOT imported here: importing it must not
pull a database driver into the import graph. Import it explicitly where you
construct it::

    from embedded_advisor_engine.repository.postgres import PostgresRepository
"""
from embedded_advisor_engine.repository.base import AdvisorRepository
from embedded_advisor_engine.repository.jsonfile import (
    InMemoryRepository,
    JsonFileRepository,
)

__all__ = ["AdvisorRepository", "InMemoryRepository", "JsonFileRepository"]
