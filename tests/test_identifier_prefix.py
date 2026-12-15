"""Converter handling of the entity identifier scheme (EBA Filing Rules 3.6, issue #138)."""

import warnings
import zipfile
from pathlib import Path

from xbridge.api import convert_instance
from xbridge.exceptions import IdentifierPrefixWarning

_LEI = "529900T8BM49AURSDO55"
_SCHEMA = "http://www.eba.europa.eu/eu/fr/xbrl/crr/fws/pillar3/4.4/mod/p3dh.xsd"


def _instance(scheme: str, value: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" '
        'xmlns:link="http://www.xbrl.org/2003/linkbase" '
        'xmlns:xlink="http://www.w3.org/1999/xlink" '
        'xmlns:find="http://www.eurofiling.info/xbrl/ext/filing-indicators">'
        f'<link:schemaRef xlink:type="simple" xlink:href="{_SCHEMA}"/>'
        '<find:fIndicators><find:filingIndicator contextRef="c1">X_01.00'
        "</find:filingIndicator></find:fIndicators>"
        '<xbrli:context id="c1"><xbrli:entity>'
        f'<xbrli:identifier scheme="{scheme}">{value}</xbrli:identifier>'
        "</xbrli:entity><xbrli:period><xbrli:instant>2024-12-31</xbrli:instant>"
        "</xbrli:period></xbrli:context></xbrli:xbrl>"
    )


def _entity_id(tmp_path: Path, scheme: str, value: str) -> tuple[str, list]:
    src = tmp_path / "in.xbrl"
    src.write_text(_instance(scheme, value), encoding="utf-8")
    (tmp_path / "out").mkdir()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        convert_instance(src, tmp_path / "out")
    outputs = list((tmp_path / "out").glob("*.zip"))
    assert len(outputs) == 1
    with zipfile.ZipFile(outputs[0]) as zf:
        name = next(n for n in zf.namelist() if n.endswith("parameters.csv"))
        text = zf.read(name).decode("utf-8")
    line = next(ln for ln in text.splitlines() if ln.startswith("entityID,"))
    prefix_warnings = [w for w in caught if issubclass(w.category, IdentifierPrefixWarning)]
    return line.split(",", 1)[1], prefix_warnings


def test_legacy_lei_scheme_converted_as_lei(tmp_path: Path) -> None:
    entity, warns = _entity_id(tmp_path, "http://standard.iso.org/iso/17442", _LEI)
    assert entity == f"lei:{_LEI}"
    assert warns == []


def test_correct_lei_scheme_converted_as_lei(tmp_path: Path) -> None:
    entity, warns = _entity_id(tmp_path, "http://standards.iso.org/iso/17442", _LEI)
    assert entity == f"lei:{_LEI}"
    assert warns == []


def test_rs_scheme_converted_as_rs(tmp_path: Path) -> None:
    entity, warns = _entity_id(tmp_path, "https://eurofiling.info/eu/rs", _LEI + ".CON")
    assert entity == f"rs:{_LEI}.CON"
    assert warns == []


def test_unknown_scheme_still_warns_and_uses_rs(tmp_path: Path) -> None:
    entity, warns = _entity_id(tmp_path, "http://example.com/other", "ABC")
    assert entity == "rs:ABC"
    assert len(warns) == 1
