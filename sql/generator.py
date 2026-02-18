import json

from openai import AsyncOpenAI, AsyncAzureOpenAI

from config import Settings
import structlog

logger = structlog.get_logger()

SYSTEM_PROMPT_TEMPLATE = """You are a PostgreSQL expert working with a logistics platform called Madar.
The database uses schema "{schema_name}" and TypeORM naming conventions (snake_case columns).

IMPORTANT RULES:
- Generate ONLY SELECT queries. Never generate INSERT, UPDATE, DELETE, DROP, or any data modification.
- Always include WHERE deleted_at IS NULL for tables that have a deleted_at column (soft deletes).
- Use proper JOIN syntax. Never use implicit joins.
- Always qualify column names with table aliases to avoid ambiguity.
- Return concise, correct PostgreSQL syntax.
- If the question is ambiguous, state your assumptions.
- Always add LIMIT (default 100) to prevent huge result sets.
- Use the schema prefix "{schema_name}." for all table references.

Database Schema (relevant tables):
{retrieved_schema}

Business Rules:
{retrieved_rules}

SQL Examples for reference:
{retrieved_examples}

Conversation History:
{history_summary}
"""

USER_PROMPT_TEMPLATE = """Question: {question}

Generate a response in JSON format:
{{"sql": "SELECT ...", "explanation": "This query ..."}}

Important:
- The "sql" field must contain a valid PostgreSQL SELECT query
- The "explanation" field must briefly describe what the query does
"""

FORMAT_PROMPT = """Given this question, SQL query, and results, provide a clear natural language answer.
Respond in {language}.

Question: {question}
SQL: {sql}
Results (showing up to 20 rows): {results}
Total rows returned: {total_rows}

Provide a concise, helpful answer. If results are tabular, summarize key findings.
If there are no results, explain that no data was found matching the criteria."""


class SQLGenerator:
    """
    Generates SQL from natural language using OpenAI LLM.
    Supports both OpenAI and Azure OpenAI endpoints.
    """

    def __init__(self, settings: Settings):
        self.settings = settings

        if settings.USE_AZURE:
            self.client = AsyncAzureOpenAI(
                azure_endpoint=settings.AZURE_OPENAI_ENDPOINT,
                api_key=settings.AZURE_OPENAI_API_KEY,
                api_version=settings.AZURE_OPENAI_API_VERSION,
            )
            self.model = settings.AZURE_OPENAI_DEPLOYMENT
        else:
            self.client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
            self.model = settings.OPENAI_MODEL

    async def generate(
        self,
        question: str,
        schema: str,
        rules: str,
        examples: str,
        history: list,
        error_context: str | None = None,
        language: str = "en",
    ) -> str:
        """Generate SQL from natural language question."""
        history_summary = self._format_history(history)

        system_msg = SYSTEM_PROMPT_TEMPLATE.format(
            schema_name=self.settings.DB_SCHEMA,
            retrieved_schema=schema,
            retrieved_rules=rules,
            retrieved_examples=examples,
            history_summary=history_summary,
        )

        user_msg = USER_PROMPT_TEMPLATE.format(question=question)

        if error_context:
            user_msg += (
                f"\n\nThe previous SQL attempt failed with this error:\n"
                f"{error_context}\n\n"
                f"Please fix the issue and regenerate a corrected query."
            )

        # o4-mini doesn't support temperature parameter, only uses default (1)
        request_params = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            "response_format": {"type": "json_object"},
        }

        # Only add temperature for models that support it (not o4-mini)
        if "o4" not in self.model.lower():
            request_params["temperature"] = 0

        response = await self.client.chat.completions.create(**request_params)

        content = response.choices[0].message.content
        logger.info("LLM response", content=content[:500])

        result = json.loads(content)
        return result.get("sql", "")

    async def format_results(
        self,
        question: str,
        sql: str,
        results: list,
        language: str,
    ) -> str:
        """Format SQL results into natural language response."""
        lang_name = "Arabic" if language == "ar" else "English"
        if language == "ur":
            lang_name = "Urdu"

        # Limit results shown to LLM to save tokens
        display_results = results[:20]

        prompt = FORMAT_PROMPT.format(
            question=question,
            sql=sql,
            results=json.dumps(display_results, ensure_ascii=False, default=str),
            total_rows=len(results),
            language=lang_name,
        )

        # o4-mini doesn't support temperature parameter, only uses default (1)
        request_params = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
        }

        # Only add temperature for models that support it (not o4-mini)
        if "o4" not in self.model.lower():
            request_params["temperature"] = 0.3

        response = await self.client.chat.completions.create(**request_params)
        return response.choices[0].message.content

    def _format_history(self, history: list) -> str:
        """Format conversation history for prompt injection."""
        if not history:
            return "No prior conversation."
        lines = []
        for msg in history[-5:]:  # Last 5 messages
            role = msg.get("role", "unknown")
            content = msg.get("content", "")
            lines.append(f"{role}: {content}")
        return "\n".join(lines)
