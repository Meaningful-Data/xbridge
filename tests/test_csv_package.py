"""Tests for CSV-001..CSV-005: report package structure checks."""

import importlib
import io
import json
import os
import struct
import sys
import tracemalloc
import types
import warnings
import zipfile
from pathlib import Path
from tempfile import NamedTemporaryFile

import pytest

from xbridge.validation._engine import run_validation
from xbridge.validation._models import Severity
from xbridge.validation._registry import _impl_registry

_MOD = "xbridge.validation.rules.csv_package"
_ATT_MOD = "xbridge._attachments"

_EXPECTED_DOC_TYPE = "https://xbrl.org/report-package/2023"


def _make_zip(**files: str) -> bytes:
    """Build an in-memory ZIP from name→content pairs."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def _good_report_package_json() -> str:
    return json.dumps({"documentInfo": {"documentType": _EXPECTED_DOC_TYPE}})


def _good_report_json(**extra_tables: str) -> str:
    tables = {}
    for name, url in extra_tables.items():
        tables[name] = {"url": url}
    return json.dumps(
        {"documentInfo": {"extends": ["http://example.com/mod.xsd"]}, "tables": tables}
    )


def _minimal_csv_zip() -> bytes:
    """Build a well-formed xBRL-CSV ZIP that passes CSV-001..CSV-005."""
    return _make_zip(
        **{
            "META-INF/reportPackage.json": _good_report_package_json(),
            "reports/report.json": _good_report_json(),
        }
    )


def _write_and_validate(data: bytes, eba: bool = False) -> list:
    with NamedTemporaryFile(suffix=".zip", delete=False) as f:
        f.write(data)
        f.flush()
        return run_validation(f.name, eba=eba)


def _findings_for(results: list, rule_id: str) -> list:
    return [r for r in results if r.rule_id == rule_id]


# ── helpers ──────────────────────────────────────────────────────────


def _ensure_registered() -> None:
    """Ensure csv_package rule implementations are registered."""
    if ("CSV-001", None) not in _impl_registry:
        if _MOD in sys.modules:
            importlib.reload(sys.modules[_MOD])
        else:
            importlib.import_module(_MOD)


# ── CSV-001 ──────────────────────────────────────────────────────────


class TestCSV001ValidZip:
    """Tests for the CSV-001 rule implementation."""

    def setup_method(self) -> None:
        _ensure_registered()

    def test_valid_zip_no_findings(self):
        """A valid ZIP with CSV content produces no CSV-001 findings."""
        results = _write_and_validate(_minimal_csv_zip())
        assert _findings_for(results, "CSV-001") == []

    def test_not_a_zip_random_bytes(self):
        """Random bytes with .zip extension trigger CSV-001."""
        results = _write_and_validate(b"this is definitely not a zip file")
        findings = _findings_for(results, "CSV-001")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR

    def test_empty_file(self):
        """An empty .zip file triggers CSV-001."""
        results = _write_and_validate(b"")
        findings = _findings_for(results, "CSV-001")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR

    def test_truncated_zip(self):
        """A truncated ZIP triggers CSV-001."""
        results = _write_and_validate(_minimal_csv_zip()[:10])
        findings = _findings_for(results, "CSV-001")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR

    def test_finding_location_is_filename(self):
        """The finding location contains the file name."""
        with NamedTemporaryFile(suffix=".zip", delete=False) as f:
            f.write(b"not a zip")
            f.flush()
            results = run_validation(f.name)
            filename = Path(f.name).name
        findings = _findings_for(results, "CSV-001")
        assert len(findings) == 1
        assert filename in findings[0].location

    def test_finding_message_contains_detail(self):
        """The finding message includes the error detail."""
        results = _write_and_validate(b"not a zip")
        findings = _findings_for(results, "CSV-001")
        assert len(findings) == 1
        assert "valid ZIP archive" in findings[0].message

    def test_finding_rule_set_is_csv(self):
        """The finding rule_set is 'csv'."""
        results = _write_and_validate(b"not a zip")
        findings = _findings_for(results, "CSV-001")
        assert len(findings) == 1
        assert findings[0].rule_set == "csv"


# ── CSV-002 ──────────────────────────────────────────────────────────


class TestCSV002ReportPackageJsonExists:
    """Tests for CSV-002: META-INF/reportPackage.json must exist."""

    def setup_method(self) -> None:
        _ensure_registered()

    def test_present_no_findings(self):
        """A ZIP containing META-INF/reportPackage.json passes."""
        results = _write_and_validate(_minimal_csv_zip())
        assert _findings_for(results, "CSV-002") == []

    def test_missing_report_package_json(self):
        """A ZIP without META-INF/reportPackage.json triggers CSV-002."""
        data = _make_zip(**{"reports/report.json": _good_report_json()})
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-002")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR

    def test_wrong_path_does_not_count(self):
        """reportPackage.json at a wrong path still triggers CSV-002."""
        data = _make_zip(
            **{
                "other/reportPackage.json": _good_report_package_json(),
                "reports/report.json": _good_report_json(),
            }
        )
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-002")
        assert len(findings) == 1

    def test_bad_zip_no_csv002_finding(self):
        """An invalid ZIP does not trigger CSV-002 (CSV-001 handles it)."""
        results = _write_and_validate(b"not a zip")
        assert _findings_for(results, "CSV-002") == []

    def test_finding_message_contains_detail(self):
        """The finding message mentions the missing file."""
        data = _make_zip(**{"reports/report.json": _good_report_json()})
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-002")
        assert len(findings) == 1
        assert "reportPackage.json" in findings[0].message


# ── CSV-003 ──────────────────────────────────────────────────────────


class TestCSV003DocumentType:
    """Tests for CSV-003: reportPackage.json documentType check."""

    def setup_method(self) -> None:
        _ensure_registered()

    def test_correct_document_type_no_findings(self):
        """Correct documentType produces no CSV-003 findings."""
        results = _write_and_validate(_minimal_csv_zip())
        assert _findings_for(results, "CSV-003") == []

    def test_wrong_document_type(self):
        """A wrong documentType triggers CSV-003."""
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": json.dumps(
                    {"documentInfo": {"documentType": "wrong"}}
                ),
                "reports/report.json": _good_report_json(),
            }
        )
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-003")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR
        assert "wrong" in findings[0].message

    def test_missing_document_type_key(self):
        """Missing documentType key triggers CSV-003."""
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": json.dumps({"other": "value"}),
                "reports/report.json": _good_report_json(),
            }
        )
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-003")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR

    def test_invalid_json(self):
        """Invalid JSON in reportPackage.json triggers CSV-003."""
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": "not json {{",
                "reports/report.json": _good_report_json(),
            }
        )
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-003")
        assert len(findings) == 1
        assert "invalid JSON" in findings[0].message

    def test_missing_file_skips_csv003(self):
        """When reportPackage.json is missing, CSV-003 does not fire."""
        data = _make_zip(**{"reports/report.json": _good_report_json()})
        results = _write_and_validate(data)
        assert _findings_for(results, "CSV-003") == []

    def test_finding_location_is_file_path(self):
        """The finding location references the reportPackage.json path."""
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": json.dumps(
                    {"documentInfo": {"documentType": "bad"}}
                ),
                "reports/report.json": _good_report_json(),
            }
        )
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-003")
        assert len(findings) == 1
        assert "reportPackage.json" in findings[0].location


# ── CSV-004 ──────────────────────────────────────────────────────────


class TestCSV004ReportJsonExists:
    """Tests for CSV-004: exactly one reports/report.json."""

    def setup_method(self) -> None:
        _ensure_registered()

    def test_present_no_findings(self):
        """A ZIP with reports/report.json passes CSV-004."""
        results = _write_and_validate(_minimal_csv_zip())
        assert _findings_for(results, "CSV-004") == []

    def test_missing_report_json(self):
        """A ZIP without reports/report.json triggers CSV-004."""
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": _good_report_package_json(),
            }
        )
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-004")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR
        assert "not found" in findings[0].message

    def test_nested_report_json_does_not_count(self):
        """report.json under a subdirectory does not satisfy CSV-004."""
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": _good_report_package_json(),
                "sub/reports/report.json": "{}",
            }
        )
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-004")
        assert len(findings) == 1

    def test_bad_zip_no_csv004_finding(self):
        """An invalid ZIP does not trigger CSV-004."""
        results = _write_and_validate(b"not a zip")
        assert _findings_for(results, "CSV-004") == []


# ── CSV-005 ──────────────────────────────────────────────────────────


class TestCSV005NoExtraneousFiles:
    """Tests for CSV-005: no extraneous files in ZIP."""

    def setup_method(self) -> None:
        _ensure_registered()

    def test_clean_zip_no_findings(self):
        """A ZIP with only expected files passes CSV-005."""
        results = _write_and_validate(_minimal_csv_zip())
        assert _findings_for(results, "CSV-005") == []

    def test_ds_store_detected(self):
        """.DS_Store triggers CSV-005."""
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": _good_report_package_json(),
                "reports/report.json": _good_report_json(),
                ".DS_Store": "",
            }
        )
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-005")
        assert len(findings) == 1
        assert findings[0].severity == Severity.ERROR
        assert ".DS_Store" in findings[0].message

    def test_thumbs_db_detected(self):
        """Thumbs.db triggers CSV-005."""
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": _good_report_package_json(),
                "reports/report.json": _good_report_json(),
                "Thumbs.db": "",
            }
        )
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-005")
        assert len(findings) == 1
        assert "Thumbs.db" in findings[0].message

    def test_macosx_directory_file_detected(self):
        """Files inside __MACOSX/ trigger CSV-005."""
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": _good_report_package_json(),
                "reports/report.json": _good_report_json(),
                "__MACOSX/._report.json": "",
            }
        )
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-005")
        assert len(findings) == 1
        assert "__MACOSX" in findings[0].message

    def test_multiple_extraneous_files(self):
        """Multiple extraneous files produce one finding each."""
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": _good_report_package_json(),
                "reports/report.json": _good_report_json(),
                ".DS_Store": "",
                "Thumbs.db": "",
            }
        )
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-005")
        assert len(findings) == 2

    def test_declared_table_files_allowed(self):
        """Declared CSV data table files are not flagged."""
        report = _good_report_json(t1="T01.00.csv", t2="T02.00.csv")
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": _good_report_package_json(),
                "reports/report.json": report,
                "reports/T01.00.csv": "data",
                "reports/T02.00.csv": "data",
            }
        )
        results = _write_and_validate(data)
        assert _findings_for(results, "CSV-005") == []

    def test_undeclared_csv_in_reports_detected(self):
        """A CSV file not declared in report.json triggers CSV-005."""
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": _good_report_package_json(),
                "reports/report.json": _good_report_json(),
                "reports/unexpected.csv": "data",
            }
        )
        results = _write_and_validate(data)
        findings = _findings_for(results, "CSV-005")
        assert len(findings) == 1
        assert "unexpected.csv" in findings[0].message

    def test_parameters_and_filing_indicators_allowed(self):
        """parameters.csv and FilingIndicators.csv are always allowed."""
        data = _make_zip(
            **{
                "META-INF/reportPackage.json": _good_report_package_json(),
                "reports/report.json": _good_report_json(),
                "reports/parameters.csv": "p,v",
                "reports/FilingIndicators.csv": "fi,v",
            }
        )
        results = _write_and_validate(data)
        assert _findings_for(results, "CSV-005") == []

    def test_bad_zip_no_csv005_finding(self):
        """An invalid ZIP does not trigger CSV-005."""
        results = _write_and_validate(b"not a zip")
        assert _findings_for(results, "CSV-005") == []

    def test_directory_entries_ignored(self):
        """Pure directory entries (trailing /) are not flagged."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("META-INF/reportPackage.json", _good_report_package_json())
            zf.writestr("reports/report.json", _good_report_json())
            # Add a directory entry explicitly
            zf.writestr("META-INF/", "")
            zf.writestr("reports/", "")
        data = buf.getvalue()
        results = _write_and_validate(data)
        assert _findings_for(results, "CSV-005") == []


