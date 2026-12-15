"""Tests for EBA-ENTITY-001, -002 and -003: entity identifier checks (Filing Rules 3.6)."""

import importlib
import io
import json
import os
import sys
import zipfile
from tempfile import NamedTemporaryFile

from xbridge.validation._engine import run_validation
from xbridge.validation._models import Severity
from xbridge.validation._registry import _impl_registry

_MOD = "xbridge.validation.rules.eba_entity"
_RS = "https://eurofiling.info/eu/rs"

_NS = (
    'xmlns:xbrli="http://www.xbrl.org/2003/instance" '
    'xmlns:link="http://www.xbrl.org/2003/linkbase" '
    'xmlns:find="http://www.eurofiling.info/xbrl/ext/filing-indicators"'
)


_BASE = "http://www.eba.europa.eu/eu/fr/xbrl/crr/fws"
# Bundled modules: code corep_lr (no _con/_ind) and ae_con (_con).
_LR_XSD = f"{_BASE}/corep/4.2/mod/corep_lr.xsd"
_CON_XSD = f"{_BASE}/ae/cir-680-2014/2018-03-31/mod/ae_con.xsd"
_LEGACY = "http://standard.iso.org/iso/17442"
_LEI = "529900T8BM49AURSDO55"


def _xbrl(body: str = "", schema_ref: str = "", filing_indicator: bool = False) -> bytes:
    ref = (
        f'<link:schemaRef xlink:type="simple" xlink:href="{schema_ref}" '
        'xmlns:xlink="http://www.w3.org/1999/xlink"/>'
        if schema_ref
        else ""
    )
    # The reference date is read from the context of the first filing indicator.
    fi = (
        '<find:fIndicators><find:filingIndicator contextRef="c1">X_01.00'
        "</find:filingIndicator></find:fIndicators>"
        if schema_ref or filing_indicator
        else ""
    )
    return (
        f'<?xml version="1.0" encoding="utf-8"?><xbrli:xbrl {_NS}>{ref}{fi}{body}</xbrli:xbrl>'
    ).encode()


def _context(
    scheme: str = "http://standards.iso.org/iso/17442",
    identifier: str = "529900T8BM49AURSDO55",
    period: str = "2024-12-31",
) -> str:
    return (
        '<xbrli:context id="c1">'
        "<xbrli:entity>"
        f'<xbrli:identifier scheme="{scheme}">{identifier}</xbrli:identifier>'
        "</xbrli:entity>"
        f"<xbrli:period><xbrli:instant>{period}</xbrli:instant></xbrli:period>"
        "</xbrli:context>"
    )


def _run(xml_bytes: bytes, rule_id: str) -> list:
    with NamedTemporaryFile(suffix=".xbrl", delete=False) as tmp:
        tmp.write(xml_bytes)
        tmp.flush()
    try:
        results = run_validation(tmp.name, eba=True)
    finally:
        os.unlink(tmp.name)
    return [r for r in results if r.rule_id == rule_id]


def _ensure_registered() -> None:
    if ("EBA-ENTITY-001", "xml") not in _impl_registry:
        if _MOD in sys.modules:
            importlib.reload(sys.modules[_MOD])
        else:
            importlib.import_module(_MOD)


# ===================================================================
# EBA-ENTITY-001 — Accepted identifier schemes
# ===================================================================


class TestEBAEntity001Scheme:
    def setup_method(self) -> None:
        _ensure_registered()

    def test_lei_scheme_no_findings(self) -> None:
        xml = _xbrl(_context(scheme="http://standards.iso.org/iso/17442"))
        assert _run(xml, "EBA-ENTITY-001") == []

    def test_qualified_scheme_no_findings(self) -> None:
        xml = _xbrl(_context(scheme="https://eurofiling.info/eu/rs", identifier="ABC123"))
        assert _run(xml, "EBA-ENTITY-001") == []

    def test_legacy_lei_scheme_accepted(self) -> None:
        xml = _xbrl(_context(scheme=_LEGACY))
        assert _run(xml, "EBA-ENTITY-001") == []

    def test_invalid_scheme_detected(self) -> None:
        xml = _xbrl(_context(scheme="http://example.com/bad"))
        findings = _run(xml, "EBA-ENTITY-001")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR
        assert "http://example.com/bad" in findings[0].message

    def test_empty_scheme_detected(self) -> None:
        xml = _xbrl(_context(scheme=""))
        findings = _run(xml, "EBA-ENTITY-001")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR

    def test_no_contexts_no_findings(self) -> None:
        xml = _xbrl("")
        assert _run(xml, "EBA-ENTITY-001") == []


