"""Delivery adapters — the base ABC + a file/markdown reference adapter."""
from embedded_advisor_engine.adapters.base import AdvisorAdapter
from embedded_advisor_engine.adapters.file_markdown import FileMarkdownAdapter

__all__ = ["AdvisorAdapter", "FileMarkdownAdapter"]
