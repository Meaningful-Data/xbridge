"""Tests for XML-020, XML-021, XML-024 to XML-027 and EBA-1.7.1: filing indicator checks."""

import importlib
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from unittest.mock import MagicMock

from lxml import etree

from xbridge.validation._context import ValidationContext
from xbridge.validation._engine import run_validation
from xbridge.validation._models import RuleDefinition, Severity
from xbridge.validation._registry import _impl_registry, get_rule_impl

_MOD = "xbridge.validation.rules.xml_filing_indicators"

# Namespace declarations used across tests.
_NS = (
    'xmlns:xbrli="http://www.xbrl.org/2003/instance" '
    'xmlns:find="http://www.eurofiling.info/xbrl/ext/filing-indicators" '
    'xmlns:xbrldi="urn:xbrl:dim:inst"'
)


def _xbrl(body: str = "") -> bytes:
    """Build a minimal xbrli:xbrl document with given body."""
    return (f'<?xml version="1.0" encoding="utf-8"?><xbrli:xbrl {_NS}>{body}</xbrli:xbrl>').encode()


def _context(ctx_id: str = "c1", extra: str = "") -> str:
    """Build an xbrli:context element."""
    return (
        f'<xbrli:context id="{ctx_id}">'
        f"<xbrli:entity>"
        f'<xbrli:identifier scheme="http://standards.iso.org/iso/17442">LEICODE</xbrli:identifier>'
        f"</xbrli:entity>"
        f"<xbrli:period><xbrli:instant>2024-12-31</xbrli:instant></xbrli:period>"
        f"{extra}"
        f"</xbrli:context>"
    )


def _context_with_segment(ctx_id: str = "c1") -> str:
    """Build a context with xbrli:segment inside entity."""
    return (
        f'<xbrli:context id="{ctx_id}">'
        f"<xbrli:entity>"
        f'<xbrli:identifier scheme="http://standards.iso.org/iso/17442">LEICODE</xbrli:identifier>'
        f"<xbrli:segment><xbrldi:explicitMember>dim:val</xbrldi:explicitMember></xbrli:segment>"
        f"</xbrli:entity>"
        f"<xbrli:period><xbrli:instant>2024-12-31</xbrli:instant></xbrli:period>"
        f"</xbrli:context>"
    )


def _context_with_scenario(ctx_id: str = "c1") -> str:
    """Build a context with xbrli:scenario."""
    return (
        f'<xbrli:context id="{ctx_id}">'
        f"<xbrli:entity>"
        f'<xbrli:identifier scheme="http://standards.iso.org/iso/17442">LEICODE</xbrli:identifier>'
        f"</xbrli:entity>"
        f"<xbrli:period><xbrli:instant>2024-12-31</xbrli:instant></xbrli:period>"
        f"<xbrli:scenario><xbrldi:explicitMember>dim:val</xbrldi:explicitMember></xbrli:scenario>"
        f"</xbrli:context>"
    )


def _valid_instance() -> bytes:
    """A valid instance with fIndicators, a clean context, and two indicators."""
    ctx = _context("c1")
    indicators = (
        "<find:fIndicators>"
        '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
        '<find:filingIndicator contextRef="c1" find:filed="false">R_09.00</find:filingIndicator>'
        "</find:fIndicators>"
    )
    return _xbrl(ctx + indicators)


def _ensure_registered(*codes: str) -> None:
    """Ensure rule implementations are registered."""
    for code in codes:
        if (code, None) not in _impl_registry:
            if _MOD in sys.modules:
                importlib.reload(sys.modules[_MOD])
            else:
                importlib.import_module(_MOD)
            break  # Reload once covers all rules in the module


# ---------------------------------------------------------------------------
# XML-020: At least one find:fIndicators element MUST be present
# ---------------------------------------------------------------------------


class TestXML020FIndicatorsPresent:
    """Tests for the XML-020 rule implementation."""

    def setup_method(self) -> None:
        _ensure_registered("XML-020")

    def test_valid_instance_no_findings(self) -> None:
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_valid_instance())
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-020"]
        assert findings == []

    def test_no_f_indicators(self) -> None:
        """Missing fIndicators element produces an XML-020 finding."""
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(_context("c1")))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-020"]
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR

    def test_empty_document(self) -> None:
        """An empty xbrli:xbrl element has no fIndicators."""
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl())
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-020"]
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR

    def test_malformed_xml_skipped(self) -> None:
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(b"not xml")
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-020"]
        assert findings == []

    def test_eba_false_skips(self) -> None:
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl())
            f.flush()
            results = run_validation(f.name, eba=False)
        findings = [r for r in results if r.rule_id == "XML-020"]
        assert findings == []

    def test_message_detail(self) -> None:
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl())
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-020"]
        assert len(findings) == 1
        assert "No find:fIndicators" in findings[0].message


