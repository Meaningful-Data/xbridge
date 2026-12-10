"""Tests for the safe handling of untrusted inputs (ZIP bombs, unsafe entries, XML entities)."""

import re
import struct
import tracemalloc
import zipfile
from pathlib import Path

import pytest
from lxml import etree

from xbridge import _input_safety
from xbridge._input_safety import (
    MAX_ZIP_ENTRIES,
    check_zip,
    extract_zip,
    read_zip_entry,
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


def _under_declared(path: Path, entries: list) -> Path:
    """The last entry declares 100 bytes in both headers but inflates to all of its content."""
    _zip(path, entries)
    data = bytearray(path.read_bytes())
    for signature, size_offset in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):
        struct.pack_into("<I", data, data.rfind(signature) + size_offset, 100)
    path.write_bytes(bytes(data))
    return path


def _invalid_deflate(path: Path) -> Path:
    """The compressed data starts with block type 11, which deflate reserves."""
    name = "reports/t.csv"
    _zip(path, [(name, b"a,b\n" * 100)])
    data = bytearray(path.read_bytes())
    data[data.find(b"PK\x03\x04") + 30 + len(name)] = 0xFF
    path.write_bytes(bytes(data))
    return path


def _wrong_crc(path: Path) -> Path:
    _zip(path, [("reports/t.csv", b"a,b\n")])
    data = bytearray(path.read_bytes())
    for signature, crc_offset in ((b"PK\x03\x04", 14), (b"PK\x01\x02", 16)):
        struct.pack_into("<I", data, data.find(signature) + crc_offset, 0xDEADBEEF)
    path.write_bytes(bytes(data))
    return path


def _nul_in_name(path: Path) -> Path:
    """Zipfile cannot write a NUL in a name, so it is patched into both headers."""
    _zip(path, [("reports/tX.csv", b"x")])
    data = path.read_bytes()
    assert data.count(b"tX.csv") == 2
    path.write_bytes(data.replace(b"tX.csv", b"t\x00.csv"))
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

    def test_rejects_a_total_size_over_the_limit(self, tmp_path, monkeypatch):
        monkeypatch.setattr(_input_safety, "MAX_TOTAL_UNCOMPRESSED_SIZE", 1000)
        entries = [(f"reports/t{i}.csv", b"0" * 400) for i in range(3)]
        with pytest.raises(UnsafeInputError, match="expands to 1200 bytes"):
            check_zip(_zip(tmp_path / "total.zip", entries))

    def test_accepts_a_total_size_at_the_limit(self, tmp_path, monkeypatch):
        monkeypatch.setattr(_input_safety, "MAX_TOTAL_UNCOMPRESSED_SIZE", 1200)
        entries = [(f"reports/t{i}.csv", b"0" * 400) for i in range(3)]
        check_zip(_zip(tmp_path / "total.zip", entries))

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

    def test_rejects_a_nul_in_a_name(self, tmp_path):
        with pytest.raises(UnsafeInputError, match="invalid path"):
            check_zip(_nul_in_name(tmp_path / "nul.zip"))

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


class TestReadZipEntry:
    def test_reads_an_entry(self, tmp_path):
        source = _zip(tmp_path / "ok.zip", [("reports/t.csv", b"a,b\n" * 50_000)])
        with zipfile.ZipFile(source) as archive:
            assert read_zip_entry(archive, "reports/t.csv") == b"a,b\n" * 50_000

    def test_accepts_a_zip_info(self, tmp_path):
        source = _zip(tmp_path / "ok.zip", [("reports/t.csv", b"a,b\n")])
        with zipfile.ZipFile(source) as archive:
            assert read_zip_entry(archive, archive.infolist()[0]) == b"a,b\n"

    def test_stops_at_the_declared_size_of_an_under_declared_entry(self, tmp_path):
        source = _under_declared(
            tmp_path / "liar.zip", [("reports/t.csv", b"0" * (50 * 1024 * 1024))]
        )
        tracemalloc.start()
        try:
            with (
                zipfile.ZipFile(source) as archive,
                pytest.raises(UnsafeInputError, match="corrupted entry"),
            ):
                read_zip_entry(archive, "reports/t.csv")
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        # ZipFile.read() would inflate all 50 MiB before the CRC check failed
        assert peak < 5 * 1024 * 1024

    @pytest.mark.parametrize("corrupt", [_wrong_crc, _invalid_deflate])
    def test_rejects_a_corrupted_entry(self, tmp_path, corrupt):
        with (
            zipfile.ZipFile(corrupt(tmp_path / "bad.zip")) as archive,
            pytest.raises(UnsafeInputError, match="corrupted entry in ZIP file: 'reports/t.csv'"),
        ):
            read_zip_entry(archive, "reports/t.csv")

    def test_validation_rules_do_not_call_zip_file_read(self):
        rules = Path(_input_safety.__file__).parent / "validation"
        offenders = [
            f"{path.relative_to(rules)}:{number}"
            for path in sorted(rules.rglob("*.py"))
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if re.search(r"\bzf\.read\(", line)
        ]
        assert offenders == [], "use read_zip_entry instead of ZipFile.read"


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

    @pytest.mark.parametrize(
        "tampered",
        ["pkg/META-INF/reportPackage.json", "pkg/reports/report.json", "pkg/reports/t.csv"],
    )
    def test_validate_rejects_a_tampered_entry(self, tmp_path, tampered):
        # Before, the rules took these as missing files, or validate raised BadZipFile.
        entries = {
            "pkg/META-INF/reportPackage.json": b'{"documentInfo": {}}' + b" " * 2000,
            "pkg/reports/report.json": b'{"documentInfo": {}}' + b" " * 2000,
            "pkg/reports/t.csv": b"datapoint,factValue\n" + b"dp1,1\n" * 5000,
        }
        last = entries.pop(tampered)
        source = _under_declared(tmp_path / "pkg.zip", [*entries.items(), (tampered, last)])
        with pytest.raises(UnsafeInputError, match="corrupted entry"):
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
