from app.services.vector_service import (
    add_document,
    hybrid_search,
    search_documents,
)


def test_document_search():

    username = "pytest_vector_user"

    document_id = "pytest_document"

    text = """
    Falcon AI is an artificial intelligence assistant.

    Falcon AI helps businesses analyze problems,
    improve operations, and make better decisions.

    Falcon AI can also remember important information
    about users and search uploaded documents.
    """

    # Add document to ChromaDB
    add_document(
        username,
        document_id,
        text,
    )

    # Search the document
    result = search_documents(
        username,
        "What is Falcon AI?",
    )

    # Verify that relevant knowledge was found
    assert result != ""

    assert "artificial intelligence" in result.lower() or "assistant" in result.lower()


def test_document_isolation():

    user_a = "pytest_user_a"
    user_b = "pytest_user_b"

    add_document(
        user_a,
        "user_a_document",
        """
        User A owns a secret company called Falcon Technologies.
        """,
    )

    add_document(
        user_b,
        "user_b_document",
        """
        User B owns a company that sells watches.
        """,
    )

    # User A searches for their own information
    result_a = search_documents(user_a, "What company does the user own?")

    # User B searches their own documents
    result_b = search_documents(user_b, "What company does the user own?")

    assert "Falcon Technologies" in result_a
    assert "Falcon Technologies" not in result_b


def test_document_search_can_be_restricted_to_selected_knowledge():
    username = "pytest_scoped_knowledge_user"
    add_document(username, "allowed_document", "Orchid revenue grew by thirty percent.")
    add_document(username, "excluded_document", "Top secret merger code name is Firebird.")

    selected = hybrid_search(username, "revenue merger", document_ids=["allowed_document"])
    assert selected
    assert all(item["metadata"]["document"] == "allowed_document" for item in selected)
    assert "Firebird" not in selected
    assert hybrid_search(username, "revenue", document_ids=[]) == []


def test_structured_document_chunks_preserve_page_citations():
    username = "pytest_page_citation_user"
    add_document(
        username,
        "paged_document",
        {
            "type": "pdf",
            "pages": [
                {"page": 1, "text": "General introduction."},
                {"page": 7, "text": "The cobalt forecast is uniquely 73 units."},
            ],
            "metadata": {"title": "Forecast filing"},
        },
    )
    results = hybrid_search(username, "cobalt forecast 73", document_ids=["paged_document"])
    matching = [item for item in results if "cobalt" in item["text"].lower()]
    assert matching
    assert matching[0]["metadata"]["page"] == 7
    assert matching[0]["metadata"]["title"] == "Forecast filing"