# ===================================================================
# EBA-ENTITY-002 — Identifier value conventions
# ===================================================================


class TestEBAEntity002Value:
    def setup_method(self) -> None:
        _ensure_registered()

    # --- Valid LEI identifiers ---

    def test_valid_lei_20_chars(self) -> None:
        xml = _xbrl(_context(identifier="529900T8BM49AURSDO55"))
        assert _run(xml, "EBA-ENTITY-002") == []

    def test_lei_with_con_suffix_under_lei_scheme_rejected(self) -> None:
        xml = _xbrl(_context(identifier=_LEI + ".CON"))
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR
        assert "https://eurofiling.info/eu/rs" in findings[0].message

    def test_lei_with_ind_suffix_under_lei_scheme_rejected(self) -> None:
        xml = _xbrl(_context(identifier=_LEI + ".IND"))
        assert len(_run(xml, "EBA-ENTITY-002")) == 1

    def test_lei_with_crdliqsubgrp_suffix_under_lei_scheme_rejected(self) -> None:
        xml = _xbrl(_context(identifier=_LEI + ".CRDLIQSUBGRP"))
        assert len(_run(xml, "EBA-ENTITY-002")) == 1

    def test_legacy_scheme_bare_lei_no_findings(self) -> None:
        xml = _xbrl(_context(scheme=_LEGACY))
        assert _run(xml, "EBA-ENTITY-002") == []

    def test_legacy_scheme_with_suffix_rejected(self) -> None:
        xml = _xbrl(_context(scheme=_LEGACY, identifier=_LEI + ".CON"))
        assert len(_run(xml, "EBA-ENTITY-002")) == 1

    # --- Invalid LEI identifiers ---

    def test_lei_too_short(self) -> None:
        xml = _xbrl(_context(identifier="ABCD1234.IND"))
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR
        assert "ABCD1234" in findings[0].message
        assert "20 alphanumeric" in findings[0].message

    def test_lei_too_long(self) -> None:
        xml = _xbrl(_context(identifier="A" * 21))
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1

    def test_lei_with_invalid_chars(self) -> None:
        xml = _xbrl(_context(identifier="52990!T8BM49AURSDO55"))
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1

    def test_lei_lowercase_rejected(self) -> None:
        """One uppercase finding, not also an 'invalid LEI' one."""
        xml = _xbrl(_context(identifier="529900t8bm49aursdo55"))
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "uppercase" in findings[0].message

    def test_lei_unknown_suffix_requires_rs_scheme(self) -> None:
        xml = _xbrl(_context(identifier="529900T8BM49AURSDO55.UNKNOWN"))
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "requires the scheme" in findings[0].message

    def test_empty_identifier(self) -> None:
        xml = _xbrl(_context(identifier=""))
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "empty" in findings[0].message.lower()

    # --- Qualified scheme — less strict ---

    def test_qualified_scheme_non_lei_value_accepted(self) -> None:
        """A non-LEI value under rs, with no resolvable module, is accepted."""
        xml = _xbrl(_context(scheme=_RS, identifier="ABC"))
        assert _run(xml, "EBA-ENTITY-002") == []

    def test_qualified_scheme_bare_lei_rejected(self) -> None:
        xml = _xbrl(_context(scheme=_RS, identifier=_LEI))
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "bare LEI" in findings[0].message

    def test_qualified_scheme_lowercase_rejected(self) -> None:
        xml = _xbrl(_context(scheme=_RS, identifier="abc000.AUTALL"))
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "uppercase" in findings[0].message

    def test_qualified_scheme_suffixed_values_accepted(self) -> None:
        for value in (_LEI + ".CON", "AT000.MEMSTAAGGALL"):
            xml = _xbrl(_context(scheme=_RS, identifier=value, period="2023-12-31"), _LR_XSD)
            assert _run(xml, "EBA-ENTITY-002") == [], value

    # --- Dot qualifier (from 2022-12-31, modules without _con/_ind) ---

    def test_dot_missing_after_cutoff_non_con_module(self) -> None:
        xml = _xbrl(_context(period="2023-12-31"), _LR_XSD)
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "dot" in findings[0].message

    def test_dot_missing_on_cutoff_date(self) -> None:
        xml = _xbrl(_context(period="2022-12-31"), _LR_XSD)
        assert len(_run(xml, "EBA-ENTITY-002")) == 1

    def test_dot_not_required_day_before_cutoff(self) -> None:
        xml = _xbrl(_context(period="2022-12-30"), _LR_XSD)
        assert _run(xml, "EBA-ENTITY-002") == []

    def test_dot_not_required_before_cutoff(self) -> None:
        xml = _xbrl(_context(period="2021-12-31"), _LR_XSD)
        assert _run(xml, "EBA-ENTITY-002") == []

    def test_dot_not_required_for_con_module(self) -> None:
        xml = _xbrl(_context(period="2023-12-31"), _CON_XSD)
        assert _run(xml, "EBA-ENTITY-002") == []

    def test_dot_skipped_without_module(self) -> None:
        """The reference date resolves (filing indicator present); only the module is missing."""
        xml = _xbrl(_context(period="2023-12-31"), filing_indicator=True)
        assert _run(xml, "EBA-ENTITY-002") == []

    def test_rs_without_dot_after_cutoff_rejected(self) -> None:
        xml = _xbrl(_context(scheme=_RS, identifier="ABC", period="2023-12-31"), _LR_XSD)
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "dot" in findings[0].message

    def test_rs_bare_lei_after_cutoff_single_finding(self) -> None:
        """The suffix is mandatory here, so the fix is adding it, not the LEI scheme."""
        xml = _xbrl(_context(scheme=_RS, identifier=_LEI, period="2023-12-31"), _LR_XSD)
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert f"{_LEI}.IND" in findings[0].message
        assert "http://standards.iso.org/iso/17442" not in findings[0].message

    def test_rs_bare_lei_before_cutoff_mentions_both_fixes(self) -> None:
        for period, schema_ref in (("2021-12-31", _LR_XSD), ("2023-12-31", _CON_XSD)):
            xml = _xbrl(_context(scheme=_RS, identifier=_LEI, period=period), schema_ref)
            findings = _run(xml, "EBA-ENTITY-002")
            assert len(findings) == 1, period
            assert "http://standards.iso.org/iso/17442" in findings[0].message, period
            assert f"{_LEI}.CRDLIQSUBGRP" in findings[0].message, period

    def test_qualified_scheme_empty_value_rejected(self) -> None:
        xml = _xbrl(_context(scheme="https://eurofiling.info/eu/rs", identifier=""))
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1

    # --- Edge cases ---

    def test_no_contexts_no_findings(self) -> None:
        xml = _xbrl("")
        assert _run(xml, "EBA-ENTITY-002") == []

    def test_unknown_scheme_value_not_checked(self) -> None:
        """If the scheme is unknown (EBA-ENTITY-001 handles it), don't also flag the value."""
        xml = _xbrl(_context(scheme="http://bad.scheme", identifier="short"))
        assert _run(xml, "EBA-ENTITY-002") == []

    def test_unknown_scheme_empty_value_flagged(self) -> None:
        xml = _xbrl(_context(scheme="http://bad.scheme", identifier=""))
        findings = _run(xml, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "empty" in findings[0].message.lower()


# ===================================================================
# EBA-ENTITY-003 — Legacy LEI scheme (XML only)
# ===================================================================


class TestEBAEntity003LegacyScheme:
    def setup_method(self) -> None:
        _ensure_registered()

    def test_legacy_scheme_warns_and_others_silent(self) -> None:
        xml = _xbrl(_context(scheme=_LEGACY, period="2023-12-31"), _CON_XSD)
        findings = _run(xml, "EBA-ENTITY-003")
        assert len(findings) == 1
        assert findings[0].severity == Severity.WARNING
        assert "http://standards.iso.org/iso/17442" in findings[0].message
        assert _run(xml, "EBA-ENTITY-001") == []
        assert _run(xml, "EBA-ENTITY-002") == []

    def test_correct_scheme_no_findings(self) -> None:
        assert _run(_xbrl(_context()), "EBA-ENTITY-003") == []

    def test_rs_scheme_no_findings(self) -> None:
        assert _run(_xbrl(_context(scheme=_RS, identifier="A.CON")), "EBA-ENTITY-003") == []

    def test_no_contexts_no_findings(self) -> None:
        assert _run(_xbrl(""), "EBA-ENTITY-003") == []

    def test_not_run_without_eba(self) -> None:
        # Legacy scheme + lowercase suffixed value: 002 and 003 fire with eba=True.
        data = _xbrl(_context(scheme=_LEGACY, identifier="abc.CON"))
        for eba, expected in ((True, {"EBA-ENTITY-002", "EBA-ENTITY-003"}), (False, set())):
            with NamedTemporaryFile(suffix=".xbrl", delete=False) as tmp:
                tmp.write(data)
            try:
                results = run_validation(tmp.name, eba=eba)
            finally:
                os.unlink(tmp.name)
            fired = {r.rule_id for r in results if r.rule_id.startswith("EBA-ENTITY")}
            assert fired == expected, eba


# ===================================================================
# CSV helpers
# ===================================================================

_IF_TM_EXTENDS = "http://www.eba.europa.eu/eu/fr/xbrl/crr/fws/if/4.2/mod/if_tm.json"
_CON_EXTENDS = f"{_BASE}/ae/cir-680-2014/2018-03-31/mod/ae_con.json"


def _make_zip(**files: str | bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content if isinstance(content, bytes) else content)
    return buf.getvalue()


def _rpkg() -> str:
    return json.dumps({"documentType": "https://xbrl.org/report-package/2023"})


def _report(extends: str = _IF_TM_EXTENDS) -> str:
    return json.dumps(
        {
            "documentInfo": {
                "documentType": "https://xbrl.org/2021/xbrl-csv",
                "extends": [extends],
                "namespaces": {
                    "eba_dim": "http://www.eba.europa.eu/xbrl/crr/dict/dim",
                    "eba_met": "http://www.eba.europa.eu/xbrl/crr/dict/met",
                },
            },
            "tables": {},
        }
    )


def _csv_zip(
    entity_id: str = "lei:529900T8BM49AURSDO55",
    ref_period: str = "2025-12-31",
    extends: str = _IF_TM_EXTENDS,
) -> bytes:
    params = f"name,value\nentityID,{entity_id}\nrefPeriod,{ref_period}\nbaseCurrency,EUR\ndecimalsMonetary,-3\n"
    fi = "templateID,reported\nI_10.01,true\n"
    table = "datapoint,factValue\ndp410222,100\n"
    return _make_zip(
        **{
            "META-INF/reportPackage.json": _rpkg(),
            "reports/report.json": _report(extends),
            "reports/parameters.csv": params,
            "reports/FilingIndicators.csv": fi,
            "reports/i_10.01.csv": table,
        }
    )


def _csv_zip_no_entity() -> bytes:
    """CSV ZIP without entityID parameter."""
    params = "name,value\nrefPeriod,2025-12-31\nbaseCurrency,EUR\ndecimalsMonetary,-3\n"
    fi = "templateID,reported\nI_10.01,true\n"
    table = "datapoint,factValue\ndp410222,100\n"
    return _make_zip(
        **{
            "META-INF/reportPackage.json": _rpkg(),
            "reports/report.json": _report(),
            "reports/parameters.csv": params,
            "reports/FilingIndicators.csv": fi,
            "reports/i_10.01.csv": table,
        }
    )


def _run_csv(data: bytes, rule_id: str) -> list:
    with NamedTemporaryFile(suffix=".zip", delete=False) as f:
        f.write(data)
        f.flush()
        results = run_validation(f.name, eba=True)
    return [r for r in results if r.rule_id == rule_id]


# ===================================================================
# EBA-ENTITY-001 CSV — Accepted identifier schemes
# ===================================================================


class TestEBAEntity001SchemeCSV:
    def setup_method(self) -> None:
        _ensure_registered()

    def test_lei_prefix_no_findings(self) -> None:
        data = _csv_zip("lei:529900T8BM49AURSDO55")
        assert _run_csv(data, "EBA-ENTITY-001") == []

    def test_rs_prefix_no_findings(self) -> None:
        data = _csv_zip("rs:SOMEQUALIFIEDID")
        assert _run_csv(data, "EBA-ENTITY-001") == []

    def test_unknown_prefix(self) -> None:
        data = _csv_zip("bad:SOMEVALUE")
        findings = _run_csv(data, "EBA-ENTITY-001")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR
        assert "bad" in findings[0].message

    def test_no_colon_no_prefix(self) -> None:
        """EntityID without colon → no scheme detectable → error."""
        data = _csv_zip("JUSTVALUE")
        findings = _run_csv(data, "EBA-ENTITY-001")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR

    def test_missing_entity_id_no_findings(self) -> None:
        """Missing entityID is handled by CSV-022, not EBA-ENTITY-001."""
        data = _csv_zip_no_entity()
        findings = _run_csv(data, "EBA-ENTITY-001")
        assert findings == []

    def test_empty_entity_id_no_findings(self) -> None:
        """Empty entityID is handled by CSV-022, not EBA-ENTITY-001."""
        data = _csv_zip("")
        findings = _run_csv(data, "EBA-ENTITY-001")
        assert findings == []


# ===================================================================
# EBA-ENTITY-002 CSV — Identifier value conventions
# ===================================================================


class TestEBAEntity002ValueCSV:
    def setup_method(self) -> None:
        _ensure_registered()

    # --- Valid ---

    def test_valid_lei(self) -> None:
        data = _csv_zip("lei:529900T8BM49AURSDO55", ref_period="2021-12-31")
        assert _run_csv(data, "EBA-ENTITY-002") == []

    def test_lei_with_suffix_under_lei_prefix_rejected(self) -> None:
        for suffix in ("CON", "IND", "CRDLIQSUBGRP"):
            data = _csv_zip(f"lei:{_LEI}.{suffix}")
            findings = _run_csv(data, "EBA-ENTITY-002")
            assert len(findings) == 1, suffix
            assert findings[0].severity == Severity.ERROR
            assert "https://eurofiling.info/eu/rs" in findings[0].message

    def test_rs_non_lei_value_accepted_before_cutoff(self) -> None:
        data = _csv_zip("rs:ANYTHING", ref_period="2021-12-31")
        assert _run_csv(data, "EBA-ENTITY-002") == []

    def test_rs_suffixed_values_accepted(self) -> None:
        for value in (f"rs:{_LEI}.CON", "rs:AT000.MEMSTAAGGALL"):
            data = _csv_zip(value, ref_period="2023-12-31")
            assert _run_csv(data, "EBA-ENTITY-002") == [], value

    def test_rs_bare_lei_rejected(self) -> None:
        findings = _run_csv(_csv_zip(f"rs:{_LEI}"), "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "bare LEI" in findings[0].message

    def test_rs_lowercase_rejected(self) -> None:
        findings = _run_csv(_csv_zip("rs:abc000.AUTALL"), "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "uppercase" in findings[0].message

    def test_dot_missing_after_cutoff(self) -> None:
        data = _csv_zip(f"lei:{_LEI}", ref_period="2023-12-31")
        findings = _run_csv(data, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "dot" in findings[0].message

    def test_dot_not_required_for_con_module(self) -> None:
        data = _csv_zip(f"lei:{_LEI}", ref_period="2023-12-31", extends=_CON_EXTENDS)
        assert _run_csv(data, "EBA-ENTITY-002") == []

    def test_dot_not_required_before_cutoff(self) -> None:
        data = _csv_zip(f"lei:{_LEI}", ref_period="2021-12-31")
        assert _run_csv(data, "EBA-ENTITY-002") == []

    def test_dot_skipped_with_unparseable_date(self) -> None:
        data = _csv_zip(f"lei:{_LEI}", ref_period="not-a-date")
        assert _run_csv(data, "EBA-ENTITY-002") == []

    def test_no_entity_rules_without_eba(self) -> None:
        # Unknown prefix fires 001; a lowercase value under rs fires 002 (below).
        for entity, expected in (
            ("bad:abc", {"EBA-ENTITY-001"}),
            ("rs:abc.CON", {"EBA-ENTITY-002"}),
        ):
            for eba, want in ((True, expected), (False, set())):
                with NamedTemporaryFile(suffix=".zip", delete=False) as f:
                    f.write(_csv_zip(entity, ref_period="2021-12-31"))
                try:
                    results = run_validation(f.name, eba=eba)
                finally:
                    os.unlink(f.name)
                fired = {r.rule_id for r in results if r.rule_id.startswith("EBA-ENTITY")}
                assert fired == want, (entity, eba)

    # --- Invalid ---

    def test_lei_too_short(self) -> None:
        data = _csv_zip("lei:ABCD1234")
        findings = _run_csv(data, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR
        assert "ABCD1234" in findings[0].message

    def test_lei_unknown_suffix_requires_rs_scheme(self) -> None:
        data = _csv_zip("lei:529900T8BM49AURSDO55.BADSUFFIX", ref_period="2021-12-31")
        findings = _run_csv(data, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "requires the scheme" in findings[0].message

    def test_lei_lowercase(self) -> None:
        data = _csv_zip("lei:529900t8bm49aursdo55", ref_period="2021-12-31")
        findings = _run_csv(data, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "uppercase" in findings[0].message

    def test_lei_empty_value(self) -> None:
        """lei: with no value after colon → empty value error."""
        data = _csv_zip("lei:")
        findings = _run_csv(data, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "empty" in findings[0].message.lower()

    def test_rs_empty_value(self) -> None:
        """rs: with no value after colon → empty value error."""
        data = _csv_zip("rs:")
        findings = _run_csv(data, "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "empty" in findings[0].message.lower()

    def test_unknown_scheme_value_not_checked(self) -> None:
        """Unknown prefix → EBA-ENTITY-001 handles; value not checked by 002."""
        data = _csv_zip("bad:short")
        findings = _run_csv(data, "EBA-ENTITY-002")
        assert findings == []

    def test_unknown_prefix_empty_value_flagged(self) -> None:
        findings = _run_csv(_csv_zip("bad:"), "EBA-ENTITY-002")
        assert len(findings) == 1
        assert "empty" in findings[0].message.lower()

    def test_dot_missing_on_cutoff_date(self) -> None:
        data = _csv_zip(f"lei:{_LEI}", ref_period="2022-12-31")
        assert len(_run_csv(data, "EBA-ENTITY-002")) == 1

    def test_dot_not_required_day_before_cutoff(self) -> None:
        data = _csv_zip(f"lei:{_LEI}", ref_period="2022-12-30")
        assert _run_csv(data, "EBA-ENTITY-002") == []

    def test_missing_entity_id_no_findings(self) -> None:
        data = _csv_zip_no_entity()
        findings = _run_csv(data, "EBA-ENTITY-002")
        assert findings == []
