from typing import TypedDict, Optional


class AgentState(TypedDict):
    """
    LangGraph state for the SQL agent pipeline.
    Flows through: retrieve -> generate -> validate -> execute -> format
    """

    # Input
    question: str
    session_id: str
    user_id: int
    user_type: Optional[str]
    language: str
    history: list  # conversation history from short-term memory

    # RAG retrieval results
    retrieved_schema: str  # relevant schema chunks (JSON)
    retrieved_rules: str  # relevant business rules
    retrieved_examples: str  # relevant SQL examples (few-shot)

    # SQL generation
    generated_sql: str
    validation_result: dict  # {"valid": bool, "errors": list}
    retry_count: int

    # Execution
    query_result: Optional[list]
    query_error: Optional[str]

    # Output
    reply: str
    sql: Optional[str]
    data: Optional[list]
