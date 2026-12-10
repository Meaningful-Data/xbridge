"""Tests for the safe handling of untrusted inputs (ZIP bombs, unsafe entries, XML entities)."""

import zipfile
from pathlib import Path

import pytest
from lxml import etree

from xbridge._input_safety import (
    MAX_ZIP_ENTRIES,
    check_zip,
    extract_zip,
    xml_parser,
)
from xbridge.api import convert_instance
from xbridge.exceptions import UnsafeInputError
from xbridge.instance import CsvInstance
from xbridge.validation import validate

BOMB_CONTENT = b"0" * (2 * 1024 * 1024)


def _zip(path: Path, entries: list, compression: int = zipfile.ZIP_DEFLATED) -> Path:
    with zipfile.ZipFile(path, "w", compression) as archive:
        for name, data in entries:
            # Set after construction, which turns "\" into "/" on Windows.
            info = zipfile.ZipInfo(name)
            info.filename = name
            info.compress_type = compression
            archive.writestr(info, data)
    return path


def _encrypted(path: Path) -> Path:
    """Zipfile cannot write encrypted entries, so the flag bit is patched in both headers."""
    _zip(path, [("reports/t.csv", b"a,b\n")])
    data = bytearray(path.read_bytes())
    for signature, flag_offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        position = data.find(signature)
        data[position + flag_offset] |= 0x1
    path.write_bytes(bytes(data))
    return path


def _symlink(path: Path) -> Path:
    info = zipfile.ZipInfo("reports/link.csv")
    info.external_attr = 0o120777 << 16
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(info, "/etc/passwd")
    return path


class TestCheckZip:
    def test_accepts_a_normal_package(self, tmp_path):
        check_zip(
            _zip(
                tmp_path / "ok.zip",
                [("pkg/reports/report.json", b"{}"), ("pkg/META-INF/reportPackage.json", b"{}")],
            )
        )

    def test_accepts_a_small_entry_with_a_high_ratio(self, tmp_path):
        check_zip(_zip(tmp_path / "small.zip", [("reports/t.csv", b"0" * 900_000)]))

    def test_rejects_a_zip_bomb(self, tmp_path):
        with pytest.raises(UnsafeInputError, match="possible ZIP bomb"):
            check_zip(_zip(tmp_path / "bomb.zip", [("reports/t.csv", BOMB_CONTENT)]))

    def test_rejects_too_many_entries(self, tmp_path):
        entries = [(f"f{i}.csv", b"") for i in range(MAX_ZIP_ENTRIES + 1)]
        with pytest.raises(UnsafeInputError, match="the maximum is"):
            check_zip(_zip(tmp_path / "many.zip", entries, zipfile.ZIP_STORED))

    @pytest.mark.parametrize(
        "name",
        [
            "../escape.csv",
            "/abs.csv",
            "reports\\t.csv",
            "C:/t.csv",
            "a//b.csv",
            "a/./b.csv",
            "a\x01.csv",
        ],
    )
    def test_rejects_unsafe_paths(self, tmp_path, name):
        with pytest.raises(UnsafeInputError, match="invalid path"):
            check_zip(_zip(tmp_path / "path.zip", [(name, b"x")]))

    def test_rejects_an_encrypted_entry(self, tmp_path):
        with pytest.raises(UnsafeInputError, match="encrypted entry"):
            check_zip(_encrypted(tmp_path / "enc.zip"))

    def test_rejects_a_symbolic_link(self, tmp_path):
        with pytest.raises(UnsafeInputError, match="symbolic link"):
            check_zip(_symlink(tmp_path / "link.zip"))

    def test_rejects_an_unusual_compression_method(self, tmp_path):
        with pytest.raises(UnsafeInputError, match="compression method"):
            check_zip(_zip(tmp_path / "bz2.zip", [("reports/t.csv", b"x")], zipfile.ZIP_BZIP2))

    def test_a_file_that_is_not_a_zip_raises_bad_zip_file(self, tmp_path):
        path = tmp_path / "not.zip"
        path.write_bytes(b"hello")
        with pytest.raises(zipfile.BadZipFile):
            check_zip(path)