# ---------------------------------------------------------------------------
# XML-021: At least one filing indicator MUST exist
# ---------------------------------------------------------------------------


class TestXML021FilingIndicatorExists:
    """Tests for the XML-021 rule implementation."""

    def setup_method(self) -> None:
        _ensure_registered("XML-021")

    def test_valid_instance_no_findings(self) -> None:
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_valid_instance())
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-021"]
        assert findings == []

    def test_empty_f_indicators_block(self) -> None:
        """FIndicators present but empty produces an XML-021 finding."""
        body = _context("c1") + "<find:fIndicators/>"
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-021"]
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR

    def test_no_f_indicators_skips(self) -> None:
        """When fIndicators is missing entirely, XML-021 does not fire (XML-020 handles it)."""
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(_context("c1")))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-021"]
        assert findings == []

    def test_malformed_xml_skipped(self) -> None:
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(b"not xml")
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-021"]
        assert findings == []

    def test_message_detail(self) -> None:
        body = _context("c1") + "<find:fIndicators/>"
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-021"]
        assert len(findings) == 1
        assert "No filingIndicator" in findings[0].message


# ---------------------------------------------------------------------------
# XML-025: No duplicate filing indicators
# ---------------------------------------------------------------------------


class TestXML025DuplicateFilingIndicators:
    """Tests for the XML-025 rule implementation."""

    def setup_method(self) -> None:
        _ensure_registered("XML-025")

    def test_no_duplicates_no_findings(self) -> None:
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_valid_instance())
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-025"]
        assert findings == []

    def test_duplicate_codes(self) -> None:
        """Two filing indicators with the same code produces an XML-025 finding."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-025"]
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR
        assert "R_01.00" in findings[0].message
        assert "2" in findings[0].message

    def test_duplicates_across_blocks(self) -> None:
        """Duplicates across separate fIndicators blocks are detected."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + "</find:fIndicators>"
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-025"]
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR

    def test_multiple_distinct_codes_ok(self) -> None:
        """Different codes across blocks produce no findings."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + "</find:fIndicators>"
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">R_09.00</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-025"]
        assert findings == []

    def test_three_duplicates(self) -> None:
        """Three identical codes produces one finding mentioning count 3."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-025"]
        assert len(findings) == 1
        assert "3" in findings[0].message

    def test_malformed_xml_skipped(self) -> None:
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(b"not xml")
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-025"]
        assert findings == []


# ---------------------------------------------------------------------------
# XML-026: Filing indicator contexts must not have segment or scenario
# ---------------------------------------------------------------------------


