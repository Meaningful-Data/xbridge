"""Custom exception types for the xbridge package."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional


class SchemaRefValueError(ValueError):
    """Raised when schemaRef validation fails in an XBRL instance."""

    def __init__(self, error_message: str, offending_value: Optional[Any] = None) -> None:
        super().__init__(error_message)
        self.offending_value = offending_value


class DecimalValueError(ValueError):
    """Raised when decimals metadata contains unsupported values."""

    def __init__(self, error_message: str, offending_value: Optional[Any] = None) -> None:
        super().__init__(error_message)
        self.offending_value = offending_value


class FilingIndicatorValueError(ValueError):
    """Raised when filing indicator validation fails."""

    def __init__(self, error_message: str, offending_value: Optional[Any] = None) -> None:
        super().__init__(error_message)
        self.offending_value = offending_value


class UnsupportedInstanceFormatError(ValueError):
    """Raised when an XML instance is neither xbrli:xbrl nor a recognised envelope."""

    def __init__(self, error_message: str, offending_value: Optional[Any] = None) -> None:
        super().__init__(error_message)
        self.offending_value = offending_value


class ValidationError(ValueError):
    """Raised when the validate-convert-validate pipeline encounters errors.

    Attributes:
        results: The validation results dictionary keyed by scope
            (``"XBRL"``, ``"EBA"``), each containing ``"errors"`` and
            ``"warnings"`` sub-dicts.
        path: When set, the conversion succeeded but *post*-conversion
            validation found errors.  The value is the path to the
            generated CSV ZIP archive.  ``None`` means the error was
            raised during *pre*-conversion validation.
    """

    def __init__(
        self,
        results: dict[str, Any],
        path: Optional[Path] = None,
    ) -> None:
        error_count = sum(
            len(v) for section in results.values() for v in section.get("errors", {}).values()
        )
        phase = "Post-conversion" if path is not None else "Pre-conversion"
        super().__init__(f"{phase} validation failed with {error_count} error(s)")
        self.results = results
        self.path = path


class XbridgeWarning(Warning):
    """Base warning for the xbridge library."""


class IdentifierPrefixWarning(XbridgeWarning):
    """Unknown identifier prefix; defaulting to 'rs'."""


class FilingIndicatorWarning(XbridgeWarning):
    """Facts orphaned by filing indicators; some are excluded."""


class FactReconciliationError(ValueError):
    """Raised under strict validation when source facts are lost during conversion.

    This covers facts that were detected but match no table ("unmatched") and
    top-level elements that were never recognised as facts at all
    ("unrecognized"). See :class:`xbridge.converter.FactReconciliation`.
    """

    def __init__(self, error_message: str, offending_value: Optional[Any] = None) -> None:
        super().__init__(error_message)
        self.offending_value = offending_value


class FactReconciliationWarning(XbridgeWarning):
    """Some source facts were not converted; the output may be incomplete."""


class MultipleBaseCurrenciesError(ValueError):
    """Raised when an instance pins the ``baseCurrency`` parameter to more than one currency.

    The base currency is the currency of the facts whose datapoint takes its
    unit from the ``baseCurrency`` parameter in the taxonomy JSON.  An instance
    that reports such facts in two or more currencies cannot be expressed as a
    single XBRL-CSV report and is therefore rejected instead of converted with
    an arbitrary currency.

    Attributes:
        currencies: The conflicting unit measures, sorted (e.g.
            ``["iso4217:AED", "iso4217:EUR"]``).
    """

    def __init__(self, error_message: str, currencies: Optional[list[str]] = None) -> None:
        super().__init__(error_message)
        self.currencies = currencies or []


class UnsafeInputError(ValueError):
    """Raised when an input file could harm the reader, such as a ZIP bomb.

    Nothing in the file is read past the point where the problem is found.
    """


class AttachmentError(ValueError):
    """Raised when the files to attach to an xBRL-CSV package are not valid.

    The message lists every problem found: a path that does not exist or is not a regular
    file, an extension other than ``.pdf``, ``.xlsx``, ``.csv`` or ``.zip``, a duplicate file
    name, or a ``.zip`` that breaks the EBA Filing Rules.  It is raised before anything is
    written, so no package is left behind.

    Attributes:
        problems: One message per problem found.
    """

    def __init__(self, problems: list[str]) -> None:
        super().__init__("Invalid attachments: " + "; ".join(problems))
        self.problems = problems
