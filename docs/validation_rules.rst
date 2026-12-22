Validation Rules
################

This chapter enumerates all validation rules supported by xbridge. Each rule has
a unique identifier, a severity level, a human-readable description, and
attributes controlling when the rule is executed.

Rules are organized into three categories based on the input format:

- **XML Instance Rules** — apply when validating ``.xbrl`` / ``.xml`` files (or XML-in-ZIP).
- **CSV Report Package Rules** — apply when validating ``.zip`` files containing xBRL-CSV.
- **Submission Package Naming Rules** — apply to file names for both XML and CSV.

.. tip::

   Implementation status and message templates for each rule can be found in the
   rule registry at ``src/xbridge/validation/registry.json``.

Rule Attributes
===============

.. csv-table::
   :header: Attribute | Values | Meaning
   :widths: 15, 10, 75
   :delim: |

   **EBA**|Yes / No|When Yes, the rule only runs if the ``eba`` parameter is ``True``.
   **EBA ref**|Section|Cross-reference to the EBA Filing Rules v5.9 section that this rule implements.
   **Post-conv.**|Yes / No|*(CSV only)* When No, the rule is skipped if ``post_conversion`` is ``True``.

Rules with **EBA = No** are standard XBRL 2.1 or xBRL-CSV 1.0 structural
checks. Rules with **EBA = Yes** are requirements imposed by the EBA Filing
Rules (v5.9) that go beyond the base XBRL/xBRL-CSV specifications.

Input Format Detection
======================

The validation engine accepts ``.xbrl``, ``.xml``, and ``.zip`` files. For
``.zip`` files, the engine inspects the archive contents to determine the rule
set:

- If the ZIP contains ``reports/report.json`` (at any nesting level), it is
  treated as an **xBRL-CSV report package** and CSV rules apply.
- If the ZIP contains exactly one ``.xbrl``/``.xml`` file at the root level
  (and no ``reports/report.json``), it is treated as an **XML-in-ZIP** and XML
  rules apply. The inner file is extracted for validation.
- If the ZIP contains multiple ``.xbrl``/``.xml`` files at root level, or no
  recognized content, validation raises an error.


1. XML Instance Rules
=====================

Structural and compliance checks on xBRL-XML instances.

1.1 XML Well-formedness and Encoding
-------------------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 10, 10, 5, 8, 67
   :delim: |

   XML-001|ERROR|No|--|The file MUST be well-formed XML.
   XML-002|ERROR|Yes|1.4|The file MUST use UTF-8 encoding. *(encodingNotUtf8)*

1.2 Root Element
----------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 10, 10, 5, 8, 67
   :delim: |

   XML-003|ERROR|No|--|The root element MUST be ``xbrli:xbrl``.

1.3 Schema Reference (schemaRef)
--------------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 10, 10, 5, 8, 67
   :delim: |

   XML-010|ERROR|Yes|1.5|Exactly one ``link:schemaRef`` element MUST be present. *(multipleSchemaRefs)*
   XML-012|ERROR|Yes|1.5|The ``schemaRef`` MUST resolve to a known entry point URL. *(inappropriateSchemaRef)*

1.4 Filing Indicators
---------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 10, 10, 5, 8, 67
   :delim: |

   XML-020|ERROR|Yes|1.6|At least one ``find:fIndicators`` element MUST be present.
   XML-021|ERROR|Yes|1.6|At least one filing indicator (positive or negative) MUST exist.
   XML-024|ERROR|Yes|1.6|Filing indicator values MUST match the label resources in the taxonomy. *(invalidFilingIndicatorValue)*
   XML-025|ERROR|Yes|1.6|No duplicate filing indicators for the same reporting unit. *(duplicateFilingIndicator)*
   XML-026|ERROR|Yes|1.6|The context referenced by filing indicators MUST NOT contain ``xbrli:segment`` or ``xbrli:scenario``. *(invalidContextForFilingIndicator)*
   XML-027|ERROR|Yes|1.6|A filing indicator (positive or negative) MUST be present for each template of the module. *(missingFilingIndicators)*
   EBA-1.7.1|ERROR|Yes|1.7.1|Facts MUST belong to at least one template with a positive filing indicator. A fact also in a positively indicated template is allowed; facts matching no template are reported as well, since they are not in any reported template. *(reportedFactAssociatedWithNoPositiveFilingIndicator)*

