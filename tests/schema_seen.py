"""Operations whose success response a test has checked against its declared schema (filled by tests/conftest.py)."""
VALIDATED_OPERATIONS: set[tuple[str, str, int]] = set()
