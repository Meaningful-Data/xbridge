"""CSV-001..CSV-005, CSV-007: Report package structure checks."""

from __future__ import annotations

import json
import struct
import zipfile
import zlib
from typing import IO, List, Optional, Set, Tuple
from zipfile import BadZipFile, ZipFile

from xbridge._input_safety import MAX_ZIP_ENTRIES, read_zip_entry
from xbridge.exceptions import UnsafeInputError
from xbridge.validation._context import ValidationContext
from xbridge.validation._registry import rule_impl
from xbridge.validation.rules._helpers import read_report_text
from xbridge.validation.rules.csv_filing_indicators import _FILING_INDICATORS_CSV
from xbridge.validation.rules.csv_metadata import _REPORT_JSON, _parse_report_json
from xbridge.validation.rules.csv_parameters import _PARAMETERS_CSV

_REPORT_PACKAGE_JSON = "META-INF/reportPackage.json"
_REPORT_METADATA = (_REPORT_JSON, _PARAMETERS_CSV, _FILING_INDICATORS_CSV)
_EXPECTED_DOC_TYPE = "https://xbrl.org/report-package/2023"

_NAMELIST_SENTINEL = "_zip_namelist_checked"

_ATTACHMENTS_PREFIX = "attachments/"
_ATTACHMENT_EXTENSIONS = (".pdf", ".xlsx", ".csv", ".zip")
_INNER_ZIP_EXTENSIONS = (".pdf", ".xlsx", ".csv")
_MAX_LISTED_ENTRIES = 10
# zipfile builds one ZipInfo per central directory record, so an attached ZIP gets the same
# entry cap as the package itself, plus a bound on the directory size (zipfile reads records
# until the declared size is consumed, whatever the declared entry count).
_MAX_INNER_DIRECTORY_SIZE = MAX_ZIP_ENTRIES * 512


def _directory_size_and_count(fileobj: IO[bytes]) -> Optional[Tuple[int, int]]:
    """Return (central directory size, entry count) of a ZIP read from a seekable stream.

    This uses the private ``zipfile._EndRecData`` on purpose: it is the very function
    ``ZipFile.__init__`` uses, so the values are exactly the ones ``ZipFile`` will read
    (Zip64 records and locators included), on every supported CPython.  A hand-written parser
    could disagree with it and let a crafted trailer bypass the cap.  It reads only the end
    records, so nothing is allocated per entry.

    The private names are resolved here, not at import time, so that a Python version that
    renames them only disables the inspection of attached ZIPs (None is returned and the caller
    reports it) instead of breaking the import of every validation rule.

    Raises BadZipFile when there is no end record; other errors on crafted input (OSError,
    struct.error) are handled by the caller.
    """
    end_rec_data = getattr(zipfile, "_EndRecData", None)
    size_index = getattr(zipfile, "_ECD_SIZE", None)
    entries_index = getattr(zipfile, "_ECD_ENTRIES_TOTAL", None)
    if end_rec_data is None or size_index is None or entries_index is None:
        return None
    endrec = end_rec_data(fileobj)
    if endrec is None:
        raise BadZipFile("end of central directory record not found")
    return int(endrec[size_index]), int(endrec[entries_index])


def _open_zip(ctx: ValidationContext) -> Optional[ZipFile]:
    """Try to open the file as a ZIP.  Returns None for invalid ZIPs."""
    try:
        return ZipFile(ctx.file_path)
    except BadZipFile:
        return None


def _get_namelist(ctx: ValidationContext) -> Optional[List[str]]:
    """Return the ZIP namelist, cached in shared_cache.  None for bad ZIPs."""
    if _NAMELIST_SENTINEL in ctx.shared_cache:
        return ctx.shared_cache.get("zip_namelist")
    try:
        with ZipFile(ctx.file_path) as zf:
            result = zf.namelist()
    except BadZipFile:
        ctx.shared_cache[_NAMELIST_SENTINEL] = True
        ctx.shared_cache["zip_namelist"] = None
        return None
    ctx.shared_cache[_NAMELIST_SENTINEL] = True
    ctx.shared_cache["zip_namelist"] = result
    return result


# ── CSV-001 ──────────────────────────────────────────────────────────


@rule_impl("CSV-001")
def check_valid_zip(ctx: ValidationContext) -> None:
    """The report package MUST be a valid ZIP archive."""
    try:
        with ZipFile(ctx.file_path):
            pass
    except BadZipFile as exc:
        ctx.add_finding(
            location=ctx.file_path.name,
            context={"detail": str(exc)},
        )


# ── CSV-002 ──────────────────────────────────────────────────────────


