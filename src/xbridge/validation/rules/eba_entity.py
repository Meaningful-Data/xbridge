"""EBA-ENTITY-001, EBA-ENTITY-002, EBA-ENTITY-003: Entity identifier checks.

EBA-ENTITY-001 and -002 are shared rules (XML + CSV); EBA-ENTITY-003 is XML only.
They implement EBA Filing Rules v5.9, section 3.6 (Reporting subject).

XML side reads the ``xbrli:identifier`` element from the first context.
CSV side reads the ``entityID`` parameter from ``parameters.csv``
(format: ``prefix:value``, e.g. ``lei:529900T8BM49AURSDO55``).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Optional, Tuple

from lxml import etree

from xbridge.validation._context import ValidationContext
from xbridge.validation._registry import rule_impl
from xbridge.validation.rules.csv_parameters import _parse_parameters

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_XBRLI_NS = "http://www.xbrl.org/2003/instance"
_XBRLI_CONTEXT = f"{{{_XBRLI_NS}}}context"
_XBRLI_ENTITY = f"{{{_XBRLI_NS}}}entity"
_XBRLI_IDENTIFIER = f"{{{_XBRLI_NS}}}identifier"

_LEI_SCHEME = "http://standards.iso.org/iso/17442"
# Historic error still accepted by the EBA (incorrectLeiScheme, missing "s").
_LEGACY_LEI_SCHEME = "http://standard.iso.org/iso/17442"
_RS_SCHEME = "https://eurofiling.info/eu/rs"

_LEI_SCHEMES = frozenset({_LEI_SCHEME, _LEGACY_LEI_SCHEME})

_ACCEPTED_SCHEMES = frozenset({_LEI_SCHEME, _LEGACY_LEI_SCHEME, _RS_SCHEME})

# CSV entityID prefix → full scheme URI.
_CSV_PREFIX_TO_SCHEME = {
    "lei": _LEI_SCHEME,
    "rs": _RS_SCHEME,
}

_PARAMETERS_CSV = "reports/parameters.csv"

# LEI base: exactly 20 alphanumeric characters.
_LEI_BASE_RE = re.compile(r"^[A-Z0-9]{20}$")

# Modules with _con/_ind as a name segment (corep_con, finrep9_ind_gaap, ...)
# keep the pre-2022-12-31 convention (bare LEI, no dot qualifier).
_CON_IND_MODULE_RE = re.compile(r"(^|_)(con|ind)(_|$)")

# From this reference date the dot qualifier is mandatory (non _con/_ind modules).
_DOT_QUALIFIER_FROM = date(2022, 12, 31)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _first_identifier(root: etree._Element) -> Optional[Tuple[str, str]]:
    """Return *(scheme, value)* from the first context, or ``None``."""
    ctx_elem = root.find(f".//{_XBRLI_CONTEXT}")
    if ctx_elem is None:
        return None
    entity = ctx_elem.find(_XBRLI_ENTITY)
    if entity is None:
        return None
    ident = entity.find(_XBRLI_IDENTIFIER)
    if ident is None:
        return None
    scheme = ident.get("scheme", "")
    value = (ident.text or "").strip()
    return (scheme, value)


def _parse_csv_entity(ctx: ValidationContext) -> Optional[Tuple[str, str]]:
    """Parse CSV ``entityID`` into *(scheme_uri, value)*.

    Returns ``None`` when ``entityID`` is missing or empty (CSV-022 handles).
    Returns ``("", raw_value)`` when no colon prefix is found.
    """
    params = _parse_parameters(ctx)
    if params is None:
        return None
    raw = params.get("entityID", "").strip()
    if not raw:
        return None
    colon = raw.find(":")
    if colon < 1:
        # No valid prefix — return empty scheme so EBA-ENTITY-001 flags it.
        return ("", raw)
    prefix = raw[:colon]
    value = raw[colon + 1 :]
    scheme = _CSV_PREFIX_TO_SCHEME.get(prefix, "")
    if not scheme:
        # Unknown prefix — return it as-is for the error message.
        return (prefix, value)
    return (scheme, value)


# ---------------------------------------------------------------------------
# EBA-ENTITY-001  Accepted identifier schemes
# ---------------------------------------------------------------------------


@rule_impl("EBA-ENTITY-001", format="xml")
def check_entity_scheme_xml(ctx: ValidationContext) -> None:
    """The entity identifier @scheme MUST be an accepted scheme."""
    root = ctx.xml_root
    if root is None:
        return
    pair = _first_identifier(root)
    if pair is None:
        return
    scheme, _value = pair
    if scheme not in _ACCEPTED_SCHEMES:
        ctx.add_finding(
            location="entity:identifier",
            context={
                "detail": (
                    f"Scheme '{scheme}' is not accepted. "
                    f"Expected '{_LEI_SCHEME}' (LEI) "
                    f"or '{_RS_SCHEME}' (qualified). "
                    f"The legacy '{_LEGACY_LEI_SCHEME}' is still tolerated."
                )
            },
        )


# ---------------------------------------------------------------------------
# EBA-ENTITY-002  Identifier value conventions
# ---------------------------------------------------------------------------


def _is_lowercase_free(value: str) -> bool:
    return value == value.upper()


def _requires_dot_qualifier(ctx: ValidationContext, reference_date: Optional[str]) -> bool:
    """True when the dot qualifier is mandatory (section 3.6).

    Needs a resolvable module and a parseable reference date; otherwise the check is skipped.
    A ``_con`` / ``_ind`` module-name segment exempts the module.
    """
    module = ctx.module
    code = getattr(module, "code", None)
    if not code or not reference_date:
        return False
    try:
        ref = date.fromisoformat(reference_date.strip()[:10])
    except ValueError:
        return False
    if ref < _DOT_QUALIFIER_FROM:
        return False
    return _CON_IND_MODULE_RE.search(code.lower()) is None


def _check_identifier_value(
    ctx: ValidationContext,
    scheme: str,
    value: str,
    reference_date: Optional[str],
    location: str,
) -> None:
    """Check the reporting subject conventions of EBA Filing Rules v5.9, section 3.6.

    One finding per violated requirement. An empty value is flagged for any scheme; the
    other checks skip unknown schemes (left to EBA-ENTITY-001).
    """

    def fail(detail: str) -> None:
        ctx.add_finding(location=location, context={"detail": detail})

    if not value:
        fail("Entity identifier value is empty.")
        return

    if scheme not in _ACCEPTED_SCHEMES:
        return

    # Uppercase. Reported once; the LEI format check below runs on the uppercased value so a
    # lowercase LEI gets the uppercase message and not also an "invalid LEI" one.
    if not _is_lowercase_free(value):
        fail(f"Reporting subject '{value}' must be written in uppercase.")

    upper = value.upper()
    has_dot = "." in upper

    if scheme in _LEI_SCHEMES:
        base = upper.split(".", 1)[0]
        if not _LEI_BASE_RE.match(base):
            fail(
                f"LEI base '{base}' is not valid — "
                f"expected exactly 20 alphanumeric characters (A-Z, 0-9)."
            )
            return
        if has_dot:
            fail(
                f"Reporting subject '{value}' has a suffix, which requires the scheme "
                f"'{_RS_SCHEME}' (the LEI scheme is only for a bare LEI)."
            )
            return
    elif _LEI_BASE_RE.match(upper):
        if _requires_dot_qualifier(ctx, reference_date):
            # The suffix is mandatory here, so switching to the LEI scheme would not help.
            fail(
                f"Reporting subject '{value}' is a bare LEI, but from reference date "
                f"{_DOT_QUALIFIER_FROM.isoformat()} modules without _con/_ind need a dot "
                f"qualifier: keep the scheme '{_RS_SCHEME}' and add the suffix of the report "
                f"(e.g. '{upper}.IND' or '{upper}.CON')."
            )
        else:
            fail(
                f"Reporting subject '{value}' is a bare LEI under the scheme '{_RS_SCHEME}': "
                f"use the scheme '{_LEI_SCHEME}', or keep '{_RS_SCHEME}' and add the suffix "
                f"of the report (e.g. '{upper}.CRDLIQSUBGRP')."
            )
        return

    if not has_dot and _requires_dot_qualifier(ctx, reference_date):
        fail(
            f"Reporting subject '{value}' has no dot ('.') qualifier, which is mandatory "
            f"from reference date {_DOT_QUALIFIER_FROM.isoformat()} for modules without "
            f"_con/_ind in their name."
        )


@rule_impl("EBA-ENTITY-002", format="xml")
def check_entity_value_xml(ctx: ValidationContext) -> None:
    """The entity identifier value MUST follow reporting conventions."""
    root = ctx.xml_root
    if root is None:
        return
    pair = _first_identifier(root)
    if pair is None:
        return
    scheme, value = pair
    # The identifier is read from the first context of the document, the reference date from
    # the context of the first filing indicator (XmlInstance.period); they match in normal reports.
    reference_date = getattr(ctx.xml_instance, "period", None)
    _check_identifier_value(ctx, scheme, value, reference_date, "entity:identifier")


# ---------------------------------------------------------------------------
# EBA-ENTITY-003  Legacy LEI scheme
# ---------------------------------------------------------------------------


@rule_impl("EBA-ENTITY-003", format="xml")
def check_entity_legacy_lei_scheme_xml(ctx: ValidationContext) -> None:
    """The legacy LEI scheme (missing "s") SHOULD be replaced by the correct one."""
    root = ctx.xml_root
    if root is None:
        return
    pair = _first_identifier(root)
    if pair is None:
        return
    if pair[0] == _LEGACY_LEI_SCHEME:
        ctx.add_finding(
            location="entity:identifier",
            context={
                "detail": (
                    f"Scheme '{_LEGACY_LEI_SCHEME}' is accepted but incorrect; use '{_LEI_SCHEME}'."
                )
            },
        )


# ---------------------------------------------------------------------------
# CSV implementations
# ---------------------------------------------------------------------------


@rule_impl("EBA-ENTITY-001", format="csv")
def check_entity_scheme_csv(ctx: ValidationContext) -> None:
    """The entityID parameter scheme MUST be an accepted scheme (CSV)."""
    pair = _parse_csv_entity(ctx)
    if pair is None:
        return  # Missing or empty entityID — CSV-022 handles.
    scheme, _value = pair
    if scheme not in _ACCEPTED_SCHEMES:
        # Show the raw prefix for clarity.
        ctx.add_finding(
            location=_PARAMETERS_CSV,
            context={
                "detail": (
                    f"entityID scheme '{scheme}' is not accepted. "
                    f"Expected prefix 'lei' ({_LEI_SCHEME}) "
                    f"or 'rs' ({_RS_SCHEME})."
                )
            },
        )


@rule_impl("EBA-ENTITY-002", format="csv")
def check_entity_value_csv(ctx: ValidationContext) -> None:
    """The entityID parameter value MUST follow reporting conventions (CSV)."""
    pair = _parse_csv_entity(ctx)
    if pair is None:
        return  # Missing or empty entityID — CSV-022 handles.
    scheme, value = pair
    params = _parse_parameters(ctx) or {}
    reference_date = params.get("refPeriod", "").strip()
    _check_identifier_value(ctx, scheme, value, reference_date, _PARAMETERS_CSV)
