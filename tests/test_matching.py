import pytest

from app.services.matching import first_names_compatible, normalize_name, normalize_phone


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("(201) 555-0131", "2015550131"),
        ("201-555-0131", "2015550131"),
        ("+1 201 555 0131", "2015550131"),
        ("N/A", None),
        ("", None),
        (None, None),
        ("5550100", None),
        ("(201) 555-01", None),
        ("000-000-0000", None),
        ("999-999-9999", None),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


def test_normalize_name():
    assert normalize_name("  De La  CRUZ ") == "de la cruz"


@pytest.mark.parametrize(
    "a, b, expected",
    [
        ("Ray", "Raymond", True),
        ("Esperanza", "esperanza", True),
        ("", "Ana", True),
        ("Imani", "Francisco", False),
        ("Leon", "Katherine", False),
        ("Al", "Alejandro", False),
    ],
)
def test_first_names_compatible(a, b, expected):
    assert first_names_compatible(a, b) is expected
    assert first_names_compatible(b, a) is expected
