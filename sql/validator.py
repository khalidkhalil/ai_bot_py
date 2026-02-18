import sqlglot
from sqlglot import exp

from config import Settings
import structlog

logger = structlog.get_logger()

FORBIDDEN_OPERATIONS = {
    exp.Drop,
    exp.Delete,
    exp.Update,
    exp.Insert,
    exp.Create,
    exp.AlterTable,
    exp.Command,
}

FORBIDDEN_KEYWORDS = {"TRUNCATE", "ALTER", "GRANT", "REVOKE", "EXECUTE"}


class SQLValidator:
    """
    Validates SQL for safety using sqlglot.
    Only SELECT statements are allowed in chat mode.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.schema_name = settings.DB_SCHEMA

    def validate(self, sql: str) -> dict:
        """
        Validate SQL for safety. Only SELECT statements are allowed.
        Returns {"valid": bool, "errors": list[str]}
        """
        errors = []

        if not sql or not sql.strip():
            return {"valid": False, "errors": ["Empty SQL"]}

        # Check for forbidden keywords (raw text check as first pass)
        upper_sql = sql.upper().strip()
        for keyword in FORBIDDEN_KEYWORDS:
            # Check if keyword appears as a standalone word (not part of column name)
            if f" {keyword} " in f" {upper_sql} " or upper_sql.startswith(f"{keyword} "):
                errors.append(f"Forbidden keyword detected: {keyword}")

        # Check for multiple statements (semicolons)
        stripped = sql.strip().rstrip(";")
        if ";" in stripped:
            errors.append("Multiple statements are not allowed")

        # Parse with sqlglot
        try:
            parsed = sqlglot.parse(sql, dialect="postgres")
        except Exception as e:
            return {"valid": False, "errors": [f"SQL parse error: {str(e)}"]}

        # Must be exactly one statement
        if len(parsed) != 1:
            errors.append(f"Expected exactly 1 statement, got {len(parsed)}")

        if parsed and parsed[0] is not None:
            statement = parsed[0]

            # Must be a SELECT
            if not isinstance(statement, exp.Select):
                errors.append(
                    f"Only SELECT statements allowed, got {type(statement).__name__}"
                )

            # Check for forbidden expression types within subqueries
            for node in statement.walk():
                for forbidden in FORBIDDEN_OPERATIONS:
                    if isinstance(node, forbidden):
                        errors.append(f"Forbidden operation: {type(node).__name__}")

        valid = len(errors) == 0
        if not valid:
            logger.warning("SQL validation failed", sql=sql[:200], errors=errors)

        return {"valid": valid, "errors": errors}