class TestExtractZip:
    def test_extracts_a_normal_package(self, tmp_path):
        source = _zip(tmp_path / "ok.zip", [("pkg/reports/report.json", b"{}")])
        extract_zip(source, tmp_path / "out")
        assert (tmp_path / "out" / "pkg" / "reports" / "report.json").read_bytes() == b"{}"

    def test_extracts_nothing_from_a_zip_bomb(self, tmp_path):
        source = _zip(tmp_path / "bomb.zip", [("reports/t.csv", BOMB_CONTENT)])
        with pytest.raises(UnsafeInputError):
            extract_zip(source, tmp_path / "out")
        assert not (tmp_path / "out").exists()


class TestXmlParser:
    def test_rejects_external_entities(self, tmp_path):
        secret = tmp_path / "secret.txt"
        secret.write_text("SECRET")
        xml = (f'<!DOCTYPE r [<!ENTITY x SYSTEM "{secret.as_uri()}">]><r>&x;</r>').encode()
        with pytest.raises(etree.XMLSyntaxError, match=r"\bx\b"):
            etree.fromstring(xml, xml_parser())

    def test_rejects_exponential_entity_expansion(self):
        entities = '<!ENTITY a "aaaaaaaaaa">' + "".join(
            f'<!ENTITY {name} "{("&" + previous + ";") * 10}">'
            for previous, name in zip("abcdef", "bcdefg", strict=False)
        )
        xml = f"<!DOCTYPE r [{entities}]><r>&g;</r>".encode()
        with pytest.raises(etree.XMLSyntaxError, match="amplification"):
            etree.fromstring(xml, xml_parser())

    def test_expands_internal_entities_as_lxml_does_by_default(self):
        root = etree.fromstring(b'<!DOCTYPE r [<!ENTITY x "hello">]><r>&x;</r>', xml_parser())
        assert root.text == "hello"

    def test_parses_plain_xml_unchanged(self):
        xml = b'<r xmlns="urn:x" a="1"><c>t</c></r>'
        assert etree.tostring(etree.fromstring(xml, xml_parser())) == xml


class TestEntryPoints:
    def test_validate_rejects_a_csv_zip_bomb(self, tmp_path):
        source = _zip(
            tmp_path / "bomb.zip",
            [("pkg/reports/report.json", b"{}"), ("pkg/reports/t.csv", BOMB_CONTENT)],
        )
        with pytest.raises(UnsafeInputError):
            validate(source)

    def test_validate_rejects_an_xml_zip_bomb(self, tmp_path):
        source = _zip(
            tmp_path / "bomb.zip", [("instance.xbrl", b"<a/>" + b" " * len(BOMB_CONTENT))]
        )
        with pytest.raises(UnsafeInputError):
            validate(source)

    def test_validate_still_reports_a_broken_zip_as_a_finding(self, tmp_path):
        path = tmp_path / "broken.zip"
        path.write_bytes(b"not a zip")
        results = validate(path)
        assert "CSV-001" in results["XBRL"]["errors"]

    def test_csv_instance_rejects_a_zip_bomb(self, tmp_path):
        source = _zip(
            tmp_path / "bomb.zip",
            [("pkg/reports/report.json", b"{}"), ("pkg/reports/t.csv", BOMB_CONTENT)],
        )
        with pytest.raises(UnsafeInputError):
            CsvInstance(source)

    def test_convert_instance_rejects_a_zip_bomb(self, tmp_path):
        source = _zip(
            tmp_path / "bomb.zip",
            [("pkg/reports/report.json", b"{}"), ("pkg/reports/t.csv", BOMB_CONTENT)],
        )
        with pytest.raises(UnsafeInputError):
            convert_instance(source, tmp_path / "out")
