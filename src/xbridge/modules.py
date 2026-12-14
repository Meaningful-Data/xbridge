"""Module with the classes related to modules, containing the "instructions" for the conversion."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union
from urllib.parse import urljoin, urlparse
from zipfile import ZipFile

import pandas as pd

# EBA framework-level parameters referenced by the dimensions of every EBA module, but not
# kept in the serialized module JSON (see ``Module.declared_parameters``).
_FRAMEWORK_PARAMETERS = frozenset({"entityID", "refPeriod", "baseLanguage"})


def _collect_parameter_refs(node: Any, found: Set[str]) -> None:
    """Adds to ``found`` every ``$name`` / ``$name@suffix`` string value in ``node``."""
    if isinstance(node, str):
        if node.startswith("$") and len(node) > 1:
            found.add(node[1:].split("@", 1)[0])
    elif isinstance(node, dict):
        for value in node.values():
            _collect_parameter_refs(value, found)
    elif isinstance(node, (list, tuple)):
        for value in node:
            _collect_parameter_refs(value, found)


def declared_parameters_in_json(document: Dict[str, Any]) -> Set[str]:
    """Returns the parameter names referenced in a module or table JSON of the taxonomy.

    References to the columns of the same table template (e.g. ``"$unit"``) are not
    parameters and are excluded.
    """
    found: Set[str] = set()
    _collect_parameter_refs({k: v for k, v in document.items() if k != "tableTemplates"}, found)
    templates = document.get("tableTemplates", {})
    if isinstance(templates, dict):
        for template in templates.values():
            refs: Set[str] = set()
            _collect_parameter_refs(template, refs)
            columns = template.get("columns", {}) if isinstance(template, dict) else {}
            found |= refs - set(columns)
    return found


class Module:
    """Class representing an XBRL Module.

    It has attributes like code, url, and tables whose main function is to operate with the
    module and return properties like a specific table from the JSON file used as input,
    an object, a dictionary using the attributes as keys, a module object from a part of
    preprocessed JSON file and the variables that are present in it.

    It is used when taxonomies are loaded to collect the information associated to the tables
    belonging to the module.

    :param code: The code of the XBRL module.

    :param url: The module reference within the taxonomy.

    :param tables: The tables that form the module.

    """

    def __init__(
        self,
        code: Optional[str] = None,
        url: Optional[str] = None,
        tables: Optional[List[Table]] = None,
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
        declared_parameters: Optional[Set[str]] = None,
    ) -> None:
        self.code: Optional[str] = code
        self.url: Optional[str] = url
        self._tables: List[Table] = tables if tables is not None else []
        # Applicability reference dates (``YYYY-MM-DD``). ``from_date`` is the first
        # reference date the module applies to; ``to_date`` is the last one, or ``None``
        # when the range is open-ended.
        self.from_date: Optional[str] = from_date
        self.to_date: Optional[str] = to_date
        self.taxonomy_module_path: Optional[str] = None
        self.module_json_setup: Optional[Dict[str, Any]] = None
        self._declared_parameters: Optional[Set[str]] = (
            set(declared_parameters) if declared_parameters is not None else None
        )

        if url is None:
            url = ""

        url_split = url.split("/")

        if len(url_split) == 12:
            self.taxonomy_architecture = "2.0"
            self.framework_code = url_split[7]
            self.framework_version = f"{url_split[8]}_{url_split[9]}"
        elif len(url_split) == 13:
            self.taxonomy_architecture = "1.0"
            self.framework_code = url_split[8]
            self.framework_version = f"{url_split[9]}_{url_split[10]}"

        else:
            raise ValueError(f"Invalid taxonomy architecture: {len(url_split)}")

    @property
    def tables(self) -> List[Table]:
        """Returns the :obj:`tables <xbridge.taxonomy.Table>` defined in the JSON file for the
        :obj:`module <xbridge.taxonomy.Module>`"""
        return self._tables

    @property
    def architecture(self) -> str:
        return self.tables[0].architecture

    @property
    def declared_parameters(self) -> Set[str]:
        """Names of the parameters the module defines (the only ones allowed in parameters.csv).

        When the module was loaded from a taxonomy, or from a serialized file carrying a
        ``"parameters"`` list, that set is returned. Modules serialized before that field
        existed do not keep the module-level JSON, so the set is derived from the serialized
        data instead: the EBA framework parameters (``entityID``, ``refPeriod``,
        ``baseLanguage``), ``baseCurrency`` when a variable takes its unit from it, and every
        ``$decimals...`` parameter used by the variables' attributes (or the columns of
        headers-architecture tables).
        """
        if self._declared_parameters is not None:
            return set(self._declared_parameters)
        found: Set[str] = set(_FRAMEWORK_PARAMETERS)
        for table in self.tables:
            for variable in table.variables:
                _collect_parameter_refs(variable.dimensions, found)
                _collect_parameter_refs(variable._attributes, found)
            # Headers-architecture tables keep their columns instead of variables.
            _collect_parameter_refs(table.columns, found)
        # "$unit" is a column reference in old modules, never a parameter.
        found.discard("unit")
        return found

    def _compute_declared_parameters(self) -> None:
        """Computes the declared parameters from the module and table taxonomy JSONs."""
        declared: Set[str] = set()
        if self.module_json_setup:
            declared |= declared_parameters_in_json(self.module_json_setup)
            declared |= set(self.module_json_setup.get("parameters", {}))
        for table in self.tables:
            declared |= declared_parameters_in_json(table.table_setup_json)
        self._declared_parameters = declared

    @staticmethod
    def is_relative_url(url: str) -> bool:
        parsed_url = urlparse(url)
        # A URL is considered relative if it lacks a scheme and a netloc
        return not parsed_url.scheme and not parsed_url.netloc

    def _get_all_table_paths(self) -> None:
        """Returns the path to the table in the taxonomy"""
        if not self.module_json_setup:
            return
        tables_paths = []

        original_path = self.taxonomy_module_path

        extends = self.module_json_setup["documentInfo"].get("extends", [])

        for table in extends:
            if self.is_relative_url(table) and original_path is not None:
                tables_paths.append(urljoin(original_path, table))
            else:
                tables_paths.append(table)

        self.tables_paths = tables_paths

    def get_module_setup(self, zip_file: ZipFile) -> None:
        """Reads the json entry point for the module and extracts the setup"""
        if not self.taxonomy_module_path:
            return
        bin_read = zip_file.read(self.taxonomy_module_path)
        self.module_json_setup = json.loads(bin_read.decode("utf-8"))

    def extract_reference_dates(self) -> None:
        """Extracts the applicability reference dates from the module setup.

        The EBA taxonomy declares the applicability range in the module entry point
        under ``documentInfo`` -> ``eba:documentation``. The "to" key casing varies
        between framework versions (``toReferenceDate`` vs ``ToReferenceDate``), and an
        empty string means the range is open-ended.
        """
        if not self.module_json_setup:
            return
        documentation = self.module_json_setup.get("documentInfo", {}).get("eba:documentation", {})
        from_date = documentation.get("FromReferenceDate")
        to_date = documentation.get("toReferenceDate", documentation.get("ToReferenceDate"))
        # Normalise empty strings to None (open-ended range).
        self.from_date = from_date or None
        self.to_date = to_date or None

    def extract_tables(self, zip_file: ZipFile) -> None:
        """Extracts the :obj:`tables <xbridge.taxonomy.Table>` in the JSON files for the
        :obj:`modules <xbridge.taxonomy.Module>` in the taxonomy"""
        self._tables = []

        for table_path in self.tables_paths:
            if "FilingIndicators.json" in table_path or "FootNotes.json" in table_path:
                continue
            table = Table.from_taxonomy(zip_file, table_path, self.module_json_setup["tables"])  # type: ignore[index]

            self.tables.append(table)

    def get_table(self, table_code: str) -> Table:
        """Returns a :obj:`table <xbridge.taxonomy.Table>` object with the given code"""
        for table in self.tables:
            if getattr(table, "code_name", "") == table_code:
                return table
        raise ValueError(f"Table {table_code} not found in module {self.code}")

    def to_dict(self) -> Dict[str, Any]:
        """Returns a dictionary"""
        result: Dict[str, Any] = {
            "code": self.code,
            "url": self.url,
            "architecture": self.architecture,
        }
        # Only emit applicability dates when known. ``to`` is null for open-ended ranges.
        if self.from_date is not None:
            result["from"] = self.from_date
            result["to"] = self.to_date
        if self._declared_parameters is not None:
            result["parameters"] = sorted(self._declared_parameters)
        result["tables"] = [tab.to_dict() for tab in self.tables]
        return result

    @classmethod
    def from_taxonomy(cls, zip_file: ZipFile, json_file_path: str) -> Module:
        """Returns a :obj:`module <xbridge.taxonomy.Module>` object from a part of the JSON file"""
        module_code = Path(json_file_path).stem

        obj = cls(code=module_code, url=f"http://{json_file_path}")

        obj.taxonomy_module_path = json_file_path

        obj.get_module_setup(zip_file)
        obj.extract_reference_dates()
        obj._get_all_table_paths()
        obj.extract_tables(zip_file)
        obj._compute_declared_parameters()

        return obj

    @classmethod
    def from_serialized(cls, input_path: Union[str, Path]) -> Module:
        """Returns a :obj:`module <xbridge.taxonomy.Module>` object from a JSON file"""
        input_path = input_path if isinstance(input_path, Path) else Path(input_path)
        with open(input_path, "r", encoding="UTF-8") as fl:
            module_dict = json.load(fl)

        tables = module_dict.pop("tables")
        tables = [Table.from_dict(table) for table in tables]
        module_dict.pop("architecture")

        # "from"/"to" are not valid Python identifiers, so map them explicitly.
        from_date = module_dict.pop("from", None)
        to_date = module_dict.pop("to", None)

        parameters = module_dict.pop("parameters", None)

        obj = cls(
            **module_dict,
            tables=tables,
            from_date=from_date,
            to_date=to_date,
            declared_parameters=set(parameters) if parameters is not None else None,
        )

        return obj

    @property
    def variables_location(self) -> Dict[str, List[str]]:
        """Returns a dictionary with the :obj:`variables <xbridge.taxonomy.Variable>`
        and the :obj:`tables <xbridge.taxonomy.Table>` where they are present
        """
        variables = {}
        for table in self.tables:
            if table.code is None:
                continue
            for variable in table.variables:
                if variable.code is None:
                    continue
                if variable.code not in variables:
                    variables[variable.code] = [table.code]
                else:
                    variables[variable.code].append(table.code)
        return variables

    @property
    def repeated_variables(self) -> Dict[str, List[str]]:
        """Returns a dictionary with the :obj:`variables <xbridge.taxonomy.Variable>` and the
        :obj:`tables <xbridge.taxonomy.Table>` where they are present, if they are repeated
        """
        result: Dict[str, List[str]] = {}
        for k, v in self.variables_location.items():
            if len(v) > 1:
                result[k] = v
        return result

    def __repr__(self) -> str:
        return f"<Module - {self.code}>"


class Table:
    """Class representing an XBRL :obj:`table <xbridge.taxonomy.Table>` as defined in the JSON file.

    Its properties allow to return open keys, variables and attributes
    from the :obj:`table <xbridge.taxonomy.Table>`.
    It can also generate a
    variable dataframe or work with one already created.
    Finally, it can return a dictionary using its attributes or a
    :obj:`Table <xbridge.taxonomy.Table>` object from the preprocessed JSON file.

    It is used when module is loaded to collect the information associated
    to the variables and open keys belonging to the table.

    :param code: The code of the table.

    :param url: The table reference within the module.

    :param open_keys: Open key contained in the table.

    :param variables: the variables that belongs to the table.

    :param attributes: attributes related to the variables that can be extracted from the table.

    :param input_zip_path: Path to the file used as table.
    """

    def __init__(
        self,
        code: Optional[str] = None,
        url: Optional[str] = None,
        filing_indicator: Optional[str] = None,
        open_keys: Optional[List[str]] = None,
        variables: Optional[List[Variable]] = None,
        attributes: Optional[List[str]] = None,
        input_zip_path: Optional[str] = None,
        architecture: Optional[str] = None,
        columns: Optional[List[dict[str, Any]]] = None,
        open_keys_mapping: Optional[Dict[str, str]] = None,
    ) -> None:
        self.table_zip_path: Optional[str] = input_zip_path
        self.code: Optional[str] = code
        self.url: Optional[str] = url
        self.filing_indicator: Optional[str] = filing_indicator
        self._open_keys: List[str] = open_keys if open_keys else []
        self._variables: List[Variable] = variables if variables else []
        self._attributes: List[str] = attributes if attributes else []
        self._variable_df: Optional[pd.DataFrame] = None
        self._open_keys_mapping: Dict[str, str] = open_keys_mapping if open_keys_mapping else {}
        self.columns: List[dict[str, Any]] = columns if columns else []
        self.architecture: str = architecture if architecture else "datapoints"
        self.table_setup_json: Dict[str, Any] = {}

    @property
    def open_keys(self) -> List[str]:
        """Returns the open keys for the :obj:`table <xbridge.taxonomy.Table>`"""
        return self._open_keys

    @property
    def variables(self) -> List[Variable]:
        """Returns the :obj:`variable <xbridge.taxonomy.Variable>` for the
        :obj:`table <xbridge.taxonomy.Table>`"""
        return self._variables

    @property
    def attributes(self) -> List[str]:
        """Returns the attributes for the :obj:`table <xbridge.taxonomy.Table>`"""
        return self._attributes

    @property
    def variable_columns(self) -> Set[str]:
        """Returns the columns for the :obj:`variable <xbridge.taxonomy.Variable>` dataframe"""
        if self.variable_df is None:
            return set()
        cols = set(self.variable_df.columns)
        # Remove metadata columns that are not actual dimensions
        cols.discard("datapoint")
        cols.discard("data_type")
        cols.discard("allowed_values")
        cols.discard("_has_unit_dim")
        cols.discard("_unit_ref")
        return cols

    @property
    def variable_df(self) -> Optional[pd.DataFrame]:
        """Returns a dataframe with the :obj:`variable <xbridge.taxonomy.Variable>`
        and extensional context

        """
        return self._variable_df

    @property
    def filing_indicator_code(self) -> Optional[str]:
        """Returns the filing indicator code for the table.

        If a filing indicator was stored from the taxonomy JSON, it returns that.
        Otherwise, it computes it from the table code.
        """
        if self.filing_indicator is not None:
            return self.filing_indicator

        normalised_table_code = self.code.replace("-", ".") if self.code else ""

        if normalised_table_code and normalised_table_code[-1].isalpha():
            normalised_table_code = normalised_table_code.rsplit(".", maxsplit=1)[0]

        return normalised_table_code

    def generate_variable_df(self) -> None:
        """Returns a dataframe with the :obj:`variable <xbridge.taxonomy.Variable>`
        and extensional context"""
        variables = []

        if self.architecture == "datapoints":
            for variable in self.variables:
                variable_info: dict[str, Any] = {}
                unit_ref = variable.dimensions.get("unit")
                has_unit_dim = "unit" in variable.dimensions
                for dim_k, dim_v in variable.dimensions.items():
                    if dim_k not in ("unit", "decimals"):
                        variable_info[dim_k] = dim_v
                if "concept" in variable.dimensions:
                    variable_info["metric"] = variable.dimensions["concept"]
                    del variable_info["concept"]

                if variable.code is None:
                    continue

                variable_info["datapoint"] = variable.code
                variable_info["data_type"] = variable._attributes
                variable_info["allowed_values"] = variable._allowed_values
                variable_info["_has_unit_dim"] = has_unit_dim
                variable_info["_unit_ref"] = unit_ref
                variables.append(copy.copy(variable_info))
        elif self.architecture == "headers":
            for column in self.columns:
                variable_info = {"datapoint": column["variable_id"]}
                unit_ref = column.get("dimensions", {}).get("unit")
                has_unit_dim = "unit" in column.get("dimensions", {})
                if "dimensions" in column:
                    for dim_k, dim_v in column["dimensions"].items():
                        if dim_k == "concept":
                            variable_info["metric"] = dim_v
                        elif dim_k not in ("unit", "decimals"):
                            # Keep the full dimension key and value with prefixes
                            dim_k_clean = dim_k.split(":")[1] if ":" in dim_k else dim_k
                            variable_info[dim_k_clean] = dim_v

                if "decimals" in column:
                    variable_info["data_type"] = column["decimals"]
                variable_info["_has_unit_dim"] = has_unit_dim
                variable_info["_unit_ref"] = unit_ref
                variables.append(copy.copy(variable_info))

        self._variable_df = pd.DataFrame(variables)

    def extract_open_keys(self) -> None:
        """Extracts the open keys for the :obj:`table <xbridge.taxonomy.Table>`"""
        self._open_keys = []
        self._attributes = []

        table_template = self.table_setup_json["tableTemplates"][self.code]

        if self.architecture == "datapoints":
            for column_name in table_template.get("columns", []):
                if column_name == "unit":
                    self._attributes.append(column_name)

                elif column_name not in ("datapoint", "factValue"):
                    self._open_keys.append(column_name)
        elif self.architecture == "headers":
            for dim_id, column_ref in table_template["dimensions"].items():
                dim_code = dim_id.split(":")[1]
                self._open_keys.append(dim_code)
                self._open_keys_mapping[dim_code] = column_ref[2:]

    def extract_variables(self) -> None:
        """Extract the :obj:`variable <xbridge.taxonomy.Variable>` for the
        :obj:`table <xbridge.taxonomy.Table>`"""
        self._variables = []

        if self.code in self.table_setup_json["tableTemplates"]:
            variables_dict = self.table_setup_json["tableTemplates"][self.code]["columns"][
                "datapoint"
            ]["propertyGroups"]

            for elto_k, elto_v in variables_dict.items():
                datapoint = Variable.from_taxonomy(elto_k, elto_v)
                self._variables.append(datapoint)

    def extract_columns(self) -> List[dict[str, Any]]:
        """Extract the columns for the :obj:`table <xbridge.taxonomy.Table>`"""
        result = []

        for column_code, setup in self.table_setup_json["tableTemplates"][self.code][
            "columns"
        ].items():
            variable_id = (
                setup["eba:documentation"]["KeyVariableID"]
                if "KeyVariableID" in setup["eba:documentation"]
                else setup["eba:documentation"]["FactVariableID"]
            )
            col_setup = {
                "code": column_code,
                "variable_id": variable_id,
            }
            if "dimensions" in setup:
                col_setup["dimensions"] = setup["dimensions"]
            if "decimals" in setup:
                col_setup["decimals"] = setup["decimals"]

            result.append(col_setup)

        return result

    def to_dict(self) -> dict[str, Any]:
        """Returns a dictionary for the :obj:`table <xbridge.taxonomy.Table>`"""
        result = {
            "code": self.code,
            "url": self.url,
            "filing_indicator": self.filing_indicator,
            "architecture": self.architecture,
            "open_keys": self.open_keys,
        }

        if self.architecture == "datapoints":
            result["variables"] = [var.to_dict() for var in self.variables]  # type: ignore[misc]
            result["attributes"] = self.attributes

        elif self.architecture == "headers":
            result["open_keys_mapping"] = self._open_keys_mapping  # type: ignore[assignment]
            result["columns"] = self.columns  # type: ignore[assignment]

        return result

    def get_table_code(self) -> Optional[str]:
        """Returns the code of the table"""
        return self.code

    @staticmethod
    def check_taxonomy_architecture(table_dict: dict[str, Any]) -> str:
        """Checks the taxonomy architecture

        Returns datapoints if the architecture of the
        CSV follows the pattern: datapont,factValue

        Returns headers if the architecture of the
        CSV follows the new DORA pattern: 0010,0020,...
        """
        table_template = table_dict["tableTemplates"]
        if len(table_template) > 1:
            raise ValueError("More than one table template found")
        table_def = table_template[list(table_template.keys())[0]]
        if "datapoint" in table_def["columns"]:
            return "datapoints"
        else:
            return "headers"

    @classmethod
    def from_taxonomy(
        cls, zip_file: ZipFile, table_path: str, module_setup_json: dict[str, Any]
    ) -> Table:
        """Returns a :obj:`table <xbridge.taxonomy.Table>`
        object from a part of the preprocessed JSON file"""
        obj = cls()
        obj.table_zip_path = table_path

        bin_read = zip_file.read(table_path)
        obj.table_setup_json = json.loads(bin_read.decode("utf-8"))

        templates = obj.table_setup_json["tableTemplates"]
        if len(templates) > 1:
            raise ValueError(f"More than one table template found in {table_path}")
        obj.code = list(templates.keys())[0]

        architecture = cls.check_taxonomy_architecture(obj.table_setup_json)
        obj.architecture = architecture

        for table_setup in module_setup_json.values():
            if table_setup["template"] == obj.code:
                obj.url = table_setup["url"]
                # Extract filing indicator from eba:documentation if available
                eba_doc = table_setup.get("eba:documentation", {})
                if isinstance(eba_doc, dict):
                    obj.filing_indicator = eba_doc.get("FilingIndicator")

        obj.extract_open_keys()

        if architecture == "datapoints":
            obj.extract_variables()
        elif architecture == "headers":
            obj.columns = obj.extract_columns()

        return obj

    @classmethod
    def from_dict(cls, table_dict: dict[str, Any]) -> Table:
        """Returns a :obj:`table <xbridge.taxonomy.Table>` object from a dictionary"""
        if table_dict["architecture"] == "datapoints":
            variables = table_dict.pop("variables")
            variables = [Variable.from_dict(variable) for variable in variables]

            obj = cls(**table_dict, variables=variables)
            obj.generate_variable_df()
        elif table_dict["architecture"] == "headers":
            obj = cls(**table_dict)
            obj.generate_variable_df()

        return obj

    def __repr__(self) -> str:
        return f"<Table - {self.code}>"


class Variable:
    """Class representing a variable as represented in the JSON files.

    Can return or extract the
    `dimension <https://www.xbrl.org/guidance/xbrl-glossary/#:~:text=a%20taxonomy.-,Dimension,-A%20qualifying%20characteristic>`_
    of the :obj:`variable <xbridge.taxonomy.Variable>`,
    create a dictionary using its attributes as keys or return a variable object from the
    preprocessed JSON file.

    :param code: The code of the variable.

    :param dimensions: the `dimensions <https://www.xbrl.org/guidance/xbrl-glossary/#:~:text=a%20taxonomy.-,Dimension,-A%20qualifying%20characteristic>`_
        of the variable.

    :param attributes: The attributes related to the variable.

    """

    def __init__(
        self,
        code: Optional[str] = None,
        dimensions: Optional[dict[str, str]] = None,
        attributes: Any = None,
    ) -> None:
        self.code: Optional[str] = code
        self._dimensions: dict[str, str] = dimensions if dimensions else {}
        self._attributes = attributes
        self._allowed_values: list[str] = []

    @property
    def dimensions(self) -> dict[str, str]:
        """Returns the `dimensions
        <https://www.xbrl.org/guidance/xbrl-glossary/#:~:text=a%20taxonomy.
        -,Dimension,-A%20qualifying%20characteristic>`_ of a variable"""
        return self._dimensions

    def extract_dimensions(self, datapoint_dict: dict[str, Any]) -> None:
        """Extracts the `dimensions
        <https://www.xbrl.org/guidance/xbrl-glossary/#:~:
        text=a%20taxonomy.-,Dimension,-A%20qualifying%20characteristic>`_ for the variable"""
        self._dimensions = datapoint_dict.get("dimensions", {})
        if "decimals" in datapoint_dict:
            self._attributes = datapoint_dict["decimals"]

    def extract_allowed_values(self, datapoint_dict: dict[str, Any]) -> None:
        """Extracts the allowed values for the variable"""
        if "AllowedValue" in datapoint_dict["eba:documentation"]:
            self._allowed_values = list(datapoint_dict["eba:documentation"]["AllowedValue"])

    def to_dict(self) -> dict[str, Any]:
        """Returns a dictionary with the attributes"""
        return {
            "code": self.code,
            "dimensions": self.dimensions,
            "attributes": self._attributes,
            "allowed_values": self._allowed_values,
        }

    @classmethod
    def from_taxonomy(cls, variable_id: str, variable_dict: dict[str, Any]) -> Variable:
        """Returns a :obj:`variable <xbridge.taxonomy.Variable>`
        object from a part of the preprocessed JSON file
        """
        obj = cls(code=variable_id)
        obj.extract_dimensions(variable_dict)
        obj.extract_allowed_values(variable_dict)

        return obj

    @classmethod
    def from_dict(cls, variable_dict: dict[str, Any]) -> Variable:
        """Returns a :obj:`variable <xbridge.taxonomy.Variable>` object from a dictionary"""
        modified_dimensions = {}
        for k, v in variable_dict["dimensions"].items():
            if ":" in k:
                k = k.split(":")[1]
                modified_dimensions[k] = v
            else:
                modified_dimensions[k] = v
        modified_dict = variable_dict.copy()
        modified_dict["dimensions"] = modified_dimensions

        # Extract allowed_values separately since it's not a constructor parameter
        allowed_values = modified_dict.pop("allowed_values", [])

        obj = cls(**modified_dict)
        obj._allowed_values = allowed_values
        return obj

    def __repr__(self) -> str:
        return f"<Variable - {self.code}>"
