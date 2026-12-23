"""Rules of the ``attachments`` folder of an xBRL-CSV report package.

EBA Filing Rules v5.10 (Examples > xBRL-CSV reports > 3. attachments folder): only ``.pdf``,
``.xlsx``, ``.csv`` and ``.zip`` files, no sub-folders; a ``.zip`` attachment must hold only
``.pdf``, ``.xlsx`` or ``.csv`` files, must not be encrypted and must not hold other ZIPs.

The checks are shared by the CSV-007 validation rule and by the converter, which rejects
invalid attachments before writing anything.  Attached ZIPs are untrusted: only their central
directory is read, inner entries are never decompressed.
"""

from __future__ import annotations

import struct
import zipfile
import zlib
from pathlib import Path
from typing import IO, Iterable, List, Optional, Tuple, Union
from zipfile import BadZipFile, ZipFile

from xbridge._input_safety import MAX_ZIP_ENTRIES
from xbridge.exceptions import AttachmentError, UnsafeInputError

ATTACHMENTS_FOLDER = "attachments"
ATTACHMENTS_PREFIX = ATTACHMENTS_FOLDER + "/"
ATTACHMENT_EXTENSIONS = (".pdf", ".xlsx", ".csv", ".zip")
INNER_ZIP_EXTENSIONS = (".pdf", ".xlsx", ".csv")
MAX_LISTED_ENTRIES = 10
# zipfile builds one ZipInfo per central directory record, so an attached ZIP gets the same
# entry cap as the package itself, plus a bound on the directory size (zipfile reads records
# until the declared size is consumed, whatever the declared entry count).
MAX_INNER_DIRECTORY_SIZE = MAX_ZIP_ENTRIES * 512

# Failures that an untrusted attachment can provoke while it is parsed (invalid UTF-8 names and
# unsafe entries are ValueErrors).
INSPECTION_ERRORS = (
    BadZipFile,
    zlib.error,
    UnsafeInputError,
    ValueError,
    NotImplementedError,
    OSError,
    EOFError,
    struct.error,
)


def is_allowed_attachment_name(name: str) -> bool:
    """True when the file name has one of the extensions allowed in ``attachments/``."""
    return name.lower().endswith(ATTACHMENT_EXTENSIONS)


def is_zip_name(name: str) -> bool:
    """True when the file name is that of a ZIP attachment."""
    return name.lower().endswith(".zip")


def _directory_size_and_count(fileobj: IO[bytes]) -> Optional[Tuple[int, int]]:
    """Return (central directory size, entry count) of a ZIP read from a seekable stream.

    This uses the private ``zipfile._EndRecData`` on purpose: it is the very function
    ``ZipFile.__init__`` uses, so the values are exactly the ones ``ZipFile`` will read
    (Zip64 records and locators included), on every supported CPython.  A hand-written parser
    could disagree with it and let a crafted trailer bypass the cap.  It reads only the end
    records, so nothing is allocated per entry.

    The private names are resolved here, not at import time, so that a Python version that
    renames them only disables the inspection of attached ZIPs (None is returned and the caller
    reports it) instead of breaking the import of the package.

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


def _offending_inner_entries(zf: ZipFile) -> List[str]:
    """Names of inner entries that are not allowed in an attached ZIP.

    Only the central directory is read; inner entries are never decompressed.
    """
    bad: List[str] = []
    for info in zf.infolist():
        if info.filename.endswith("/"):
            continue
        if info.flag_bits & 0x1 or not info.filename.lower().endswith(INNER_ZIP_EXTENSIONS):
            bad.append(info.filename)
    return bad


def inspect_attached_zip(stream: IO[bytes], label: str) -> Optional[str]:
    """Check a ZIP attachment against rule (e) of the EBA Filing Rules.

    :param stream: the attachment, as a seekable binary file object.
    :param label: how the problem message names the attachment.
    :return: a message describing the problem, or None when the attachment is fine.
    """
    try:
        result = _directory_size_and_count(stream)
        if result is None:
            return f"{label} cannot be inspected safely on this Python version"
        size, count = result
        if count > MAX_ZIP_ENTRIES or size > MAX_INNER_DIRECTORY_SIZE:
            reason = (
                f"has too many entries (more than {MAX_ZIP_ENTRIES})"
                if count > MAX_ZIP_ENTRIES
                else "has a central directory that is too large"
            )
            return f"{label} {reason} to be inspected"
        with ZipFile(stream) as inner:
            # The declared count can lie: zipfile reads records until the declared size is used.
            if len(inner.infolist()) > MAX_ZIP_ENTRIES:
                return f"{label} has too many entries (more than {MAX_ZIP_ENTRIES}) to be inspected"
            bad = _offending_inner_entries(inner)
    # The attachment is untrusted: any parse failure becomes a problem, not an exception.
    except INSPECTION_ERRORS as exc:
        return unreadable_attachment_message(label, exc)
    if bad:
        listed = ", ".join(bad[:MAX_LISTED_ENTRIES])
        more = "" if len(bad) <= MAX_LISTED_ENTRIES else ", ..."
        return (
            f"{label} contains {len(bad)} entries that are encrypted or are not "
            f".pdf, .xlsx or .csv files: {listed}{more}"
        )
    return None


def unreadable_attachment_message(label: str, exc: BaseException) -> str:
    """Message for an attachment whose ZIP structure could not be parsed."""
    return f"{label} cannot be inspected as a ZIP file: {exc}"


def validate_attachments(
    attachments: Iterable[Union[str, Path]],
    existing_names: Iterable[str] = (),
) -> List[Tuple[Path, str]]:
    """Check the files to attach to a package before anything is written.

    :param attachments: paths of the files to attach.
    :param existing_names: names of the files already in the ``attachments`` folder of the
        package, which the new files must not clash with (compared case-insensitively).
    :return: (path, name in the ``attachments`` folder) for each file, in the given order.
    :raises AttachmentError: with every problem found.
    """
    problems: List[str] = []
    accepted: List[Tuple[Path, str]] = []
    taken = {name.lower() for name in existing_names}
    for raw in attachments:
        path = Path(raw)
        name = path.name
        if not path.is_file():
            problems.append(f"{path} does not exist or is not a regular file")
            continue
        if not is_allowed_attachment_name(name):
            problems.append(f"{path} is not a .pdf, .xlsx, .csv or .zip file")
            continue
        if name.lower() in taken:
            problems.append(f"{path} has the same file name as another attachment: {name}")
            continue
        taken.add(name.lower())
        accepted.append((path, name))
        # Every file is opened here, so an unreadable one is rejected before anything is written.
        try:
            with open(path, "rb") as stream:
                problem = inspect_attached_zip(stream, str(path)) if is_zip_name(name) else None
        except OSError as exc:
            problem = f"{path} cannot be read: {exc}"
        if problem is not None:
            problems.append(problem)
    if problems:
        raise AttachmentError(problems)
    return accepted
