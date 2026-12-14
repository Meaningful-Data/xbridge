"""Tests for the parameters a module declares (issue #137) and their use by the converter."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from zipfile import ZipFile

from xbridge.api import convert_instance
from xbridge.modules import Module, Table, Variable

_P3DH_INSTANCE = """<?xml version="1.0" encoding="UTF-8"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"
  xmlns:link="http://www.xbrl.org/2003/linkbase" xmlns:xlink="http://www.w3.org/1999/xlink"
  xmlns:find="http://www.eurofiling.info/xbrl/ext/filing-indicators"
  xmlns:iso4217="http://www.xbrl.org/2003/iso4217">
  <link:schemaRef xlink:type="simple"
    xlink:href="http://www.eba.europa.eu/eu/fr/xbrl/crr/fws/pillar3/4.4/mod/p3dh.xsd"/>
  <xbrli:unit id="uEUR"><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unit>
  <xbrli:context id="c1">
    <xbrli:entity>
      <xbrli:identifier scheme="https://eurofiling.info/eu/rs">DUMMYLEI123456789012.CON</xbrli:identifier>
    </xbrli:entity>
    <xbrli:period><xbrli:instant>2024-12-31</xbrli:instant></xbrli:period>
  </xbrli:context>
  <find:fIndicators>
    <find:filingIndicator contextRef="c1">X_01.00</find:filingIndicator>
  </find:fIndicators>
</xbrli:xbrl>
"""

_MODULE_PATH = "www.eba.europa.eu/eu/fr/xbrl/crr/fws/corep/3.3/mod/corep_of.json"
_TABLE_PATH = "www.eba.europa.eu/eu/fr/xbrl/crr/fws/corep/3.3/tab/c_01.00/c_01.00.json"


def _parameters_of(zip_path: Path) -> dict[str, str]:
    with ZipFile(zip_path) as archive:
        name = next(n for n in archive.namelist() if n.endswith("parameters.csv"))
        text = archive.read(name).decode("utf-8")
    return {row["name"]: row["value"] for row in csv.DictReader(io.StringIO(text))}


def test_unit_without_base_currency_parameter_is_not_written(tmp_path: Path) -> None:
    """p3dh does not declare baseCurrency, so a EUR unit must not produce it."""
    instance = tmp_path / "p3dh_in.xbrl"
    instance.write_text(_P3DH_INSTANCE, encoding="utf-8")

    output = convert_instance(instance_path=instance, output_path=tmp_path)

    parameters = _parameters_of(Path(output))
    assert "baseCurrency" not in parameters
    assert parameters["entityID"] == "rs:DUMMYLEI123456789012.CON"
    assert parameters["refPeriod"] == "2024-12-31"


def _taxonomy_zip(tmp_path: Path) -> ZipFile:
    module_json = {
        "documentInfo": {
            "documentType": "https://xbrl.org/2021/xbrl-csv",
            "extends": [
                "../tab/c_01.00/c_01.00.json",
                "../ext/FilingIndicators.json",
            ],
        },
        "dimensions": {
            "entity": "$entityID",
            "language": "$baseLanguage",
            "period": "$refPeriod@end",
        },
        # "defaultOnly" has a default but no $reference: declared only by this object
        "parameters": {"baseLanguage": "en", "defaultOnly": "x"},
        "tables": {"c_01.00": {"url": "tab/c_01.00.json", "template": "c_01.00"}},
    }
    table_json = {
        "documentInfo": {"documentType": "https://xbrl.org/2021/xbrl-csv"},
        "tableTemplates": {
            "c_01.00": {
                "columns": {
                    "datapoint": {"propertyGroups": {}},
                    "factValue": {"decimals": "$decimalsMonetary"},
                    "unit": {},
                    "templateID": {},
                },
                "dimensions": {
                    "unit": "$baseCurrency",
                    "other": "$unit",
                    "fi:template": "$templateID",
                },
            }
        },
    }
    path = tmp_path / "taxonomy.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr(_MODULE_PATH, json.dumps(module_json))
        archive.writestr(_TABLE_PATH, json.dumps(table_json))
    return ZipFile(path)


def test_taxonomy_loader_declares_parameters_without_column_references(tmp_path: Path) -> None:
    with _taxonomy_zip(tmp_path) as archive:
        module = Module.from_taxonomy(archive, _MODULE_PATH)

    assert module.declared_parameters == {
        "entityID",
        "refPeriod",
        "baseLanguage",
        "baseCurrency",
        "decimalsMonetary",
        "defaultOnly",
    }


def test_declared_parameters_round_trip(tmp_path: Path) -> None:
    with _taxonomy_zip(tmp_path) as archive:
        module = Module.from_taxonomy(archive, _MODULE_PATH)
    serialized = module.to_dict()
    assert serialized["parameters"] == sorted(module.declared_parameters)

    path = tmp_path / "module.json"
    path.write_text(json.dumps(serialized), encoding="utf-8")
    reloaded = Module.from_serialized(path)

    assert reloaded.declared_parameters == module.declared_parameters
    assert reloaded.to_dict()["parameters"] == serialized["parameters"]


def test_serialized_without_parameters_derives_them_from_variables(tmp_path: Path) -> None:
    url = "http://www.eba.europa.eu/eu/fr/xbrl/crr/fws/corep/3.3/mod/corep_of.json"
    monetary = Variable("dp1", {"unit": "$baseCurrency"}, "$decimalsMonetary")
    column_unit = Variable("dp2", {"unit": "$unit"}, "$decimalsInteger")
    table = Table(code="t", variables=[monetary, column_unit])
    module = Module(code="m", url=url, tables=[table])

    assert module.declared_parameters == {
        "entityID",
        "refPeriod",
        "baseLanguage",
        "baseCurrency",
        "decimalsMonetary",
        "decimalsInteger",
    }
    assert "parameters" not in module.to_dict()


def test_serialized_without_parameters_and_without_monetary_has_no_base_currency() -> None:
    url = "http://www.eba.europa.eu/eu/fr/xbrl/crr/fws/corep/3.3/mod/corep_of.json"
    table = Table(code="t", variables=[Variable("dp1", {}, "$decimalsPercentage")])
    module = Module(code="m", url=url, tables=[table])

    assert module.declared_parameters == {
        "entityID",
        "refPeriod",
        "baseLanguage",
        "decimalsPercentage",
    }


def test_serialized_headers_architecture_module_derives_parameters_from_columns() -> None:
    """Headers-architecture tables (DORA) keep columns instead of variables."""
    path = Path(__file__).parents[1] / "src" / "xbridge" / "modules" / "dora_dora_4.2.json"
    module = Module.from_serialized(path)

    assert "parameters" not in json.loads(path.read_text(encoding="utf-8"))
    assert all(not table.variables for table in module.tables)
    assert {"baseCurrency", "decimalsMonetary", "decimalsInteger"} <= module.declared_parameters
