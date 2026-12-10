"""Safe reading of untrusted XBRL inputs: XML parsing and ZIP handling."""

from __future__ import annotations

import re
import stat
from pathlib import Path
from typing import Union
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from lxml import etree

from xbridge.exceptions import UnsafeInputError

# A report package has a few dozen files; thousands of entries only make sense as an attack
# that exhausts disk inodes or processing time.
MAX_ZIP_ENTRIES = 10_000

# Real report packages compress around 5:1, while a ZIP bomb reaches about 1000:1.
MAX_COMPRESSION_RATIO = 100
# Below 1 MiB uncompressed an entry cannot hurt whatever its ratio, so a short repetitive CSV
# that compresses very well is not rejected by mistake.
COMPRESSION_RATIO_MIN_SIZE = 1024 * 1024

ALLOWED_COMPRESSION_METHODS = {ZIP_STORED, ZIP_DEFLATED}

_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


def xml_parser() -> etree.XMLParser:
    """Parser for untrusted XML: no external DTD or entities, no network, libxml2 size limits.

    lxml >= 5 already defaults to this; it is pinned because the defaults have changed between
    releases. An external entity is a parse error rather than an unexpanded node, so a file
    carrying an XXE payload is rejected instead of passing silently.
    """
    return etree.XMLParser(
        # lxml-stubs still types this as bool; "internal" is valid since lxml 5.0
        resolve_entities="internal",  # type: ignore[arg-type]
        load_dtd=False,
        dtd_validation=False,
        no_network=True,
        huge_tree=False,
    )


def check_zip(path: Union[str, Path]) -> None:
    """Raise UnsafeInputError if the ZIP could harm the reader when extracted or read.

    Only the central directory is read, so nothing is decompressed. A file that is not a ZIP
    raises zipfile.BadZipFile, as before.
    """
    with ZipFile(path) as archive:
        entries = archive.infolist()
    if len(entries) > MAX_ZIP_ENTRIES:
        raise UnsafeInputError(
            f"the ZIP file has {len(entries)} entries; the maximum is {MAX_ZIP_ENTRIES}"
        )
    for entry in entries:
        _check_zip_entry(entry)


def extract_zip(path: Union[str, Path], destination: Union[str, Path]) -> None:
    """Extract a ZIP after check_zip has accepted it."""
    check_zip(path)
    with ZipFile(path) as archive:
        archive.extractall(destination)  # noqa: S202 - entries checked by check_zip


def _check_zip_entry(entry: ZipInfo) -> None:
    # The raw name: on Windows zipfile turns "\" into "/" in entry.filename, and it cuts
    # every name at the first NUL. A backslash or drive letter is a plain character on
    # Linux and a path on Windows, so both are rejected everywhere.
    name = entry.orig_filename
    if _CONTROL_CHARACTERS.search(name) or "\\" in name or ":" in name or name.startswith("/"):
        raise UnsafeInputError(f"invalid path in ZIP file: {name!r}")
    if any(part in ("", ".", "..") for part in name.rstrip("/").split("/")):
        raise UnsafeInputError(f"invalid path in ZIP file: {name!r}")
    if entry.flag_bits & 0x1:
        raise UnsafeInputError(f"encrypted entry in ZIP file: {name!r}")
    if stat.S_ISLNK(entry.external_attr >> 16):
        raise UnsafeInputError(f"symbolic link in ZIP file: {name!r}")
    if entry.compress_type not in ALLOWED_COMPRESSION_METHODS:
        raise UnsafeInputError(f"unsupported compression method in ZIP file: {name!r}")
    # zipfile never decompresses more than the size an entry declares and checks the CRC at
    # the end, so the declared size is binding.
    if (
        entry.file_size > COMPRESSION_RATIO_MIN_SIZE
        and entry.file_size > MAX_COMPRESSION_RATIO * max(entry.compress_size, 1)
    ):
        raise UnsafeInputError(
            f"compression ratio of {name!r} is over {MAX_COMPRESSION_RATIO}:1 (possible ZIP bomb)"
        )