@rule_impl("CSV-002")
def check_report_package_json_exists(ctx: ValidationContext) -> None:
    """The ZIP MUST contain META-INF/reportPackage.json."""
    entries = _get_namelist(ctx)
    if entries is None:
        return  # CSV-001 handles bad ZIPs
    if ctx.resolve_zip_entry(_REPORT_PACKAGE_JSON) not in entries:
        ctx.add_finding(
            location=ctx.file_path.name,
            context={"detail": "META-INF/reportPackage.json not found in ZIP"},
        )


# ── CSV-003 ──────────────────────────────────────────────────────────


@rule_impl("CSV-003")
def check_report_package_document_type(ctx: ValidationContext) -> None:
    """reportPackage.json documentType MUST be the XBRL report-package URL."""
    entries = _get_namelist(ctx)
    if entries is None:
        return
    resolved = ctx.resolve_zip_entry(_REPORT_PACKAGE_JSON)
    if resolved not in entries:
        return  # CSV-002 handles missing file

    with ZipFile(ctx.file_path) as zf:
        raw = read_zip_entry(zf, resolved)

    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        ctx.add_finding(
            location=_REPORT_PACKAGE_JSON,
            context={"detail": f"invalid JSON: {exc}"},
        )
        return

    doc_info = data.get("documentInfo")
    doc_type = doc_info.get("documentType") if isinstance(doc_info, dict) else None
    if doc_type != _EXPECTED_DOC_TYPE:
        ctx.add_finding(
            location=_REPORT_PACKAGE_JSON,
            context={
                "detail": f"found {doc_type!r}, expected {_EXPECTED_DOC_TYPE!r}",
            },
        )


# ── CSV-004 ──────────────────────────────────────────────────────────


@rule_impl("CSV-004")
def check_report_json_exists(ctx: ValidationContext) -> None:
    """The ZIP MUST contain exactly one reports/report.json."""
    entries = _get_namelist(ctx)
    if entries is None:
        return

    resolved = ctx.resolve_zip_entry(_REPORT_JSON)
    matches = [e for e in entries if e == resolved]
    if len(matches) == 0:
        ctx.add_finding(
            location=ctx.file_path.name,
            context={"detail": "reports/report.json not found in ZIP"},
        )
    elif len(matches) > 1:
        ctx.add_finding(
            location=ctx.file_path.name,
            context={
                "detail": f"found {len(matches)} reports/report.json entries",
            },
        )


# ── CSV-005 ──────────────────────────────────────────────────────────


def _declared_table_files(ctx: ValidationContext) -> Set[str]:
    """Read report.json and return the set of declared table file paths (logical)."""
    data = _parse_report_json(ctx)
    if data is None:
        return set()
    tables = data.get("tables", {})
    if not isinstance(tables, dict):
        return set()
    paths: Set[str] = set()
    for table in tables.values():
        url = table.get("url") if isinstance(table, dict) else None
        if url:
            paths.add(f"reports/{url}")
    return paths


@rule_impl("CSV-005")
def check_no_extraneous_files(ctx: ValidationContext) -> None:
    """The ZIP MUST NOT contain files outside the report package structure."""
    entries = _get_namelist(ctx)
    if entries is None:
        return
    table_files = _declared_table_files(ctx)
    unreadable_report = (
        ctx.resolve_zip_entry(_REPORT_JSON) in entries
        and read_report_text(ctx, _REPORT_JSON) is None
    )

    # Allowed paths are logical (without root folder prefix).
    allowed: Set[str] = {_REPORT_PACKAGE_JSON, *_REPORT_METADATA} | table_files

    # Tables may also be declared implicitly via the taxonomy module (extends).
    if ctx.module is not None:
        for table in ctx.module.tables:
            if table.url:
                allowed.add(f"reports/{table.url}")

    prefix = ctx.zip_root_prefix
    for entry in entries:
        # Skip directory entries (trailing slash)
        if entry.endswith("/"):
            continue
        # Strip root folder prefix for comparison against logical paths.
        logical = entry[len(prefix) :] if prefix and entry.startswith(prefix) else entry
        # Attachments (EBA Filing Rules v5.10) are not part of the report; see CSV-007.
        if logical.startswith(_ATTACHMENTS_PREFIX):
            continue
        # Without readable metadata we cannot tell which tables the report declares.
        if unreadable_report and logical.startswith("reports/") and logical.endswith(".csv"):
            continue
        if logical not in allowed:
            ctx.add_finding(
                location=entry,
                context={"detail": f"extraneous file: {entry}"},
            )


# ── CSV-007 ──────────────────────────────────────────────────────────


