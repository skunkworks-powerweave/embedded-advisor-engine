"""Smoke test: the package and its public surface import cleanly (no third-party deps)."""


def test_package_imports():
    import embedded_advisor_engine  # noqa: F401

    assert embedded_advisor_engine.__version__ == "1.0.0"


def test_public_symbols_present():
    import embedded_advisor_engine as e

    expected = (
        "AdvisorEngine",
        "emit_event",
        "GLOBAL_VOLUME_CAP",
        "SuppressionRules",
        "SuppressionDecision",
        "AdvisorPersona",
        "HintCandidate",
        "TipsPersona",
        "AdvisorAdapter",
        "FileMarkdownAdapter",
        "AdvisorRepository",
        "InMemoryRepository",
        "JsonFileRepository",
        "LifecycleEvent",
        "ActionEvent",
        "WorkflowEvent",
        "DataConditionEvent",
        "SessionEvent",
        "SchemaEvent",
        "make_dedup_key",
        "build_engine",
        "set_engine",
        "get_engine",
        "emit_event_global",
    )
    for name in expected:
        assert hasattr(e, name), f"missing public symbol: {name}"
        assert name in e.__all__, f"{name} not in __all__"


def test_submodules_importable():
    # The repository + adapter + persona subpackages import without a DB driver.
    from embedded_advisor_engine import adapters, events, personas, repository  # noqa: F401
    from embedded_advisor_engine import axes  # noqa: F401