class TestXML026FilingIndicatorContext:
    """Tests for the XML-026 rule implementation."""

    def setup_method(self) -> None:
        _ensure_registered("XML-026")

    def test_clean_context_no_findings(self) -> None:
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_valid_instance())
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-026"]
        assert findings == []

    def test_context_with_segment(self) -> None:
        """Context with xbrli:segment produces an XML-026 finding."""
        body = (
            _context_with_segment("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-026"]
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR
        assert "segment" in findings[0].message

    def test_context_with_scenario(self) -> None:
        """Context with xbrli:scenario produces an XML-026 finding."""
        body = (
            _context_with_scenario("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-026"]
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR
        assert "scenario" in findings[0].message

    def test_context_with_both_segment_and_scenario(self) -> None:
        """Context with both segment and scenario mentions both."""
        body = (
            '<xbrli:context id="c1">'
            "<xbrli:entity>"
            '<xbrli:identifier scheme="http://standards.iso.org/iso/17442">LEI</xbrli:identifier>'
            "<xbrli:segment><xbrldi:explicitMember>d:v</xbrldi:explicitMember></xbrli:segment>"
            "</xbrli:entity>"
            "<xbrli:period><xbrli:instant>2024-12-31</xbrli:instant></xbrli:period>"
            "<xbrli:scenario><xbrldi:explicitMember>d:v</xbrldi:explicitMember></xbrli:scenario>"
            "</xbrli:context>"
            "<find:fIndicators>"
            '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-026"]
        assert len(findings) == 1
        assert "segment" in findings[0].message
        assert "scenario" in findings[0].message

    def test_multiple_indicators_same_bad_context_one_finding(self) -> None:
        """Multiple indicators referencing the same bad context produce only one finding."""
        body = (
            _context_with_segment("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + '<find:filingIndicator contextRef="c1">R_09.00</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-026"]
        assert len(findings) == 1

    def test_different_contexts_mixed(self) -> None:
        """Only the bad context is reported, not the clean one."""
        body = (
            _context("c_clean")
            + _context_with_segment("c_bad")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c_clean">R_01.00</find:filingIndicator>'
            + '<find:filingIndicator contextRef="c_bad">R_09.00</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-026"]
        assert len(findings) == 1
        assert "c_bad" in findings[0].message

    def test_missing_context_ref_skipped(self) -> None:
        """Indicator without contextRef is silently skipped."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + "<find:filingIndicator>R_01.00</find:filingIndicator>"
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-026"]
        assert findings == []

    def test_nonexistent_context_ref_skipped(self) -> None:
        """Indicator referencing a non-existent context is skipped."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c_missing">R_01.00</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-026"]
        assert findings == []

    def test_finding_location_has_context_id(self) -> None:
        """The finding location references the context id."""
        body = (
            _context_with_segment("ctx_42")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="ctx_42">R_01.00</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-026"]
        assert len(findings) == 1
        assert "ctx_42" in findings[0].location

    def test_malformed_xml_skipped(self) -> None:
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(b"not xml")
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-026"]
        assert findings == []

    def test_eba_false_skips(self) -> None:
        body = (
            _context_with_segment("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=False)
        findings = [r for r in results if r.rule_id == "XML-026"]
        assert findings == []


# ---------------------------------------------------------------------------
# XML-024: Filing indicator values must match known module codes
# ---------------------------------------------------------------------------


def _make_module(valid_codes: list[str], module_code: str = "test_mod") -> MagicMock:
    """Create a mock Module with tables having the given filing indicator codes."""
    module = MagicMock()
    module.code = module_code
    tables = []
    for code in valid_codes:
        table = MagicMock()
        table.filing_indicator_code = code
        tables.append(table)
    module.tables = tables
    return module


def _make_ctx(
    raw_bytes: bytes,
    module: object | None = None,
) -> ValidationContext:
    """Build a ValidationContext for direct rule invocation."""
    rule_def = RuleDefinition(
        code="XML-024",
        message="Filing indicator value is not valid for the module: {detail}",
        severity=Severity.ERROR,
        xml=True,
        csv=False,
        eba=True,
        post_conversion=False,
        eba_ref="1.6",
    )
    try:
        xml_root = etree.fromstring(raw_bytes)
    except etree.XMLSyntaxError:
        xml_root = None
    return ValidationContext(
        rule_set="xml",
        rule_definition=rule_def,
        file_path=Path("test.xbrl"),
        raw_bytes=raw_bytes,
        xml_instance=None,
        csv_instance=None,
        module=module,
        xml_root=xml_root,
    )


class TestXML024FilingIndicatorValues:
    """Tests for the XML-024 rule implementation."""

    def setup_method(self) -> None:
        _ensure_registered("XML-024")

    def _run(
        self, body: str, valid_codes: list[str], module_code: str = "test_mod"
    ) -> list[object]:
        """Run XML-024 directly with a mock module."""
        raw = _xbrl(body)
        module = _make_module(valid_codes, module_code)
        vctx = _make_ctx(raw, module=module)
        impl = get_rule_impl("XML-024", "xml")
        assert impl is not None
        impl(vctx)
        return vctx.findings

    def test_valid_codes_no_findings(self) -> None:
        """All codes match module tables — no findings."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + '<find:filingIndicator contextRef="c1">R_09.00</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        findings = self._run(body, ["R_01.00", "R_09.00", "F_32.01"])
        assert findings == []

    def test_unknown_code(self) -> None:
        """An unknown code produces an XML-024 finding."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">UNKNOWN</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        findings = self._run(body, ["R_01.00", "R_09.00"])
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR
        assert "UNKNOWN" in findings[0].message

    def test_multiple_invalid_codes(self) -> None:
        """Each invalid code gets its own finding."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">BAD_1</find:filingIndicator>'
            + '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            + '<find:filingIndicator contextRef="c1">BAD_2</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        findings = self._run(body, ["R_01.00"])
        assert len(findings) == 2
        messages = [f.message for f in findings]
        assert any("BAD_1" in m for m in messages)
        assert any("BAD_2" in m for m in messages)

    def test_empty_indicator_text(self) -> None:
        """An empty filingIndicator text is flagged as invalid."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1"/>'
            + "</find:fIndicators>"
        )
        findings = self._run(body, ["R_01.00"])
        assert len(findings) == 1

    def test_module_none_skips(self) -> None:
        """When module is not loaded, XML-024 produces no findings."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">UNKNOWN</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        raw = _xbrl(body)
        vctx = _make_ctx(raw, module=None)
        impl = get_rule_impl("XML-024", "xml")
        assert impl is not None
        impl(vctx)
        assert vctx.findings == []

    def test_no_indicators_skips(self) -> None:
        """When there are no filingIndicator elements, XML-024 skips."""
        body = _context("c1") + "<find:fIndicators/>"
        findings = self._run(body, ["R_01.00"])
        assert findings == []

    def test_malformed_xml_skips(self) -> None:
        """Malformed XML produces no findings."""
        raw = b"not xml"
        module = _make_module(["R_01.00"])
        vctx = _make_ctx(raw, module=module)
        impl = get_rule_impl("XML-024", "xml")
        assert impl is not None
        impl(vctx)
        assert vctx.findings == []

    def test_message_contains_module_code(self) -> None:
        """The finding message mentions the module code."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">UNKNOWN</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        findings = self._run(body, ["R_01.00"], module_code="corep_lr")
        assert len(findings) == 1
        assert "corep_lr" in findings[0].message

    def test_run_validation_no_module_no_findings(self) -> None:
        """Through run_validation (no module loaded), XML-024 produces no findings."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">UNKNOWN</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=True)
        findings = [r for r in results if r.rule_id == "XML-024"]
        assert findings == []

    def test_eba_false_skips(self) -> None:
        """XML-024 is EBA-only; eba=False skips it via run_validation."""
        body = (
            _context("c1")
            + "<find:fIndicators>"
            + '<find:filingIndicator contextRef="c1">UNKNOWN</find:filingIndicator>'
            + "</find:fIndicators>"
        )
        with NamedTemporaryFile(suffix=".xbrl", delete=False) as f:
            f.write(_xbrl(body))
            f.flush()
            results = run_validation(f.name, eba=False)
        findings = [r for r in results if r.rule_id == "XML-024"]
        assert findings == []


# ---------------------------------------------------------------------------
# XML-027: A filing indicator MUST exist for each template of the module
# ---------------------------------------------------------------------------


class TestXML027FilingIndicatorPerTemplate:
    """Tests for the XML-027 rule implementation."""

    def setup_method(self) -> None:
        _ensure_registered("XML-027")

    def _run(self, body: str, module_codes: list[str]) -> list[object]:
        vctx = _make_ctx(_xbrl(body), module=_make_module(module_codes))
        impl = get_rule_impl("XML-027", "xml")
        assert impl is not None
        impl(vctx)
        return vctx.findings

    def test_all_templates_indicated(self) -> None:
        """A positive and a negative indicator both count."""
        body = _context("c1") + (
            "<find:fIndicators>"
            '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            '<find:filingIndicator contextRef="c1" find:filed="false">R_09.00</find:filingIndicator>'
            "</find:fIndicators>"
        )
        assert self._run(body, ["R_01.00", "R_09.00"]) == []

    def test_missing_template(self) -> None:
        body = _context("c1") + (
            "<find:fIndicators>"
            '<find:filingIndicator contextRef="c1">R_01.00</find:filingIndicator>'
            "</find:fIndicators>"
        )
        findings = self._run(body, ["R_01.00", "R_09.00", "F_32.01"])
        assert len(findings) == 2
        messages = " ".join(f.message for f in findings)
        assert "R_09.00" in messages
        assert "F_32.01" in messages
        assert "R_01.00" not in messages

    def test_indicator_text_is_stripped(self) -> None:
        """Whitespace around the template code does not make it missing."""
        body = _context("c1") + (
            '<find:fIndicators><find:filingIndicator contextRef="c1">\n  R_01.00\n'
            "</find:filingIndicator></find:fIndicators>"
        )
        assert self._run(body, ["R_01.00"]) == []

    def test_tables_without_code_ignored(self) -> None:
        """Module tables with no filing indicator code need no indicator."""
        body = _context("c1") + (
            '<find:fIndicators><find:filingIndicator contextRef="c1">R_01.00'
            "</find:filingIndicator></find:fIndicators>"
        )
        assert self._run(body, ["R_01.00", "", None]) == []

    def test_no_indicators_skips(self) -> None:
        """XML-020 and XML-021 already report a report without indicators."""
        assert self._run(_context("c1"), ["R_01.00"]) == []
        assert self._run(_context("c1") + "<find:fIndicators/>", ["R_01.00"]) == []

    def test_module_none_skips(self) -> None:
        body = _context("c1") + (
            '<find:fIndicators><find:filingIndicator contextRef="c1">R_01.00'
            "</find:filingIndicator></find:fIndicators>"
        )
        vctx = _make_ctx(_xbrl(body), module=None)
        impl = get_rule_impl("XML-027", "xml")
        assert impl is not None
        impl(vctx)
        assert vctx.findings == []


# ---------------------------------------------------------------------------
# EBA-1.7.1: Facts MUST belong to a template with a positive filing indicator
# ---------------------------------------------------------------------------

# rem_bm fact that belongs to templates R_01.00 and R_01.01.
_SHARED_FACT = {
    "metric": "md103",
    "value": "1000",
    "dimensions": {"BAS": "eba_BA:x1", "MCY": "eba_MC:x276", "CCA": "eba_CA:x2"},
}


# rem_bm fact that matches no template of the module (synthetic datapoint).
_UNMATCHED_FACT = {
    "metric": "ii774",
    "value": "5000",
    "dimensions": {"SCO": "eba_SC:x11", "BAS": "eba_BA:x17"},
}


def _eba171_findings(
    filing_indicators: list[tuple[str, bool]],
    tmp_path: Path,
    eba: bool = True,
    facts: list[dict] | None = None,
) -> list:
    """Validate a rem_bm report (default: only _SHARED_FACT); return the EBA-1.7.1 findings."""
    from tests.test_filing_indicator_validation import create_test_xbrl

    path = tmp_path / "report.xbrl"
    create_test_xbrl(filing_indicators, facts if facts is not None else [_SHARED_FACT]).write(
        str(path), encoding="utf-8", xml_declaration=True
    )
    findings = [r for r in run_validation(path, eba=eba) if r.rule_id == "EBA-1.7.1"]
    assert all(f.severity == Severity.ERROR for f in findings)
    return findings


def _eba171(
    filing_indicators: list[tuple[str, bool]],
    tmp_path: Path,
    eba: bool = True,
    facts: list[dict] | None = None,
) -> set:
    """Return the templates named by the EBA-1.7.1 findings."""
    findings = _eba171_findings(filing_indicators, tmp_path, eba, facts)
    return {code for f in findings for code in ("R_01.00", "R_01.01") if f"'{code}'" in f.message}


class TestEBA171FactsInReportedTemplates:
    def test_fact_only_in_negative_templates(self, tmp_path: Path) -> None:
        negative = [("R_01.00", False), ("R_01.01", False)]
        assert _eba171(negative, tmp_path) == {"R_01.00", "R_01.01"}

    def test_message_counts_facts(self, tmp_path: Path) -> None:
        negative = [("R_01.00", False), ("R_01.01", False)]
        findings = _eba171_findings(negative, tmp_path)
        assert findings
        assert all("1 fact(s) of template" in f.message for f in findings)

    def test_fact_matching_no_template_is_reported(self, tmp_path: Path) -> None:
        """A fact outside every template is reported once, without raising."""
        positive = [("R_01.00", True), ("R_01.01", True)]
        findings = _eba171_findings(positive, tmp_path, facts=[_SHARED_FACT, _UNMATCHED_FACT])
        assert len(findings) == 1
        assert "1 fact(s) are not in any template of the module" in findings[0].message

    def test_fact_matching_no_template_and_negative_templates(self, tmp_path: Path) -> None:
        negative = [("R_01.00", False), ("R_01.01", False)]
        facts = [_SHARED_FACT, _UNMATCHED_FACT]
        findings = _eba171_findings(negative, tmp_path, facts=facts)
        assert len(findings) == 3
        assert _eba171(negative, tmp_path, facts=facts) == {"R_01.00", "R_01.01"}
        outside = [f for f in findings if "not in any template of the module" in f.message]
        assert len(outside) == 1
        assert "1 fact(s) are not in any template of the module" in outside[0].message

    def test_no_filing_indicators_does_not_raise(self, tmp_path: Path) -> None:
        """Without filing indicators the rule is skipped (XML-020/021 report it)."""
        assert _eba171_findings([], tmp_path) == []

    def test_template_without_indicator_is_not_reported(self, tmp_path: Path) -> None:
        assert _eba171([("R_01.00", False)], tmp_path) == {"R_01.00", "R_01.01"}

    def test_fact_also_in_positive_template(self, tmp_path: Path) -> None:
        """A fact also in a positively indicated template is allowed (EBA Advice)."""
        assert _eba171([("R_01.00", True), ("R_01.01", False)], tmp_path) == set()
        assert _eba171([("R_01.00", False), ("R_01.01", True)], tmp_path) == set()

    def test_eba_false_skips(self, tmp_path: Path) -> None:
        assert _eba171([("R_01.00", False)], tmp_path, eba=False) == set()