def _offending_inner_entries(zf: ZipFile) -> List[str]:
    """Names of inner entries that are not allowed in an attached ZIP.

    Only the central directory is read; inner entries are never decompressed.
    """
    bad: List[str] = []
    for info in zf.infolist():
        if info.filename.endswith("/"):
            continue
        if info.flag_bits & 0x1 or not info.filename.lower().endswith(_INNER_ZIP_EXTENSIONS):
            bad.append(info.filename)
    return bad


def _check_attached_zip(ctx: ValidationContext, index: int, logical: str) -> None:
    """Report a finding when an attached ZIP breaks rule (e) of the EBA Filing Rules.

    ``index`` is the position of the attachment in the outer ZIP, so that duplicate entry
    names are each inspected.
    """
    entry = logical
    try:
        with ZipFile(ctx.file_path) as outer:
            # ``index`` comes from the namelist of this same archive, so it is in range.
            info = outer.infolist()[index]
            entry = info.filename
            # The attachment is streamed, never loaded whole: the outer archive was already
            # checked by check_zip, and the stream stops at the declared size (CRC checked).
            with outer.open(info) as stream:
                result = _directory_size_and_count(stream)
                if result is None:
                    ctx.add_finding(
                        location=entry,
                        context={
                            "detail": f"{logical} cannot be inspected safely on this Python version"
                        },
                    )
                    return
                size, count = result
                if count > MAX_ZIP_ENTRIES or size > _MAX_INNER_DIRECTORY_SIZE:
                    reason = (
                        f"has too many entries (more than {MAX_ZIP_ENTRIES})"
                        if count > MAX_ZIP_ENTRIES
                        else "has a central directory that is too large"
                    )
                    ctx.add_finding(
                        location=entry,
                        context={"detail": f"{logical} {reason} to be inspected"},
                    )
                    return
                with ZipFile(stream) as inner:
                    # The declared count can lie: zipfile reads records until the declared size is
                    # used.
                    if len(inner.infolist()) > MAX_ZIP_ENTRIES:
                        ctx.add_finding(
                            location=entry,
                            context={
                                "detail": (
                                    f"{logical} has too many entries (more than {MAX_ZIP_ENTRIES}) "
                                    "to be inspected"
                                )
                            },
                        )
                        return
                    bad = _offending_inner_entries(inner)
    # The attachment is untrusted: any parse failure (bad structure, invalid UTF-8 names, unsafe
    # entry; UnicodeDecodeError and UnsafeInputError are ValueErrors) becomes a finding.
    except (
        BadZipFile,
        zlib.error,
        UnsafeInputError,
        ValueError,
        NotImplementedError,
        OSError,
        EOFError,
        struct.error,
    ) as exc:
        ctx.add_finding(
            location=entry,
            context={"detail": f"{logical} cannot be inspected as a ZIP file: {exc}"},
        )
        return
    if bad:
        listed = ", ".join(bad[:_MAX_LISTED_ENTRIES])
        more = "" if len(bad) <= _MAX_LISTED_ENTRIES else ", ..."
        ctx.add_finding(
            location=entry,
            context={
                "detail": (
                    f"{logical} contains {len(bad)} entries that are encrypted or are not "
                    f".pdf, .xlsx or .csv files: {listed}{more}"
                )
            },
        )


@rule_impl("CSV-007")
def check_attachments_folder(ctx: ValidationContext) -> None:
    """Files in the attachments folder MUST be .pdf, .xlsx, .csv or valid .zip files."""
    entries = _get_namelist(ctx)
    if entries is None:
        return
    prefix = ctx.zip_root_prefix
    reported_folders: Set[str] = set()
    for index, entry in enumerate(entries):
        logical = entry[len(prefix) :] if prefix and entry.startswith(prefix) else entry
        if not logical.startswith(_ATTACHMENTS_PREFIX):
            continue
        rest = logical[len(_ATTACHMENTS_PREFIX) :]
        if not rest:
            continue
        parts = rest.split("/")
        if len(parts) > 1:
            folder = f"{_ATTACHMENTS_PREFIX}{parts[0]}/"
            if folder not in reported_folders:
                reported_folders.add(folder)
                ctx.add_finding(
                    location=entry,
                    context={"detail": f"sub-folders are not permitted: {folder}"},
                )
            continue
        lower = rest.lower()
        if not lower.endswith(_ATTACHMENT_EXTENSIONS):
            ctx.add_finding(
                location=entry,
                context={
                    "detail": f"{logical} is not a .pdf, .xlsx, .csv or .zip file",
                },
            )
        elif lower.endswith(".zip"):
            _check_attached_zip(ctx, index, logical)
