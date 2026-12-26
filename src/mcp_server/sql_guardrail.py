"""Layer-1 SQL read-only guardrail using sqlglot AST validation.

Enforces:
- Single statement only (blocks stacked multi-statements).
- Strictly top-level SELECT (blocks INSERT, UPDATE, DELETE, DROP, ALTER, GRANT, COPY, etc.).
- Recursive AST scan blocking write/DDL/admin sub-expressions and SELECT ... INTO.
- Denylist of dangerous PostgreSQL functions (pg_sleep, pg_read_file, lo_import, dblink, etc.).
- Allowlist of supply chain domain tables (blocks system catalogs like pg_shadow).
- Automatic LIMIT 50 injection when omitted, and hard cap at max_limit (default 500).
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

ALLOWED_TABLES: frozenset[str] = frozenset(
    {
        "suppliers",
        "carriers",
        "warehouses",
        "shipments",
        "document_chunks",
        "live_world_signals",
        "signal_ingestion_runs",
    }
)

FORBIDDEN_FUNCTIONS: frozenset[str] = frozenset(
    {
        "pg_sleep",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "lo_import",
        "lo_export",
        "dblink",
        "dblink_exec",
        "query_to_xml",
        "set_config",
    }
)

_FORBIDDEN_NODE_NAMES: tuple[str, ...] = (
    "Insert",
    "Update",
    "Delete",
    "Drop",
    "Alter",
    "Create",
    "Grant",
    "Revoke",
    "Copy",
    "Command",
    "Merge",
    "TruncateTable",
    "Truncate",
    "Transaction",
    "Commit",
    "Rollback",
    "Set",
    "Pragma",
    "Into",
    "LoadData",
    "Attach",
    "Detach",
)

FORBIDDEN_AST_TYPES: tuple[type[exp.Expression], ...] = tuple(
    node_cls
    for name in _FORBIDDEN_NODE_NAMES
    if isinstance((node_cls := getattr(exp, name, None)), type)
    and issubclass(node_cls, exp.Expression)
)


class SQLGuardrailError(ValueError):
    """Raised when a SQL query violates read-only AST security guardrails."""


def _collect_cte_names(stmt: exp.Expression) -> set[str]:
    cte_names: set[str] = set()
    for cte in stmt.find_all(exp.CTE):
        alias = cte.alias
        if alias:
            cte_names.add(alias.lower())
    return cte_names


def _extract_limit_int(limit_expr: exp.Limit) -> int | None:
    expr = limit_expr.expression
    if isinstance(expr, exp.Literal) and expr.is_int:
        return int(expr.this)
    return None


def validate_and_sanitize_sql(
    sql: str,
    *,
    default_limit: int = 50,
    max_limit: int = 500,
    read_dialect: str = "postgres",
    output_dialect: str = "postgres",
    allowed_tables: frozenset[str] = ALLOWED_TABLES,
) -> str:
    """Validate SQL AST as a single safe read-only SELECT and enforce LIMIT."""
    stripped = (sql or "").strip()
    if not stripped:
        raise SQLGuardrailError("SQL query must not be empty.")

    try:
        parsed = sqlglot.parse(stripped, read=read_dialect)
    except ParseError as exc:
        raise SQLGuardrailError(f"SQL syntax error: {exc}") from exc

    statements = [stmt for stmt in parsed if stmt is not None]
    if len(statements) != 1:
        raise SQLGuardrailError(
            "Only a single SQL SELECT statement is allowed; multi-statement queries are blocked."
        )

    stmt = statements[0]
    if not isinstance(stmt, exp.Select):
        raise SQLGuardrailError(
            f"Only SELECT statements are permitted; rejected '{type(stmt).__name__}'."
        )

    # Recursive walk over every AST node to catch CTE writes, SELECT INTO, DDL, etc.
    for node in stmt.walk():
        if isinstance(node, FORBIDDEN_AST_TYPES):
            raise SQLGuardrailError(
                f"Forbidden SQL operation detected in query AST: '{type(node).__name__}'."
            )
        if isinstance(node, exp.Anonymous):
            fn_name = str(node.name).lower()
            if fn_name in FORBIDDEN_FUNCTIONS:
                raise SQLGuardrailError(f"Forbidden SQL function detected: '{fn_name}'.")
        if isinstance(node, exp.Func):
            fn_name = node.sql_name().lower()
            if fn_name in FORBIDDEN_FUNCTIONS:
                raise SQLGuardrailError(f"Forbidden SQL function detected: '{fn_name}'.")

    # Verify all non-CTE table references belong to the supply chain schema allowlist
    cte_names = _collect_cte_names(stmt)
    for table in stmt.find_all(exp.Table):
        schema_name = (table.db or "").lower()
        table_name = (table.name or "").lower()
        if schema_name and schema_name not in {"public", ""}:
            raise SQLGuardrailError(
                f"Access to non-public schema '{schema_name}' is not permitted."
            )
        if table_name and table_name not in cte_names and table_name not in allowed_tables:
            raise SQLGuardrailError(
                f"Access to table '{table_name}' is not permitted. "
                f"Allowed tables: {sorted(allowed_tables)}."
            )

    # Auto-inject LIMIT default_limit if omitted, or cap excessive LIMIT values
    existing_limit = stmt.args.get("limit")
    if existing_limit is None:
        stmt = stmt.limit(default_limit)
    elif isinstance(existing_limit, exp.Limit):
        parsed_limit = _extract_limit_int(existing_limit)
        if parsed_limit is None or parsed_limit <= 0:
            raise SQLGuardrailError("LIMIT must be a positive integer.")
        if parsed_limit > max_limit:
            stmt = stmt.limit(max_limit)

    # Avoid injecting noisy dialect-default NULLS FIRST on ORDER BY DESC when unrequested
    if "nulls" not in stripped.lower():
        for ordered in stmt.find_all(exp.Ordered):
            ordered.set("nulls_first", None)

    return stmt.sql(dialect=output_dialect)