1.5 Context Structure
---------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 10, 10, 5, 8, 67
   :delim: |

   XML-030|ERROR|Yes|2.10|All ``xbrli:period`` date elements MUST be ``xs:date`` (no dateTime, no timezone). *(periodWithTimeContent, periodWithTimezone)*
   XML-031|ERROR|Yes|2.13|All periods MUST be instants (not durations). *(nonInstantPeriodUsed)*
   XML-032|ERROR|Yes|2.13|All periods MUST refer to the same reference date. *(multiplePeriodsUsed)*
   XML-033|ERROR|Yes|2.9|All ``xbrli:identifier`` content and ``@scheme`` MUST be identical across contexts. *(multipleIdentifiers)*
   XML-034|ERROR|Yes|2.14|``xbrli:segment`` elements MUST NOT be used. *(segmentUsed)*
   XML-035|ERROR|Yes|2.15|``xbrli:scenario`` children MUST only be ``xbrldi:explicitMember`` and/or ``xbrldi:typedMember``. *(scenarioContainsNonDimensionContent)*

1.6 Fact Structure
------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 10, 10, 5, 8, 67
   :delim: |

   XML-040|ERROR|Yes|2.17, 2.18|The accuracy of numeric facts MUST be expressed with ``@decimals``: every numeric fact MUST have ``@decimals`` and MUST NOT use ``@precision``. *(precisionUsed, missingDecimalsAttribute)*
   XML-041|ERROR|No|--|The ``@decimals`` value MUST be a valid integer, "INF", or absent for non-numeric.
   XML-042|ERROR|Yes|2.19|``@xsi:nil`` MUST NOT be used on facts. *(nilUsed)*
   XML-043|ERROR|Yes|2.19|String-type facts MUST NOT be empty. *(emptyUsed)*

1.7 Unit Structure
------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 10, 10, 5, 8, 67
   :delim: |

   XML-050|ERROR|Yes|2.23|``xbrli:unit`` children MUST refer to the XBRL International Unit Type Registry (UTR). *(nonUtrUnit)*

1.8 Document-level Checks
--------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 10, 10, 5, 8, 67
   :delim: |

   XML-060|ERROR|Yes|2.1|``@xml:base`` MUST NOT appear anywhere in the document. *(xmlBaseUsed)*
   XML-061|ERROR|Yes|2.4|``link:linkbaseRef`` MUST NOT be used. *(linkbaseRefUsed)*
   XML-062|ERROR|Yes|2.11|``xbrli:forever`` MUST NOT be used. *(foreverUsed)*
   XML-063|ERROR|Yes|1.14|``@xsd:schemaLocation`` / ``@xsd:noNamespaceSchemaLocation`` MUST NOT be used. *(schemaLocationAttributeUsed)*
   XML-064|ERROR|Yes|1.15|``xi:include`` MUST NOT be used. *(xIncludeUsed)*
   XML-065|WARNING|Yes|1.13|The XML standalone declaration SHOULD NOT be used. *(standaloneDocumentDeclarationUsed)*
   XML-066|WARNING|Yes|2.7|Unused contexts SHOULD NOT be present. *(unusedContext)*
   XML-067|WARNING|Yes|2.7|Duplicate contexts SHOULD NOT be present. *(duplicateContext)*
   XML-068|WARNING|Yes|2.22|Unused units SHOULD NOT be present. *(unusedUnit)*
   XML-069|WARNING|Yes|2.21|Duplicate units SHOULD NOT be present. *(duplicateUnit)*

1.9 Taxonomy Conformance
-------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 10, 10, 5, 8, 67
   :delim: |

   XML-070|ERROR|No|--|All fact element names (concepts) MUST be defined in the taxonomy for the referenced entry point.
   XML-071|ERROR|No|--|All explicit dimension QNames used in contexts MUST be defined as dimensions in the taxonomy.
   XML-072|ERROR|No|--|All dimension member values MUST be valid members for their respective dimension as defined in the taxonomy.

