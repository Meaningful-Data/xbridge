"""Tests for adding attachments when converting to an xBRL-CSV package (#152)."""

import io
import os
import sys
import zipfile
from pathlib import Path
from zipfile import ZipFile

import pytest

from xbridge import _attachments
from xbridge.__main__ import _convert_main
from xbridge._attachments import MAX_ZIP_ENTRIES, validate_attachments
from xbridge.api import convert_instance
from xbridge.converter import Converter
from xbridge.exceptions import AttachmentError
from xbridge.validation import validate

FILES = Path(__file__).parent / "test_files"
XML_SAMPLE = FILES / "sample_3_3" / "test1_in.xbrl"
DORA_SAMPLE = FILES / "sample_dora" / "test2_in.zip"


def _zip_bytes(names, *, encrypted=False):
    buf = io.BytesIO()
    with ZipFile(buf, "w") as zf:
        for name in names:
            zf.writestr(name, b"x")
    data = bytearray(buf.getvalue())
    if encrypted:
        # Set the "encrypted" flag bit in the central directory record of the only entry.
        pos = data.rindex(b"PK\x01\x02")
        data[pos + 8] |= 0x1
    return bytes(data)


def _file(directory: Path, name: str, content: bytes = b"content") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_bytes(content)
    return path


def _entries(zip_path: Path) -> dict:
    with ZipFile(zip_path) as zf:
        return {n: zf.read(n) for n in zf.namelist()}


def _convert_xml(out: Path, **kwargs) -> Path:
    out.mkdir(exist_ok=True)
    return convert_instance(XML_SAMPLE, out, strict_validation=False, **kwargs)


class TestXmlConversion:
    def test_attachment_is_written_with_same_bytes_and_validates(self, tmp_path):
        pdf = _file(tmp_path / "src", "notes.pdf", b"%PDF-1.7 \x00\xff binary")
        result = _convert_xml(tmp_path / "out", attachments=[pdf])
        entries = _entries(result)
        assert entries[f"{XML_SAMPLE.stem}/attachments/notes.pdf"] == b"%PDF-1.7 \x00\xff binary"
        findings = validate(result, eba=True, post_conversion=True)
        codes = {
            f["rule_id"]
            for s in findings.values()
            for k in ("errors", "warnings")
            for v in s[k].values()
            for f in v
        }
        assert "CSV-005" not in codes
        assert "CSV-007" not in codes

    def test_all_allowed_types_and_str_paths(self, tmp_path):
        zip_att = _file(tmp_path / "s", "bundle.ZIP", _zip_bytes(["a.pdf", "b.xlsx", "c.csv"]))
        paths = [
            str(_file(tmp_path / "s", "a.pdf")),
            _file(tmp_path / "s", "b.XLSX"),
            _file(tmp_path / "s", "c.csv"),
            zip_att,
        ]
        result = _convert_xml(tmp_path / "out", attachments=iter(paths))
        names = {n for n in _entries(result) if "/attachments/" in n}
        stem = XML_SAMPLE.stem
        assert names == {
            f"{stem}/attachments/{n}" for n in ("a.pdf", "b.XLSX", "c.csv", "bundle.ZIP")
        }

    def test_without_attachments_output_is_unchanged(self, tmp_path):
        omitted = _entries(_convert_xml(tmp_path / "o1"))
        none = _entries(_convert_xml(tmp_path / "o2", attachments=None))
        empty = _entries(_convert_xml(tmp_path / "o3", attachments=[]))
        assert not any("attachments" in n for n in omitted)
        # Compared: entry names and entry bytes (timestamps are not part of the comparison).
        assert none == omitted
        assert empty == omitted

    def test_attachments_do_not_alter_the_rest_of_the_package(self, tmp_path):
        plain = _entries(_convert_xml(tmp_path / "o1"))
        with_att = _entries(
            _convert_xml(tmp_path / "o2", attachments=[_file(tmp_path / "s", "n.pdf")])
        )
        assert {n: c for n, c in with_att.items() if "/attachments/" not in n} == plain


