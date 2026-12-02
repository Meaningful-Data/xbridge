"""Tests for Table.open_keys_allowed_values (open key AllowedValue lists)."""

import json

from xbridge.modules import Table


def _table_from_json(code: str, template: dict) -> Table:
    table = Table(
        code=code,
        architecture=Table.check_taxonomy_architecture({"tableTemplates": {code: template}}),
    )
    table.table_setup_json = {"tableTemplates": {code: template}}
    table.extract_open_keys()
    return table


_DATAPOINTS_TEMPLATE = {
    "columns": {
        "datapoint": {"propertyGroups": {}},
        "factValue": {},
        "unit": {},
        "SCI": {
            "eba:documentation": {
                "AllowedValue": {"eba_CU:EUR": 1, "eba_CU:USD": 2},
            }
        },
        "LEI": {"eba:documentation": {"type": "s"}},
    }
}

_HEADERS_TEMPLATE = {
    "dimensions": {"eba_dim_3.5:CRZ": "$c0010", "eba_dim_3.5:TIC": "$c0040"},
    "columns": {
        "c0010": {"eba:documentation": {"KeyVariableID": "1", "type": "s"}},
        "c0030": {
            "dimensions": {"concept": "eba_met_4.0:qNMX"},
            "eba:documentation": {"AllowedValue": {"eba_qCO:qx2000": 1}, "FactVariableID": "3"},
        },
        "c0040": {
            "eba:documentation": {
                "AllowedValue": {"eba_TA:S01": 1, "eba_TA:S02": 2},
                "KeyVariableID": "2",
            }
        },
    },
}


class TestExtractOpenKeysAllowedValues:
    def test_datapoints_enumerated_open_key(self) -> None:
        table = _table_from_json("J_01-00", _DATAPOINTS_TEMPLATE)
        assert table.open_keys == ["SCI", "LEI"]
        assert table.attributes == ["unit"]
        assert table.open_keys_allowed_values == {"SCI": ["eba_CU:EUR", "eba_CU:USD"]}

    def test_headers_enumerated_open_key(self) -> None:
        """Only key columns referenced in ``dimensions`` are open keys (not c0030)."""
        table = _table_from_json("B_07-01", _HEADERS_TEMPLATE)
        assert table.open_keys == ["CRZ", "TIC"]
        assert table._open_keys_mapping == {"CRZ": "0010", "TIC": "0040"}
        assert table.open_keys_allowed_values == {"TIC": ["eba_TA:S01", "eba_TA:S02"]}

    def test_to_dict_from_dict_roundtrip(self) -> None:
        table = _table_from_json("J_01-00", _DATAPOINTS_TEMPLATE)
        data = json.loads(json.dumps(table.to_dict()))
        assert data["open_keys_allowed_values"] == {"SCI": ["eba_CU:EUR", "eba_CU:USD"]}
        restored = Table.from_dict(data)
        assert restored.open_keys_allowed_values == table.open_keys_allowed_values

    def test_to_dict_omits_empty_lists(self) -> None:
        template = {"columns": {"datapoint": {"propertyGroups": {}}, "factValue": {}, "LEI": {}}}
        table = _table_from_json("T_01-00", template)
        assert "open_keys_allowed_values" not in table.to_dict()

    def test_old_serialized_tables_load(self) -> None:
        """Modules serialized before this field existed still load."""
        data = {
            "code": "T_01-00",
            "url": "t.json",
            "filing_indicator": None,
            "architecture": "datapoints",
            "open_keys": ["SCI"],
            "variables": [],
            "attributes": [],
        }
        table = Table.from_dict(data)
        assert table.open_keys_allowed_values == {}
