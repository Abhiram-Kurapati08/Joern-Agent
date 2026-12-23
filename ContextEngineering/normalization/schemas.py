from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

NODE_TYPES = set(
    """REPOSITORY PACKAGE FILE CLASS INTERFACE FUNCTION CONSTRUCTOR PARAMETER
VARIABLE FIELD TYPE STATEMENT EXPRESSION CONDITION CALL_SITE RETURN IMPORT LITERAL OPERATOR
BLOCK METHOD_ENTRY METHOD_EXIT UNKNOWN IDENTIFIER MODIFIER ANNOTATION BINDING METADATA
PARAMETER_OUT TOKEN SYNTAX EXCEPTION LAMBDA EXTERNAL_METHOD SYNTHETIC_METHOD SYMBOL""".split()
)
EDGE_TYPES = set(
    """CONTAINS DECLARES HAS_PARAMETER HAS_TYPE AST_CHILD CONTROL_FLOW
CONTROL_DEPENDENCY DATA_DEPENDENCY CALLS CONTAINS_CALL REFERENCES READS WRITES RETURNS IMPORTS
EXTENDS IMPLEMENTS ARGUMENT RECEIVER REF UNKNOWN DOMINATE POST_DOMINATE PARAMETER_LINK BINDS
SOURCE_FILE CONDITION TRUE_BODY FALSE_BODY INHERITS_FROM""".split()
)


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Reference(Record):
    parser: str
    graph_type: str
    artifact: str
    original_node_id: str
    original_type: str
    properties: dict


class Node(Record):
    node_id: str
    node_type: Literal[*sorted(NODE_TYPES)]
    name: str | None
    qualified_name: str | None = None
    signature: str | None = None
    language: str = "Java"
    repository: str
    repository_url: str
    repository_version: str
    source_file: str | None
    start_line: int | None = None
    end_line: int | None = None
    start_column: int | None = None
    end_column: int | None = None
    source_graphs: list[str]
    original_references: list[Reference] = Field(min_length=1)
    properties: dict


class Evidence(Record):
    graph_type: str
    artifact: str
    index: int
    source: str
    target: str
    original_edge_type: str
    properties: dict


class Edge(Record):
    edge_id: str
    source: str
    target: str
    edge_type: Literal[*sorted(EDGE_TYPES)]
    source_graph: str
    original_edge_type: str
    branch_label: str | None
    resolution_status: Literal["resolved", "unresolved"]
    properties: dict
    original_references: list[Evidence] = Field(min_length=1)


class Metadata(Record):
    schema_version: Literal["1.0"]
    repository: str
    repository_url: str
    repository_version: str = Field(pattern=r"^[0-9a-f]{40}([0-9a-f]{24})?$")
    source_file: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    analysis_scope: str
    verified_checkouts: list[str]
    input_graphs: list[str]
    analysis_ids: dict[str, str | None]
    knowledge: dict | None
    generated_at: str


class Graph(Record):
    schema_version: Literal["1.0"] = "1.0"
    metadata: Metadata
    nodes: list[Node]
    edges: list[Edge]
    statistics: dict[str, int]
