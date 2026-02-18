from langgraph.graph import StateGraph, END

from agent.state import AgentState
from rag.retriever import HybridRetriever
from rag.embedder import Embedder
from rag.vector_store import VectorStore
from rag.reranker import Reranker
from sql.generator import SQLGenerator
from sql.validator import SQLValidator
from sql.executor import SQLExecutor
from schema.extractor import SchemaExtractor
from config import Settings
import structlog

logger = structlog.get_logger()

MAX_RETRIES = 3


class AgentGraph:
    """
    LangGraph-based agent that orchestrates:
    Retrieve Schema -> Generate SQL -> Validate -> Execute -> Format Response

    With retry loops on validation and execution failures (max 3 retries).
    """

    def __init__(
        self,
        settings: Settings,
        schema_extractor: SchemaExtractor,
        embedder: Embedder,
        vector_store: VectorStore,
        reranker: Reranker,
    ):
        self.settings = settings
        self.schema_extractor = schema_extractor
        self.vector_store = vector_store
        self.retriever = HybridRetriever(
            settings, schema_extractor, embedder, vector_store, reranker
        )
        self.generator = SQLGenerator(settings)
        self.validator = SQLValidator(settings)
        self.executor = SQLExecutor(settings)
        self._graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(AgentState)

        # Add nodes
        graph.add_node("retrieve_schema", self._retrieve_schema)
        graph.add_node("generate_sql", self._generate_sql)
        graph.add_node("validate_sql", self._validate_sql)
        graph.add_node("execute_sql", self._execute_sql)
        graph.add_node("format_response", self._format_response)
        graph.add_node("handle_error", self._handle_error)

        # Define edges
        graph.set_entry_point("retrieve_schema")
        graph.add_edge("retrieve_schema", "generate_sql")
        graph.add_edge("generate_sql", "validate_sql")

        # Conditional: valid SQL -> execute, invalid -> retry or error
        graph.add_conditional_edges(
            "validate_sql",
            self._should_execute,
            {
                "execute": "execute_sql",
                "retry": "generate_sql",
                "error": "handle_error",
            },
        )

        # Conditional: execution success -> format, error -> retry or error
        graph.add_conditional_edges(
            "execute_sql",
            self._should_retry_after_execution,
            {
                "format": "format_response",
                "retry": "generate_sql",
                "error": "handle_error",
            },
        )

        graph.add_edge("format_response", END)
        graph.add_edge("handle_error", END)

        return graph.compile()

    # --- Node implementations ---

    async def _retrieve_schema(self, state: AgentState) -> dict:
        """Retrieve relevant schema, rules, and examples via hybrid search."""
        logger.info("→ Step 1: Retrieving schema", question=state["question"][:100], session_id=state["session_id"])

        try:
            results = await self.retriever.retrieve(state["question"])

            logger.info(
                "✓ Schema retrieved successfully",
                schema_length=len(results.get("schema", "")),
                rules_length=len(results.get("rules", "")),
                examples_length=len(results.get("examples", "")),
                session_id=state["session_id"],
            )

            return {
                "retrieved_schema": results.get("schema", ""),
                "retrieved_rules": results.get("rules", ""),
                "retrieved_examples": results.get("examples", ""),
            }
        except Exception as e:
            logger.error("✗ Schema retrieval failed", error=str(e), session_id=state["session_id"], exc_info=True)
            raise

    async def _generate_sql(self, state: AgentState) -> dict:
        """Generate SQL using LLM with retrieved context."""
        retry_count = state.get("retry_count", 0)
        has_error = state.get("query_error") is not None

        logger.info(
            f"→ Step 2: Generating SQL (attempt {retry_count + 1}/{MAX_RETRIES})",
            retry=retry_count,
            has_error=has_error,
            session_id=state["session_id"],
        )

        try:
            sql = await self.generator.generate(
                question=state["question"],
                schema=state["retrieved_schema"],
                rules=state["retrieved_rules"],
                examples=state["retrieved_examples"],
                history=state["history"],
                error_context=state.get("query_error"),
                language=state["language"],
            )

            logger.info(
                "✓ SQL generated successfully",
                sql_length=len(sql),
                sql_preview=sql[:200] if sql else None,
                session_id=state["session_id"],
            )

            return {
                "generated_sql": sql,
                "retry_count": retry_count + 1,
            }
        except Exception as e:
            logger.error("✗ SQL generation failed", error=str(e), session_id=state["session_id"], exc_info=True)
            raise

    async def _validate_sql(self, state: AgentState) -> dict:
        """Validate SQL for safety using sqlglot."""
        logger.info("→ Step 3: Validating SQL", session_id=state["session_id"])

        try:
            result = self.validator.validate(state["generated_sql"])

            if result["valid"]:
                logger.info("✓ SQL validation passed", session_id=state["session_id"])
            else:
                logger.warning(
                    "✗ SQL validation failed",
                    errors=result.get("errors", []),
                    sql=state["generated_sql"][:200],
                    session_id=state["session_id"],
                )

            return {"validation_result": result}
        except Exception as e:
            logger.error("✗ SQL validation error", error=str(e), session_id=state["session_id"], exc_info=True)
            raise

    async def _execute_sql(self, state: AgentState) -> dict:
        """Execute validated SQL against PostgreSQL."""
        logger.info("→ Step 4: Executing SQL", session_id=state["session_id"])

        try:
            rows = await self.executor.execute(state["generated_sql"])

            logger.info(
                "✓ SQL executed successfully",
                row_count=len(rows),
                session_id=state["session_id"],
            )

            return {"query_result": rows, "query_error": None}
        except Exception as e:
            logger.error(
                "✗ SQL execution failed",
                error=str(e),
                error_type=type(e).__name__,
                sql=state["generated_sql"][:200],
                session_id=state["session_id"],
                exc_info=True,
            )
            return {"query_result": None, "query_error": str(e)}

    async def _format_response(self, state: AgentState) -> dict:
        """Format query results into natural language response."""
        logger.info("→ Step 5: Formatting response", session_id=state["session_id"])

        try:
            reply = await self.generator.format_results(
                question=state["question"],
                sql=state["generated_sql"],
                results=state["query_result"],
                language=state["language"],
            )

            logger.info(
                "✓ Response formatted successfully",
                reply_length=len(reply),
                data_rows=len(state["query_result"]) if state["query_result"] else 0,
                session_id=state["session_id"],
            )

            return {
                "reply": reply,
                "sql": state["generated_sql"],
                "data": state["query_result"],
            }
        except Exception as e:
            logger.error("✗ Response formatting failed", error=str(e), session_id=state["session_id"], exc_info=True)
            raise

    async def _handle_error(self, state: AgentState) -> dict:
        """Handle unrecoverable errors after max retries."""
        error_msg = state.get("query_error") or "Unknown error occurred"
        validation_errors = state.get("validation_result", {}).get("errors", [])

        if validation_errors:
            error_detail = "; ".join(validation_errors)
        else:
            error_detail = error_msg

        if state["language"] == "ar":
            reply = f"عذراً، لم أتمكن من معالجة طلبك بعد عدة محاولات. الخطأ: {error_detail}"
        else:
            reply = f"Sorry, I couldn't process your request after {MAX_RETRIES} attempts. Error: {error_detail}"

        logger.error(
            "✗ Agent failed after max retries",
            error=error_detail,
            retries=state.get("retry_count", 0),
            max_retries=MAX_RETRIES,
            question=state["question"][:100],
            session_id=state["session_id"],
        )

        return {"reply": reply, "sql": None, "data": None}

    # --- Conditional edge functions ---

    def _should_execute(self, state: AgentState) -> str:
        """Decide whether to execute, retry, or give up after validation."""
        if state["validation_result"]["valid"]:
            return "execute"
        if state.get("retry_count", 0) < MAX_RETRIES:
            return "retry"
        return "error"

    def _should_retry_after_execution(self, state: AgentState) -> str:
        """Decide whether to format results, retry, or give up after execution."""
        if state["query_error"] is None:
            return "format"
        if state.get("retry_count", 0) < MAX_RETRIES:
            return "retry"
        return "error"

    # --- Public interface ---

    async def run(
        self,
        question: str,
        session_id: str,
        user_id: int,
        user_type: str | None,
        language: str,
        history: list,
    ) -> dict:
        """
        Run the full agent pipeline.
        Returns {"reply": str, "sql": str|None, "data": list|None}
        """
        initial_state: AgentState = {
            "question": question,
            "session_id": session_id,
            "user_id": user_id,
            "user_type": user_type,
            "language": language,
            "history": history,
            "retrieved_schema": "",
            "retrieved_rules": "",
            "retrieved_examples": "",
            "generated_sql": "",
            "validation_result": {"valid": False, "errors": []},
            "retry_count": 0,
            "query_result": None,
            "query_error": None,
            "reply": "",
            "sql": None,
            "data": None,
        }

        logger.info(
            "🚀 Agent run started",
            question=question[:100],
            session_id=session_id,
            user_id=user_id,
            language=language,
            has_history=len(history) > 0,
        )

        try:
            result = await self._graph.ainvoke(initial_state)

            logger.info(
                "✅ Agent run completed successfully",
                session_id=session_id,
                has_sql=bool(result.get("sql")),
                has_data=bool(result.get("data")),
                data_rows=len(result.get("data", [])) if result.get("data") else 0,
            )

            return {
                "reply": result["reply"],
                "sql": result.get("sql"),
                "data": result.get("data"),
            }
        except Exception as e:
            logger.error(
                "❌ Agent run failed",
                error=str(e),
                error_type=type(e).__name__,
                session_id=session_id,
                question=question[:100],
                exc_info=True,
            )
            raise

    async def close(self):
        """Cleanup resources."""
        await self.executor.close()
        await self.vector_store.close()