class TestRejection:
    def _assert_rejected(self, tmp_path, attachments, expected):
        out = tmp_path / "out"
        out.mkdir()
        with pytest.raises(AttachmentError) as excinfo:
            convert_instance(XML_SAMPLE, out, strict_validation=False, attachments=attachments)
        assert expected in str(excinfo.value)
        assert list(out.iterdir()) == []
        return excinfo.value

    def test_forbidden_extension_names_the_file(self, tmp_path):
        macro = _file(tmp_path / "s", "macro.xlsm")
        err = self._assert_rejected(tmp_path, [macro], "macro.xlsm")
        assert isinstance(err, ValueError)
        assert len(err.problems) == 1

    def test_duplicate_names_upper_case_first(self, tmp_path):
        a = _file(tmp_path / "a", "NOTES.pdf")
        b = _file(tmp_path / "b", "notes.pdf")
        self._assert_rejected(tmp_path, [a, b], "same file name")

    @pytest.mark.skipif(
        not hasattr(os, "geteuid") or os.geteuid() == 0, reason="permissions are not enforced"
    )
    @pytest.mark.parametrize("name", ["notes.pdf", "bundle.zip"])
    def test_unreadable_file(self, tmp_path, name):
        path = _file(tmp_path / "s", name)
        path.chmod(0)
        try:
            self._assert_rejected(tmp_path, [path], "cannot be read")
        finally:
            path.chmod(0o600)

    def test_missing_path(self, tmp_path):
        self._assert_rejected(tmp_path, [tmp_path / "nope.pdf"], "nope.pdf")

    def test_directory_is_not_a_file(self, tmp_path):
        (tmp_path / "dir.pdf").mkdir()
        self._assert_rejected(tmp_path, [tmp_path / "dir.pdf"], "not a regular file")

    def test_duplicate_names_ignoring_case(self, tmp_path):
        a = _file(tmp_path / "a", "notes.pdf")
        b = _file(tmp_path / "b", "NOTES.pdf")
        self._assert_rejected(tmp_path, [a, b], "same file name")

    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            (_zip_bytes(["doc.docx"]), "doc.docx"),
            (_zip_bytes(["inner.zip"]), "inner.zip"),
            (_zip_bytes(["secret.pdf"], encrypted=True), "secret.pdf"),
            (b"not a zip at all", "cannot be inspected as a ZIP file"),
        ],
        ids=["docx", "nested-zip", "encrypted", "corrupt"],
    )
    def test_bad_zip_attachment(self, tmp_path, content, expected):
        bundle = _file(tmp_path / "s", "bundle.zip", content)
        self._assert_rejected(tmp_path, [bundle], expected)

    def test_zip_with_too_many_entries(self, tmp_path):
        bundle = _file(
            tmp_path / "s",
            "big.zip",
            _zip_bytes([f"e{i}.pdf" for i in range(MAX_ZIP_ENTRIES + 1)]),
        )
        self._assert_rejected(tmp_path, [bundle], "too many entries")

    def test_zip_inspected_with_private_api_missing(self, tmp_path, monkeypatch):
        stub = type(sys)("zipfile")
        stub.__dict__.update({k: v for k, v in vars(zipfile).items() if k != "_EndRecData"})
        monkeypatch.setattr(_attachments, "zipfile", stub)
        bundle = _file(tmp_path / "s", "ok.zip", _zip_bytes(["a.pdf"]))
        self._assert_rejected(tmp_path, [bundle], "cannot be inspected safely")

    def test_every_problem_is_listed(self, tmp_path):
        a = _file(tmp_path / "s", "a.exe")
        b = tmp_path / "missing.pdf"
        err = self._assert_rejected(tmp_path, [a, b], "a.exe")
        assert "missing.pdf" in str(err)
        assert len(err.problems) == 2

    def test_validate_attachments_accepts_valid_files(self, tmp_path):
        pdf = _file(tmp_path / "s", "a.pdf")
        assert validate_attachments([pdf]) == [(pdf, "a.pdf")]


def _csv_with_existing_attachments(tmp_path: Path, existing: str = "old.pdf") -> Path:
    with ZipFile(DORA_SAMPLE) as zf:
        root = zf.namelist()[0].split("/", 1)[0]
    src = tmp_path / "in" / DORA_SAMPLE.name
    src.parent.mkdir()
    with ZipFile(DORA_SAMPLE) as zin, ZipFile(src, "w") as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        zout.writestr(f"{root}/attachments/{existing}", b"old")
    return src


