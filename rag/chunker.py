"""
Chunking logic for RAG.
Converts schema, business rules, and SQL examples into discrete embeddable chunks.

Chunking strategy (semantic, not fixed-size):
- One chunk per database table/entity
- One chunk per business rule
- One chunk per SQL example
"""


class Chunker:
    """Converts raw source data into discrete chunks for embedding."""

    @staticmethod
    def chunk_schema(schema_json: list[dict]) -> list[dict]:
        """
        One chunk per table. Uses human-readable text format for better embeddings.
        Input: list of table dicts from SchemaExtractor.get_schema_chunks()
        Returns: [{"content": str, "chunk_type": "schema", "metadata": {"table": name}}]
        """
        chunks = []
        for table_info in schema_json:
            table_name = table_info["table"]

            columns_text = []
            for col in table_info["columns"]:
                col_desc = f"  - {col['name']} ({col['type']}"
                if col.get("pk"):
                    col_desc += ", PRIMARY KEY"
                if not col.get("nullable"):
                    col_desc += ", NOT NULL"
                if col.get("default"):
                    col_desc += f", default={col['default']}"
                col_desc += ")"
                columns_text.append(col_desc)

            fk_text = []
            for fk in table_info.get("foreign_keys", []):
                fk_text.append(
                    f"  - {fk['column']} -> {fk['references_table']}.{fk['references_column']}"
                )

            content = f"Table: {table_name}\nColumns:\n" + "\n".join(columns_text)
            if fk_text:
                content += "\nForeign Keys:\n" + "\n".join(fk_text)

            chunks.append(
                {
                    "content": content,
                    "chunk_type": "schema",
                    "metadata": {
                        "table": table_name,
                        "column_count": len(table_info["columns"]),
                        "fk_count": len(table_info.get("foreign_keys", [])),
                    },
                }
            )
        return chunks

    @staticmethod
    def chunk_business_rules(rules_text: str) -> list[dict]:
        """
        One chunk per rule line (lines starting with '-').
        Returns: [{"content": str, "chunk_type": "rule", "metadata": {"rule_index": int}}]
        """
        chunks = []
        rules = [
            line.strip()
            for line in rules_text.strip().split("\n")
            if line.strip().startswith("-")
        ]
        for i, rule in enumerate(rules):
            content = rule.lstrip("- ").strip()
            chunks.append(
                {
                    "content": content,
                    "chunk_type": "rule",
                    "metadata": {"rule_index": i},
                }
            )
        return chunks

    @staticmethod
    def chunk_sql_examples(examples_text: str) -> list[dict]:
        """
        One chunk per SQL example (split on comment headers '-- ...').
        Each example includes its comment description + SQL code.
        Returns: [{"content": str, "chunk_type": "example", "metadata": {"example_index": int}}]
        """
        chunks = []
        examples = []
        current = []

        for line in examples_text.strip().split("\n"):
            if line.strip().startswith("--") and current:
                # New example starts, save the previous one
                example_text = "\n".join(current).strip()
                if example_text:
                    examples.append(example_text)
                current = [line]
            else:
                current.append(line)

        # Don't forget the last example
        if current:
            example_text = "\n".join(current).strip()
            if example_text:
                examples.append(example_text)

        for i, example in enumerate(examples):
            chunks.append(
                {
                    "content": example,
                    "chunk_type": "example",
                    "metadata": {"example_index": i},
                }
            )
        return chunks
