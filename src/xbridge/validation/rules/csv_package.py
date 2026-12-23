"""CSV-001..CSV-005, CSV-007: Report package structure checks."""

from __future__ import annotations

import json
from typing import List, Optional, Set
from zipfile import BadZipFile, ZipFile

from xbridge._attachments import (
    ATTACHMENTS_PREFIX,
    INSPECTION_ERRORS,
    inspect_attached_zip,
    is_allowed_attachment_name,
    is_zip_name,
    unreadable_attachment_message,
)
from xbridge._input_safety import read_zip_entry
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
        if logical.startswith(ATTACHMENTS_PREFIX):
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
                problem = inspect_attached_zip(stream, logical)
    except INSPECTION_ERRORS as exc:
        problem = unreadable_attachment_message(logical, exc)
    if problem is not None:
        ctx.add_finding(location=entry, context={"detail": problem})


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
        if not logical.startswith(ATTACHMENTS_PREFIX):
            continue
        rest = logical[len(ATTACHMENTS_PREFIX) :]
        if not rest:
            continue
        parts = rest.split("/")
        if len(parts) > 1:
            folder = f"{ATTACHMENTS_PREFIX}{parts[0]}/"
            if folder not in reported_folders:
                reported_folders.add(folder)
                ctx.add_finding(
                    location=entry,
                    context={"detail": f"sub-folders are not permitted: {folder}"},
                )
            continue
        if not is_allowed_attachment_name(rest):
            ctx.add_finding(
                location=entry,
                context={
                    "detail": f"{logical} is not a .pdf, .xlsx, .csv or .zip file",
                },
            )
        elif is_zip_name(rest):
            _check_attached_zip(ctx, index, logical)