class TestCsvConversion:
    def test_existing_attachments_kept_and_new_added(self, tmp_path):
        src = _csv_with_existing_attachments(tmp_path)
        new = _file(tmp_path / "s", "new.xlsx", b"new bytes")
        out = tmp_path / "out"
        out.mkdir()
        result = Converter(src).convert(out, attachments=[new])
        entries = _entries(result)
        root = next(n for n in entries if "/attachments/" in n).split("/", 1)[0]
        assert entries[f"{root}/attachments/old.pdf"] == b"old"
        assert entries[f"{root}/attachments/new.xlsx"] == b"new bytes"

    def test_name_clash_with_existing_attachment_is_an_error(self, tmp_path):
        src = _csv_with_existing_attachments(tmp_path)
        clash = _file(tmp_path / "s", "OLD.pdf")
        out = tmp_path / "out"
        out.mkdir()
        with pytest.raises(AttachmentError, match="OLD.pdf"):
            Converter(src).convert(out, attachments=[clash])
        assert list(out.iterdir()) == []

    def test_clash_with_upper_case_existing_attachment(self, tmp_path):
        src = _csv_with_existing_attachments(tmp_path, "OLD.pdf")
        clash = _file(tmp_path / "s", "old.pdf")
        out = tmp_path / "out"
        out.mkdir()
        with pytest.raises(AttachmentError, match="old.pdf"):
            Converter(src).convert(out, attachments=[clash])
        assert list(out.iterdir()) == []

    def test_without_attachments_output_is_unchanged(self, tmp_path):
        out1, out2 = tmp_path / "o1", tmp_path / "o2"
        out1.mkdir()
        out2.mkdir()
        first = _entries(Converter(DORA_SAMPLE).convert(out1))
        second = _entries(Converter(DORA_SAMPLE).convert(out2, attachments=None))
        assert first == second
        assert not any("/attachments/" in n for n in first)

    def test_invalid_attachment_in_csv_conversion(self, tmp_path):
        out = tmp_path / "out"
        out.mkdir()
        with pytest.raises(AttachmentError, match="macro.xlsm"):
            Converter(DORA_SAMPLE).convert(out, attachments=[_file(tmp_path / "s", "macro.xlsm")])
        assert list(out.iterdir()) == []


class TestCli:
    def _run(self, monkeypatch, *args):
        monkeypatch.setattr(sys, "argv", ["xbridge", str(XML_SAMPLE), *map(str, args)])
        _convert_main()

    def test_repeated_attachment_option(self, tmp_path, monkeypatch):
        a = _file(tmp_path / "s", "a.pdf", b"AAA")
        b = _file(tmp_path / "s", "b.xlsx", b"BBB")
        out = tmp_path / "out"
        out.mkdir()
        self._run(
            monkeypatch,
            "--output-path",
            out,
            "--no-strict-validation",
            "--attachment",
            a,
            "--attachment",
            b,
        )
        entries = _entries(out / f"{XML_SAMPLE.stem}.zip")
        stem = XML_SAMPLE.stem
        assert entries[f"{stem}/attachments/a.pdf"] == b"AAA"
        assert entries[f"{stem}/attachments/b.xlsx"] == b"BBB"

    def test_invalid_attachment_exits_with_1_and_message(self, tmp_path, monkeypatch, capsys):
        bad = _file(tmp_path / "s", "macro.xlsm")
        out = tmp_path / "out"
        out.mkdir()
        with pytest.raises(SystemExit) as excinfo:
            self._run(monkeypatch, "--output-path", out, "--attachment", bad)
        assert excinfo.value.code == 1
        err = capsys.readouterr().err
        assert "macro.xlsm" in err
        assert "nothing was written" in err
        assert err.startswith("Error: Invalid attachments:")
        assert err.count("Invalid attachments") == 1
        assert list(out.iterdir()) == []


class TestWriteFailure:
    """A failure while writing the package must not leave a package behind."""

    @pytest.fixture
    def failing_write(self, monkeypatch):
        def boom(self, *args, **kwargs):
            raise OSError("disk full")

        monkeypatch.setattr(ZipFile, "write", boom)

    def test_xml_conversion_leaves_nothing(self, tmp_path, failing_write):
        out = tmp_path / "out"
        out.mkdir()
        with pytest.raises(OSError, match="disk full"):
            convert_instance(XML_SAMPLE, out, strict_validation=False)
        assert list(out.iterdir()) == []

    def test_csv_conversion_leaves_nothing(self, tmp_path, failing_write):
        out = tmp_path / "out"
        out.mkdir()
        with pytest.raises(OSError, match="disk full"):
            Converter(DORA_SAMPLE).convert(out)
        assert list(out.iterdir()) == []

    def test_existing_output_is_not_deleted(self, tmp_path, monkeypatch):
        out = tmp_path / "out"
        out.mkdir()
        existing = out / f"{XML_SAMPLE.stem}.zip"
        existing.write_bytes(b"previous")

        def boom(self, *args, **kwargs):
            raise OSError("disk full")

        monkeypatch.setattr(ZipFile, "write", boom)
        with pytest.raises(OSError, match="disk full"):
            convert_instance(XML_SAMPLE, out, strict_validation=False)
        assert existing.read_bytes() == b"previous"
        assert [p.name for p in out.iterdir()] == [existing.name]