# ── CSV-005 / CSV-007: attachments folder (EBA Filing Rules v5.10) ────


def _package_with(extra: dict, root: str = "") -> bytes:
    """Build a minimal package plus extra entries (str or bytes contents)."""
    files = {
        f"{root}META-INF/reportPackage.json": _good_report_package_json(),
        f"{root}reports/report.json": _good_report_json(),
        **{f"{root}{name}": content for name, content in extra.items()},
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def _inner_zip(names: list, encrypted: tuple = ()) -> bytes:
    """Build a ZIP; entries in ``encrypted`` get the encryption flag in the directory."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name in names:
            zf.writestr(name, b"x")
            if name in encrypted:
                # writestr resets the flags; the central directory is written on close.
                zf.getinfo(name).flag_bits |= 0x1
    return buf.getvalue()


def _with_zip64_end_record(names: list, classic: tuple, zip64: tuple, pad: int = 0) -> bytes:
    """Rebuild a ZIP's end records.

    ``classic`` and ``zip64`` are (count, size) of the classic end record and of a Zip64
    record + locator placed before it.  ``pad`` incompressible bytes are prepended so a large
    declared Zip64 size stays consistent (zipfile requires offset + size == record position).
    """
    inner = _inner_zip(names)
    eocd = inner.rindex(b"PK\x05\x06")
    out = os.urandom(pad) + inner[:eocd]
    count, size = zip64
    record = struct.pack(
        "<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0, count, count, size, len(out) - size
    )
    locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, len(out), 1)
    count, size = classic
    classic_record = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, count, count, size, 0, 0)
    return out + record + locator + classic_record


class TestAttachmentsFolder:
    """CSV-005 accepts attachments/; CSV-007 checks the EBA rules for it."""

    def setup_method(self) -> None:
        _ensure_registered()

    def test_pdf_in_rooted_package_ok(self):
        data = _package_with({"attachments/notes.pdf": b"%PDF"}, root="pkg/")
        results = _write_and_validate(data, eba=True)
        assert _findings_for(results, "CSV-005") == []
        assert _findings_for(results, "CSV-007") == []

    def test_flat_package_xlsx_and_uppercase_csv_ok(self):
        data = _package_with({"attachments/data.xlsx": b"x", "attachments/x.CSV": "a,b"})
        results = _write_and_validate(data, eba=True)
        assert _findings_for(results, "CSV-005") == []
        assert _findings_for(results, "CSV-007") == []

    def test_real_sample_with_attachment(self):
        src = Path(__file__).parent / "test_files" / "sample_3_3" / "test1_out.zip"
        buf = io.BytesIO(src.read_bytes())
        with zipfile.ZipFile(buf, "a") as zf:
            zf.writestr("test1_in/attachments/notes.pdf", b"%PDF")
        results = _write_and_validate(buf.getvalue(), eba=True)
        assert _findings_for(results, "CSV-005") == []
        assert _findings_for(results, "CSV-007") == []

    def test_forbidden_extension_reported_by_name(self):
        for name in ("macro.xlsm", "old.xls"):
            data = _package_with({f"attachments/{name}": b"x"})
            results = _write_and_validate(data, eba=True)
            findings = _findings_for(results, "CSV-007")
            assert len(findings) == 1
            assert findings[0].severity == Severity.ERROR
            assert name in findings[0].message
            assert _findings_for(results, "CSV-005") == []

    def test_subfolder_reported_once(self):
        data = _package_with({"attachments/sub/x.pdf": b"x", "attachments/sub/y.pdf": b"x"})
        results = _write_and_validate(data, eba=True)
        findings = _findings_for(results, "CSV-007")
        assert len(findings) == 1
        assert "attachments/sub/" in findings[0].message
        assert _findings_for(results, "CSV-005") == []

    def test_zip_with_allowed_files_ok(self):
        inner = _inner_zip(["a.pdf", "b.XLSX", "c.csv", "folder/"])
        data = _package_with({"attachments/a.zip": inner})
        results = _write_and_validate(data, eba=True)
        assert _findings_for(results, "CSV-007") == []

    def test_zip_with_docx_reported(self):
        data = _package_with({"attachments/a.zip": _inner_zip(["ok.pdf", "bad.docx"])})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "a.zip" in findings[0].message
        assert "bad.docx" in findings[0].message
        assert "ok.pdf" not in findings[0].message

    def test_zip_with_nested_zip_reported(self):
        data = _package_with({"attachments/a.zip": _inner_zip(["n.zip"])})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "n.zip" in findings[0].message

    def test_zip_with_encrypted_entry_reported(self):
        inner = _inner_zip(["secret.pdf", "plain.pdf"], encrypted=("secret.pdf",))
        data = _package_with({"attachments/a.zip": inner})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "secret.pdf" in findings[0].message
        assert "plain.pdf" not in findings[0].message

    def test_zip_listing_is_capped_at_ten(self):
        names = [f"f{i:02d}.txt" for i in range(12)]
        data = _package_with({"attachments/a.zip": _inner_zip(names)})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "12 entries" in findings[0].message
        assert "f09.txt" in findings[0].message
        assert "f10.txt" not in findings[0].message

    def test_zip_listing_of_exactly_ten_is_complete(self):
        names = [f"f{i:02d}.txt" for i in range(10)]
        data = _package_with({"attachments/a.zip": _inner_zip(names)})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "10 entries" in findings[0].message
        assert "f09.txt" in findings[0].message
        assert ", ..." not in findings[0].message

    def test_broken_zip_reported_without_crash(self):
        data = _package_with({"attachments/broken.zip": b"not a zip"})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "broken.zip" in findings[0].message

    def test_zip_with_invalid_utf8_name_reported_without_crash(self):
        inner = bytearray(_inner_zip(["abcd"]))
        # Set the UTF-8 flag (0x0800) in the central directory record and corrupt the name.
        cd = inner.rindex(b"PK\x01\x02")
        inner[cd + 9] |= 0x08
        name_at = cd + 46
        inner[name_at : name_at + 4] = b"\xff\xfe\xff\xfe"
        data = _package_with({"attachments/a.zip": bytes(inner)})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "a.zip" in findings[0].message

    def test_empty_subfolder_entry_reported(self):
        buf = io.BytesIO(_package_with({}))
        with zipfile.ZipFile(buf, "a") as zf:
            zf.writestr("attachments/sub/", b"")
        results = _write_and_validate(buf.getvalue(), eba=True)
        findings = _findings_for(results, "CSV-007")
        assert len(findings) == 1
        assert "attachments/sub/" in findings[0].message
        assert _findings_for(results, "CSV-005") == []

    def test_other_folders_still_extraneous(self):
        for name in ("extra/file.txt", "Attachments/notes.pdf"):
            data = _package_with({name: b"x"})
            findings = _findings_for(_write_and_validate(data, eba=True), "CSV-005")
            assert len(findings) == 1
            assert name in findings[0].message

    def test_eba_false_ignores_attachments(self):
        data = _package_with(
            {
                "attachments/macro.xlsm": b"x",
                "attachments/sub/x.pdf": b"x",
                "attachments/n.pdf": b"x",
            }
        )
        results = _write_and_validate(data, eba=False)
        assert _findings_for(results, "CSV-005") == []
        assert _findings_for(results, "CSV-007") == []

    def test_rooted_package_checks_files_and_zips(self):
        data = _package_with(
            {
                "attachments/macro.xlsm": b"x",
                "attachments/a.zip": _inner_zip(["bad.docx"]),
            },
            root="pkg/",
        )
        results = _write_and_validate(data, eba=True)
        messages = sorted(f.message for f in _findings_for(results, "CSV-007"))
        assert len(messages) == 2
        assert "attachments/a.zip" in messages[0]
        assert "bad.docx" in messages[0]
        assert "macro.xlsm" in messages[1]
        locations = sorted(f.location for f in _findings_for(results, "CSV-007"))
        assert locations == ["pkg/attachments/a.zip", "pkg/attachments/macro.xlsm"]
        assert _findings_for(results, "CSV-005") == []

    def test_bare_attachments_directory_entry_ok(self):
        for root in ("", "pkg/"):
            buf = io.BytesIO(_package_with({"attachments/n.pdf": b"x"}, root=root))
            with zipfile.ZipFile(buf, "a") as zf:
                zf.writestr(f"{root}attachments/", b"")
            results = _write_and_validate(buf.getvalue(), eba=True)
            assert _findings_for(results, "CSV-007") == []
            assert _findings_for(results, "CSV-005") == []

    def test_duplicate_zip_names_are_all_inspected(self):
        buf = io.BytesIO(_package_with({"attachments/a.zip": _inner_zip(["bad.docx"])}))
        with zipfile.ZipFile(buf, "a") as zf, warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)  # the duplicate name is the point
            zf.writestr("attachments/a.zip", _inner_zip(["ok.pdf"]))
        findings = _findings_for(_write_and_validate(buf.getvalue(), eba=True), "CSV-007")
        assert len(findings) == 1
        assert "bad.docx" in findings[0].message

    def test_zip_with_too_many_entries_reported(self):
        names = [f"e{i}.pdf" for i in range(10_001)]
        data = _package_with({"attachments/a.zip": _inner_zip(names)})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "a.zip" in findings[0].message
        assert "too many entries" in findings[0].message

    def test_zip_at_entry_limit_is_inspected(self):
        names = [f"e{i}.pdf" for i in range(10_000)]
        data = _package_with({"attachments/a.zip": _inner_zip(names)})
        assert _findings_for(_write_and_validate(data, eba=True), "CSV-007") == []

    def test_zip_with_oversized_directory_reported(self):
        # Entry count says 1, but the directory size is declared far over the limit.
        inner = bytearray(_inner_zip(["a.pdf"]))
        eocd = inner.rindex(b"PK\x05\x06")
        inner[eocd + 12 : eocd + 16] = (50_000_000).to_bytes(4, "little")
        data = _package_with({"attachments/a.zip": bytes(inner)})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "central directory that is too large" in findings[0].message

    def test_zip_with_truncated_end_record_reported(self):
        data = _package_with({"attachments/a.zip": b"PK\x05\x06\x00\x00"})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "a.zip" in findings[0].message

    def test_attachments_reports_folder_is_not_a_data_table(self):
        # Invalid UTF-8 would give CSV-040 if the file were taken for a data table.
        for root in ("", "pkg/"):
            data = _package_with({"attachments/reports/x.csv": b"\xff\xfe"}, root=root)
            results = _write_and_validate(data, eba=False)
            assert _findings_for(results, "CSV-040") == []
            assert _findings_for(results, "CSV-005") == []

    def test_directory_size_cap_alone(self):
        # Fewer than 10,001 entries, but a central directory over the size cap.
        names = [f"{i:05d}-{'x' * 600}.pdf" for i in range(9_000)]
        data = _package_with({"attachments/a.zip": _inner_zip(names)})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "central directory that is too large" in findings[0].message

    @staticmethod
    def _limit_zip(extra_name_chars: int) -> bytes:
        """10,000 entries whose central directory is the size cap plus ``extra_name_chars``."""
        # A central directory record is 46 bytes plus the name: 466-char names give 512 bytes.
        names = [f"{i:05d}{'x' * 457}.pdf" for i in range(10_000)]
        names[0] = names[0][:-4] + "x" * extra_name_chars + ".pdf"
        inner = _inner_zip(names)
        directory = len(inner) - 22 - zipfile.ZipFile(io.BytesIO(inner)).start_dir
        assert directory == 5_120_000 + extra_name_chars  # the fixture hits the cap exactly
        return inner

    def test_directory_exactly_at_size_cap_is_inspected(self):
        data = _package_with({"attachments/a.zip": self._limit_zip(0)})
        assert _findings_for(_write_and_validate(data, eba=True), "CSV-007") == []

    def test_directory_one_byte_over_cap_reported_as_too_large(self):
        # Exactly 10,000 entries (not too many), one byte over the directory size cap.
        data = _package_with({"attachments/a.zip": self._limit_zip(1)})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "central directory that is too large" in findings[0].message

    def test_valid_zip64_attachment_ok(self):
        # Classic record holds the Zip64 sentinels; the Zip64 record has the real values.
        names = [f"doc{i}.pdf" for i in range(5)]
        plain = _inner_zip(names)
        real_size = len(plain) - 22 - zipfile.ZipFile(io.BytesIO(plain)).start_dir
        inner = _with_zip64_end_record(names, (0xFFFF, 0xFFFFFFFF), (5, real_size))
        assert zipfile.ZipFile(io.BytesIO(inner)).namelist() == names  # the fixture is valid
        data = _package_with({"attachments/a.zip": inner})
        assert _findings_for(_write_and_validate(data, eba=True), "CSV-007") == []

    def test_zip64_record_cannot_hide_a_large_directory(self):
        # Classic record says 1 entry / 46 bytes; the Zip64 record (which zipfile prefers)
        # declares a directory over the cap.  Fewer than 10,001 entries, so only the
        # check before reading the directory can catch it.
        names = [f"doc{i}.pdf" for i in range(5)]
        inner = _with_zip64_end_record(names, (1, 46), (5, 5_200_000), pad=5_200_000)
        data = _package_with({"attachments/a.zip": inner})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "central directory that is too large" in findings[0].message

    def test_zip_without_end_record_reported(self):
        data = _package_with({"attachments/a.zip": b"random bytes " * 50})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "a.zip" in findings[0].message

    def test_lying_entry_count_is_caught_after_reading_directory(self):
        # Declared count 1 and a directory under the size cap, but 11,000 real entries.
        names = [f"e{i}.pdf" for i in range(11_000)]
        inner = bytearray(_inner_zip(names))
        eocd = inner.rindex(b"PK\x05\x06")
        inner[eocd + 8 : eocd + 12] = (1).to_bytes(2, "little") * 2
        data = _package_with({"attachments/a.zip": bytes(inner)})
        findings = _findings_for(_write_and_validate(data, eba=True), "CSV-007")
        assert len(findings) == 1
        assert "too many entries" in findings[0].message

    @pytest.mark.parametrize("missing", ["_EndRecData", "_ECD_SIZE", "_ECD_ENTRIES_TOTAL"])
    def test_module_imports_without_private_zipfile_api(self, monkeypatch, missing):
        monkeypatch.delattr(zipfile, missing)
        saved = dict(_impl_registry)
        try:
            for key, func in list(_impl_registry.items()):
                if func.__module__ == _MOD:
                    del _impl_registry[key]
            attachments = importlib.reload(sys.modules[_ATT_MOD])
            assert callable(attachments.inspect_attached_zip)
            module = importlib.reload(sys.modules[_MOD])
            assert callable(module.check_attachments_folder)
        finally:
            monkeypatch.undo()
            _impl_registry.clear()
            _impl_registry.update(saved)

    @pytest.mark.parametrize("missing", ["_EndRecData", "_ECD_SIZE", "_ECD_ENTRIES_TOTAL"])
    def test_missing_private_zipfile_api_degrades_gracefully(self, monkeypatch, missing):
        # zipfile itself needs its private names, so the rule module sees a copy without one.
        stub = types.SimpleNamespace(**{k: v for k, v in vars(zipfile).items() if k != missing})
        monkeypatch.setattr(sys.modules[_ATT_MOD], "zipfile", stub)
        data = _package_with(
            {
                "attachments/a.zip": _inner_zip(["ok.pdf"]),
                "attachments/notes.pdf": b"%PDF",
                "attachments/bad.xlsm": b"x",
            }
        )
        results = _write_and_validate(data, eba=True)
        messages = [f.message for f in _findings_for(results, "CSV-007")]
        assert len(messages) == 2
        assert any("a.zip" in m and "cannot be inspected safely" in m for m in messages)
        assert any("bad.xlsm" in m for m in messages)
        assert not any("notes.pdf" in m for m in messages)
        # Other rules keep working.
        assert _findings_for(results, "CSV-005") == []
        assert _findings_for(results, "CSV-002") == []

    def test_attached_zip_is_streamed_not_loaded_in_memory(self):
        # 64 MB attachment: loading it whole would peak above its size.
        inner_buf = io.BytesIO()
        with zipfile.ZipFile(inner_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("big.csv", os.urandom(1 << 20) * 64)
        inner = inner_buf.getvalue()
        data = _package_with({"attachments/a.zip": inner})
        tracemalloc.start()
        try:
            results = _write_and_validate(data, eba=True)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert _findings_for(results, "CSV-007") == []
        assert peak < 40_000_000