1.10 Entity Identification
--------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 15, 10, 5, 8, 62
   :delim: |

   EBA-ENTITY-001|ERROR|Yes|2.8, 3.6|The entity identifier ``@scheme`` MUST be one of the accepted schemes (``http://standards.iso.org/iso/17442`` for LEI, ``https://eurofiling.info/eu/rs`` for qualified identifiers). The legacy LEI scheme ``http://standard.iso.org/iso/17442`` (missing "s") is still accepted, see EBA-ENTITY-003. *(inappropriateScheme)*
   EBA-ENTITY-002|ERROR|Yes|2.8, 3.6|The entity identifier value MUST follow the reporting subject conventions: written in uppercase; a bare 20-character LEI uses the LEI scheme and a value with a suffix (``.CON``, ``.IND``, ``.CRDLIQSUBGRP``, ``.MEMSTAAGG...``, ``.AUTALL``) uses the ``rs`` scheme; from reference date 2022-12-31, modules without ``_con``/``_ind`` in their name require the dot (``.``) qualifier (skipped when the module or reference date cannot be resolved). *(unacceptableIdentifier)*
   EBA-ENTITY-003|WARNING|Yes|3.6|The legacy LEI scheme ``http://standard.iso.org/iso/17442`` (missing "s") SHOULD be replaced by ``http://standards.iso.org/iso/17442``. *(incorrectLeiScheme)*

1.11 Decimals Accuracy
-----------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 12, 10, 5, 8, 65
   :delim: |

   EBA-DEC-001|ERROR|Yes|2.18|Monetary facts: ``@decimals`` MUST be >= -4 (from 01/04/2025; >= -6 for FP, ESG, Pillar3, REM_DBM modules).
   EBA-DEC-002|ERROR|Yes|2.18|Percentage facts: ``@decimals`` MUST be >= 4.
   EBA-DEC-003|ERROR|Yes|2.18|Integer facts: ``@decimals`` MUST be 0.
   EBA-DEC-004|WARNING|Yes|2.18|Decimals SHOULD be a realistic indication of accuracy (not excessively high).

1.12 Currency Rules
-------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 12, 10, 5, 8, 65
   :delim: |

   EBA-CUR-001|ERROR|Yes|3.1|All monetary facts without CCA dimension ``eba_CA:x1`` (or qAEA ``eba_qCA:qx2000``) MUST use a single "reporting currency". *(multipleReportingCurrencies)*
   EBA-CUR-002|ERROR|Yes|3.1|Facts with CCA ``eba_CA:x1`` (or qAEA ``eba_qCA:qx2000``) MUST be expressed in their currency of denomination. *(currencyOfDenomination)*
   EBA-CUR-003|ERROR|Yes|3.1|For facts with CCA ``eba_CA:x1`` (or qAEA ``eba_qCA:qx2000``) and a CUS or CUA dimension, the unit currency MUST be consistent with the dimension value: the same ISO currency, or for ``eba_CU:x1`` the reporting currency, if it is unique. *(inconsistentCurrencyUnitAndDimension)*
   EBA-CUR-004|ERROR|Yes|3.1|All facts whose datapoint takes its unit from the ``baseCurrency`` parameter (``"unit": "$baseCurrency"`` in the taxonomy JSON) MUST use a single reporting currency; currency breakdowns belong to the datapoints reporting their unit explicitly (``"unit": "$unit"``). *(multipleBaseCurrencies)*

1.13 Non-monetary Numeric Values
---------------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 13, 10, 5, 8, 64
   :delim: |

   EBA-UNIT-001|ERROR|Yes|3.2|Non-monetary numeric values MUST use the "pure" unit. *(pureUnitNotUsedForMonetaryValue)*
   EBA-UNIT-002|WARNING|Yes|3.2|Rates, percentages and ratios SHOULD use decimal notation (e.g. 0.0931 not 9.31). A warning is raised when the absolute value exceeds 50. *(useDecimalFractions)*

1.14 Additional Checks
-----------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 12, 10, 5, 8, 65
   :delim: |

   EBA-2.5|WARNING|Yes|2.5|XML comments are ignored; data SHOULD only appear in contexts, units, and facts. *(xmlCommentPresent)*
   EBA-2.16|ERROR|Yes|2.16|XBRL-XML reports MUST NOT contain duplicate facts: same concept, dimensions and unit (and ``xml:lang`` for string facts), whatever their value or ``@decimals``. *(duplicateFactXBRL-XML)*
   EBA-2.16.1|ERROR|Yes|2.16.1|No multi-unit fact sets; facts MUST NOT differ only by unit. *(factsDifferingOnlyByUnit)*
   EBA-2.24|ERROR|Yes|2.24|Monetary units MUST be basic ISO 4217 without scaling. *(nonBasicMonetaryUnit)*
   EBA-2.25|WARNING|Yes|2.25|Footnotes are ignored. ``link:footnoteLink`` SHOULD NOT be present. *(footnotePresent)*
   EBA-2.26|WARNING|Yes|2.26|An ``instance-generator`` processing instruction before the root element SHOULD provide ``id``, ``version`` and ``creationdate``. *(missingOrIncorrectSoftwareInformation)*

1.15 Guidance
-------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 15, 10, 5, 8, 62
   :delim: |

   EBA-GUIDE-001|WARNING|Yes|3.4|Unused namespace prefixes SHOULD NOT be declared. *(unusedNamespacePrefix)*
   EBA-GUIDE-002|WARNING|Yes|3.5|Namespace prefixes SHOULD mirror canonical prefixes. *(notRecommendedNamespacePrefix)*
   EBA-GUIDE-003|WARNING|Yes|3.7|Unused ``@id`` on facts SHOULD NOT be present. *(unusedFactId)*
   EBA-GUIDE-004|WARNING|Yes|3.8|String values SHOULD be as short as possible. *(excessiveStringLength)*
   EBA-GUIDE-005|WARNING|Yes|3.9|Namespace declarations SHOULD be on the document element only. *(unexpectedNamespaceDeclarations)*
   EBA-GUIDE-006|WARNING|Yes|3.10|Avoid multiple prefix declarations for the same namespace. *(multiplePrefixForNamespace)*
   EBA-GUIDE-007|WARNING|Yes|3.11|String facts and domain values SHOULD NOT start/end with whitespace. *(leadingOrTrailingSpacesInText)*

1.16 Module Applicability
--------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 12, 10, 5, 8, 65
   :delim: |

   EBA-DATE-001|ERROR|Yes|--|The instance reference date MUST fall within the module's applicability range ``[from, to]`` (inclusive). Skipped for modules without applicability dates.


2. CSV Report Package Rules
============================

Structural and compliance checks on xBRL-CSV report packages per the
xBRL-CSV 1.0 specification (REC 2021-10-13, errata 2023-04-19).

2.1 Report Package Structure
-----------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 8, 8, 5, 8, 8, 63
   :delim: |

   CSV-001|ERROR|No|--|No|The report package MUST be a valid ZIP archive.
   CSV-002|ERROR|No|--|No|The ZIP MUST contain ``META-INF/reportPackage.json``.
   CSV-003|ERROR|No|--|No|``reportPackage.json`` ``documentType`` MUST be ``"https://xbrl.org/report-package/2023"``.
   CSV-004|ERROR|No|--|No|The ZIP MUST contain exactly one ``reports/`` folder with exactly one ``report.json`` file.
   CSV-005|ERROR|No|--|No|The ZIP archive MUST NOT contain extraneous files (``.DS_Store``, ``Thumbs.db``, ``__MACOSX/``, etc.). Files under ``attachments/`` are left to CSV-007. If ``report.json`` fails CSV-040, the validator cannot check which CSV tables it declares and skips those files here.
   CSV-006|ERROR|No|--|No|The ZIP archive MUST contain a single top-level directory (STLD) as required by the XBRL Report Package 1.0 specification.
   CSV-007|ERROR|Yes|Examples › xBRL-CSV reports › 3. attachments folder|No|The optional ``attachments/`` folder (EBA Filing Rules v5.10) MUST only contain ``.pdf``, ``.xlsx``, ``.csv`` and ``.zip`` files, with no sub-folders. A ``.zip`` attachment is not processed as a report package, but MUST be a valid ZIP that only contains ``.pdf``, ``.xlsx`` or ``.csv`` files (no nested ``.zip``) and is not encrypted. Inner entries are checked from the ZIP directory, never decompressed; a ``.zip`` attachment with more than 10,000 entries or a central directory larger than 5,120,000 bytes is reported without being inspected. Files under ``attachments/`` are never taken for report tables, even inside an ``attachments/reports/`` folder.

2.2 Metadata File (report.json)
-------------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 8, 8, 5, 8, 8, 63
   :delim: |

   CSV-010|ERROR|No|--|No|``report.json`` MUST be valid JSON.
   CSV-011|ERROR|No|--|No|``documentInfo.documentType`` MUST be ``"https://xbrl.org/2021/xbrl-csv"``.
   CSV-012|ERROR|Yes|1.5|No|``documentInfo.extends`` MUST contain exactly one entry point URL. ``documentInfo.taxonomy`` MUST NOT be populated.
   CSV-013|ERROR|Yes|1.5|No|The ``extends`` URL MUST resolve to a published JSON entry point. *(inappropriateTaxonomyRef)*
   CSV-014|ERROR|No|--|No|JSON representation constraints MUST be met (no duplicate keys, correct types).
   CSV-015|ERROR|No|--|No|All namespace prefixes used in dimension values MUST be declared in ``documentInfo.namespaces``.
   CSV-016|ERROR|No|--|No|All URI aliases MUST resolve to valid absolute URIs.

2.3 Parameters File (parameters.csv)
-------------------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 8, 8, 5, 8, 8, 63
   :delim: |

   CSV-020|ERROR|Yes|--|No|``parameters.csv`` MUST exist in the ``reports/`` folder.
   CSV-021|ERROR|Yes|--|No|The header row MUST be ``name,value``.
   CSV-022|ERROR|Yes|--|No|``entityID`` parameter MUST be present and non-empty.
   CSV-023|ERROR|Yes|2.10|No|``refPeriod`` parameter MUST be present, valid ``xs:date``, and without timezone.
   CSV-024|ERROR|Yes|--|No|``baseCurrency`` parameter MUST be present if any fact references base currency.
   CSV-025|ERROR|Yes|--|No|Decimals parameters MUST be present for each type of metric in the package.
   CSV-026|ERROR|Yes|2.18|No|Decimals values MUST be valid integers or the special value ``#none`` (infinity). The xBRL-XML spelling ``INF`` is not valid in xBRL-CSV.
   CSV-027|ERROR|Yes|Examples › xBRL-CSV reports › b. parameters.csv|No|``parameters.csv`` MUST only contain parameters defined by the module (e.g. ``baseCurrency`` is not allowed for a module that never references ``$baseCurrency``).

2.4 Filing Indicators File (FilingIndicators.csv)
--------------------------------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 8, 8, 5, 8, 8, 63
   :delim: |

   CSV-030|ERROR|Yes|--|No|``FilingIndicators.csv`` MUST exist in the ``reports/`` folder.
   CSV-031|ERROR|Yes|--|No|The header row MUST be ``templateID,reported``.
   CSV-032|ERROR|Yes|1.6|No|Every ``templateID`` MUST be a valid filing indicator code from the taxonomy. *(invalidFilingIndicatorValue)*
   CSV-033|ERROR|Yes|--|No|``reported`` values MUST be boolean (``true`` / ``false`` / ``1`` / ``0``).
   CSV-034|ERROR|Yes|1.6|No|A filing indicator MUST be present for each template in the module. *(missingFilingIndicators)*
   CSV-035|ERROR|Yes|1.6|No|No duplicate ``templateID`` entries. *(duplicateFilingIndicator)*

2.5 Data Table CSV Files
-------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 8, 8, 5, 8, 8, 63
   :delim: |

   CSV-040|ERROR|No|1.4|No|Data tables, ``parameters.csv``, ``FilingIndicators.csv`` and ``report.json`` MUST use UTF-8, with or without a BOM.
   CSV-041|ERROR|No|--|No|The first row MUST be the header row. No header cell may be empty.
   CSV-042|ERROR|Yes|--|No|All columns defined in the corresponding JSON metadata MUST be present in the CSV header.
   CSV-043|ERROR|No|--|No|Each row MUST contain the same number of fields as the header.
   CSV-044|ERROR|Yes|--|No|Key columns MUST contain a value for each reported fact.
   CSV-045|ERROR|Yes|--|No|Special values (``#empty``, ``#none``, ``#nil``, any value starting with ``#``) MUST NOT be used in fact or key columns.
   CSV-046|ERROR|Yes|Examples › xBRL-CSV reports extra rules › 1)|No|The "Decimals Suffix" feature MUST NOT be used in fact values (e.g. ``78920030d-4``); decimals MUST come from ``parameters.csv``.
   CSV-047|ERROR|No|--|No|Strings containing commas, linefeeds, or double quotes MUST be enclosed in double quotes, with internal double quotes escaped by doubling.
   CSV-049|ERROR|Yes|Examples › xBRL-CSV reports extra rules › 6|No|Data tables for non-reported templates (filing indicator ``false`` or ``0``) MUST NOT exist.

2.6 Fact-level Validation
--------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 8, 8, 5, 8, 8, 63
   :delim: |

   CSV-050|ERROR|Yes|2.19|No|A fact MUST NOT be reported as ``#nil``. *(nilUsed)*
   CSV-051|ERROR|Yes|2.19|No|A fact MUST NOT be reported as ``#empty``. *(emptyUsed)*
   CSV-052|ERROR|Yes|2.16|No|Duplicate business facts (same concept, same dimensions) across tables are allowed only as complete duplicates. *(duplicateFactXBRL-CSV)*

2.7 Taxonomy Conformance
-------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 8, 8, 5, 8, 8, 63
   :delim: |

   CSV-060|ERROR|No|--|No|All metric references in data tables MUST be defined in the taxonomy for the referenced entry point.
   CSV-061|ERROR|No|--|No|All dimension columns MUST correspond to dimensions defined in the taxonomy.
   CSV-062|ERROR|No|--|No|All dimension member values MUST be valid members for their respective dimension as defined in the taxonomy.

2.8 Entity Identification
--------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 15, 8, 5, 8, 8, 56
   :delim: |

   EBA-ENTITY-001|ERROR|Yes|2.8, 3.6|No|The ``entityID`` parameter scheme MUST be one of the accepted schemes. *(inappropriateScheme)*
   EBA-ENTITY-002|ERROR|Yes|2.8, 3.6|No|The ``entityID`` parameter value MUST follow the reporting subject conventions (uppercase, scheme consistent with the presence of a suffix, dot qualifier from 2022-12-31 for modules without ``_con``/``_ind``). *(unacceptableIdentifier)*

2.9 Decimals Accuracy
----------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 12, 8, 5, 8, 8, 59
   :delim: |

   EBA-DEC-001|ERROR|Yes|2.18|No|Monetary facts: decimals MUST be >= -4 (from 01/04/2025; >= -6 for FP, ESG, Pillar3, REM_DBM modules).
   EBA-DEC-002|ERROR|Yes|2.18|No|Percentage facts: decimals MUST be >= 4.
   EBA-DEC-003|ERROR|Yes|2.18|No|Integer facts: decimals MUST be 0.
   EBA-DEC-004|WARNING|Yes|2.18|No|Decimals SHOULD be a realistic indication of accuracy (not excessively high).

2.10 Currency Rules
-------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 12, 8, 5, 8, 8, 59
   :delim: |

   EBA-CUR-003|ERROR|Yes|3.1|No|For facts with a ``unit`` column and a CUS or CUA key column, the unit currency MUST be consistent with the dimension value: the same ISO currency, or ``baseCurrency`` for ``eba_CU:x1``. *(inconsistentCurrencyUnitAndDimension)*

2.11 Non-monetary Numeric Values
---------------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 13, 8, 5, 8, 8, 58
   :delim: |

   EBA-UNIT-001|ERROR|Yes|3.2|Yes|Non-monetary numeric values MUST use the "pure" unit. *(pureUnitNotUsedForMonetaryValue)*
   EBA-UNIT-002|WARNING|Yes|3.2|Yes|Rates, percentages and ratios SHOULD use decimal notation. *(useDecimalFractions)*

2.12 Decimal Representation
----------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 13, 8, 5, 8, 8, 58
   :delim: |

   EBA-REP-001|ERROR|Yes|3.3|Yes|Numeric facts MUST be expressed in specified units without scaling. Values MUST NOT be truncated to fit the decimals setting.

2.13 Additional Checks
-----------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 12, 8, 5, 8, 8, 59
   :delim: |

   EBA-2.16.1|ERROR|Yes|2.16.1|Yes|No multi-unit fact sets. *(factsDifferingOnlyByUnit)*
   EBA-2.24|ERROR|Yes|2.24|Yes|Monetary units MUST be basic ISO 4217, no scaling.
   EBA-2.26|WARNING|Yes|2.26|No|In ``report.json``, ``eba:generatingSoftwareInformation`` SHOULD provide ``eba:softwareId``, ``eba:softwareVersion`` and ``eba:softwareCreationDate``. *(missingOrIncorrectSoftwareInformation)*

2.14 Guidance
-------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 15, 8, 5, 8, 8, 56
   :delim: |

   EBA-GUIDE-002|WARNING|Yes|3.5|Yes|Namespace prefixes SHOULD mirror canonical prefixes. *(notRecommendedNamespacePrefix)*
   EBA-GUIDE-004|WARNING|Yes|3.8|Yes|String values SHOULD be as short as possible. *(excessiveStringLength)*
   EBA-GUIDE-007|WARNING|Yes|3.11|Yes|String facts and domain values SHOULD NOT start/end with whitespace. *(leadingOrTrailingSpacesInText)*

2.15 Module Applicability
--------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Post-conv. | Description
   :widths: 12, 8, 5, 8, 8, 59
   :delim: |

   EBA-DATE-001|ERROR|Yes|--|Yes|The ``refPeriod`` parameter MUST fall within the module's applicability range ``[from, to]`` (inclusive). Skipped for modules without applicability dates.


3. Submission Package Naming Rules
==================================

File naming conventions for EBA report submissions. These rules validate the
file name structure for both bare ``.xbrl``/``.xml`` files and ``.zip``
archives. They apply to both xBRL-XML and xBRL-CSV submissions when the ``eba``
parameter is enabled.

The EBA requires submission files to follow a specific naming structure:

``ReportSubject_Country_FrameworkCodeModuleVersion_Module_ReferenceDate_CreationTimestamp``

See EBA Filing Rules v5.9, "File naming structure for remittance to the EBA"
(pp. 57--61).

Naming rules EBA-NAME-001 through EBA-NAME-060 validate the file stem and apply
regardless of whether the input is a bare ``.xbrl`` file or a ``.zip`` archive.
EBA-NAME-070 and EBA-NAME-071 validate the relationship between the ZIP archive
name and its inner content, and are skipped for bare files.

3.1 Overall File Name Structure
-------------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 15, 10, 5, 12, 58
   :delim: |

   EBA-NAME-001|ERROR|Yes|File naming|The file name MUST follow the pattern ``ReportSubject_Country_FrameworkCodeModuleVersion_Module_ReferenceDate_CreationTimestamp`` (exactly six underscore-separated components plus extension).

3.2 Report Subject
------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 15, 10, 5, 12, 58
   :delim: |

   EBA-NAME-010|ERROR|Yes|File naming|For modules with ``_con``/``_ind`` in the name (or before reference date 31/12/2022): the ReportSubject MUST be the LEI (individual/consolidated) or LEI + ``.CRDLIQSUBGRP`` (liquidity subgroup).
   EBA-NAME-011|ERROR|Yes|File naming|For modules without ``_con``/``_ind`` (from reference date 31/12/2022): individual reports MUST use LEI + ``.IND``, consolidated MUST use LEI + ``.CON``, liquidity subgroup MUST use LEI + ``.CRDLIQSUBGRP``.
   EBA-NAME-012|ERROR|Yes|File naming|For country-level aggregate reports: the ReportSubject MUST be the ISO country code (two capital letters) + ``000`` + the aggregation type suffix.
   EBA-NAME-013|ERROR|Yes|File naming|For authority-level aggregate reports: the ReportSubject MUST be the authority code + ``.AUTALL``.
   EBA-NAME-014|ERROR|Yes|File naming|For MICA reports: the ReportSubject MUST be IssuerID-TokenID + ``.IND``.

3.3 Country
-----------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 15, 10, 5, 12, 58
   :delim: |

   EBA-NAME-020|ERROR|Yes|File naming|The Country component MUST be a valid ISO 3166-1 alpha-2 country code in uppercase.

3.4 Framework Code and Module Version
--------------------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 15, 10, 5, 12, 58
   :delim: |

   EBA-NAME-030|ERROR|Yes|File naming|The FrameworkCodeModuleVersion MUST be the DPM/XBRL framework code in uppercase followed by the module version as a 6-digit number ``XXYYZZ``.

3.5 Module
----------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 15, 10, 5, 12, 58
   :delim: |

   EBA-NAME-040|ERROR|Yes|File naming|The Module component MUST be the taxonomy module name in uppercase without underscores.

3.6 Reference Date
------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 15, 10, 5, 12, 58
   :delim: |

   EBA-NAME-050|ERROR|Yes|File naming|The ReferenceDate component MUST be in ``YYYY-MM-DD`` format.

3.7 Creation Timestamp
-----------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 15, 10, 5, 12, 58
   :delim: |

   EBA-NAME-060|ERROR|Yes|File naming|The CreationTimestamp component MUST be in ``YYYYMMDDhhmmssfff`` format.

3.8 Inner Content Naming
-------------------------

.. csv-table::
   :header: Rule ID | Severity | EBA | EBA ref | Description
   :widths: 15, 10, 5, 12, 58
   :delim: |

   EBA-NAME-070|ERROR|Yes|File naming|(XML) The ZIP MUST contain exactly one ``.xbrl`` file whose base name matches the ZIP file name.
   EBA-NAME-071|ERROR|Yes|File naming|(CSV) The root folder inside the ZIP MUST be named identically to the ZIP file (without the ``.zip`` extension).


Rule Coverage Summary
=====================

.. csv-table::
   :header: Category | Count | Rules
   :widths: 30, 10, 60
   :delim: |

   XML-only format rules|35|XML-001 -- XML-072
   XML-only EBA rules|12|EBA-CUR-001, -002, -004, EBA-ENTITY-003, EBA-1.7.1, EBA-2.5, EBA-2.16, EBA-2.25, EBA-GUIDE-001, -003, -005, -006
   CSV-only format rules|42|CSV-001 -- CSV-062
   Shared EBA rules|16|EBA-ENTITY, EBA-DEC, EBA-CUR, EBA-UNIT, EBA-DATE, EBA-2.16.1, EBA-2.24, EBA-2.26, EBA-GUIDE-002/-004/-007
   Submission naming rules|13|EBA-NAME-001 -- EBA-NAME-071
   **Total unique rules**|**105 + 13 naming**|

Effective rules per format:

.. csv-table::
   :header: Format | Count | Composition
   :widths: 10, 10, 80
   :delim: |

   XML|63|35 XML-only + 12 XML-only EBA + 16 shared EBA
   CSV|58|42 CSV-only + 16 shared EBA
   Naming|12|11 shared + 1 format-specific rule when ``eba=True``
