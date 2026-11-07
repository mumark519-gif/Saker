from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.usefixtures("registered_user")

client = TestClient(app)


def test_create_chat():

    login_response = client.post(
        "/login",
        data={
            "username": "pytestuser",
            "password": "testpassword"
        }
    )

    token = login_response.json()["access_token"]

    response = client.post(
        "/create_chat",
        headers={
            "Authorization": f"Bearer {token}"
        },
        json={
            "title": "Test Chat"
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert "chat_id" in data
    assert data["title"] == "Test Chat"

def test_get_chats():

    login_response = client.post(
        "/login",
        data={
            "username": "pytestuser",
            "password": "testpassword"
        }
    )

    token = login_response.json()["access_token"]

    response = client.get(
        "/chats",
        headers={
            "Authorization": f"Bearer {token}"
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert isinstance(data, list)

def test_get_chat_messages():

    login_response = client.post(
        "/login",
        data={
            "username": "pytestuser",
            "password": "testpassword"
        }
    )

    token = login_response.json()["access_token"]

    create_response = client.post(
        "/create_chat",
        headers={
            "Authorization": f"Bearer {token}"
        },
        json={
            "title": "Message Test Chat"
        }
    )

    chat_id = create_response.json()["chat_id"]

    response = client.get(
        f"/chat/{chat_id}",
        headers={
            "Authorization": f"Bearer {token}"
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert isinstance(data, list)

def test_rename_chat():

    login_response = client.post(
        "/login",
        data={
            "username": "pytestuser",
            "password": "testpassword"
        }
    )

    token = login_response.json()["access_token"]

    create_response = client.post(
        "/create_chat",
        headers={
            "Authorization": f"Bearer {token}"
        },
        json={
            "title": "Old Title"
        }
    )

    chat_id = create_response.json()["chat_id"]

    response = client.put(
        "/rename-chat",
        headers={
            "Authorization": f"Bearer {token}"
        },
        json={
            "chat_id": chat_id,
            "title": "New Title"
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["message"] == "Chat renamed successfully"
    assert data["chat"]["title"] == "New Title"

def test_delete_chat():

    login_response = client.post(
        "/login",
        data={
            "username": "pytestuser",
            "password": "testpassword"
        }
    )

    token = login_response.json()["access_token"]

    create_response = client.post(
        "/create_chat",
        headers={
            "Authorization": f"Bearer {token}"
        },
        json={
            "title": "Chat To Delete"
        }
    )

    chat_id = create_response.json()["chat_id"]

    response = client.delete(
        f"/chat/{chat_id}",
        headers={
            "Authorization": f"Bearer {token}"
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["message"] == "Chat deleted successfully"

@patch(
    "app.services.chat_service.orchestrate",
    return_value={
        "synthesis_prompt": "Mocked Falcon AI response"
    }
)
@patch(
    "app.services.memory_manager.extract_memory",
    return_value={
        "favorite_color": "green"
    }
)
@patch(
    "app.services.chat_manager.generate_chat_title",
    return_value="Test Chat"
)
@patch(
    "app.services.chat_service.create_plan",
    return_value="1. Analyze the request\n2. Answer the user"
)
@patch(
    "app.services.chat_service.model_router.generate_with_meta",
    return_value=("Mocked Falcon AI response", type("Decision", (), {"provider": "test", "model": "mock"})()),
)
def test_chat_with_mocked_ai(
    mock_router,
    mock_plan,
    mock_title,
    mock_memory,
    mock_orchestrate,
):

    login_response = client.post(
        "/login",
        data={
            "username": "pytestuser",
            "password": "testpassword"
        }
    )

    token = login_response.json()["access_token"]

    create_response = client.post(
        "/create_chat",
        headers={
            "Authorization": f"Bearer {token}"
        },
        json={
            "title": "New Chat"
        }
    )

    chat_id = create_response.json()["chat_id"]

    response = client.post(
        "/chat",
        headers={
            "Authorization": f"Bearer {token}"
        },
        json={
            "chat_id": chat_id,
            "message": "My favorite color is green"
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["response"] == "Mocked Falcon AI response"

    mock_orchestrate.assert_called_once()
    mock_router.assert_called_once()
    mock_memory.assert_called_once()
    mock_plan.assert_called_once()

@patch(
    "app.services.chat_service.model_router.generate_with_meta",
    return_value=(
        "Falcon AI was created to help businesses analyze problems and make better decisions.",
        type("Decision", (), {"provider": "test", "model": "mock"})(),
    ),
)
@patch(
    "app.services.chat_service.create_plan",
    return_value="Mocked execution plan"
)
@patch(
    "app.services.chat_service.orchestrate",
    return_value={
        "synthesis_prompt": (
            "Falcon AI was created to help businesses "
            "analyze problems and make better decisions."
        )
    }
)

def test_chat_uses_uploaded_document(
    mock_orchestrate,
    mock_plan,
    mock_router,
):

    login_response = client.post(
        "/login",
        data={
            "username": "pytestuser",
            "password": "testpassword"
        }
    )

    token = login_response.json()["access_token"]

    chat_create_response = client.post(
         "/create_chat",
         headers={
             "Authorization": f"Bearer {token}"
        },
        json={
            "title": "Document Chat"
        }
    )

    assert chat_create_response.status_code == 200

    chat_id = chat_create_response.json()["chat_id"]

    upload_response = client.post(
        "/upload",
        headers={
            "Authorization": f"Bearer {token}"
        },
        files={
            "file": (
                "falcon_knowledge.txt",
                b"Falcon AI was created to help businesses analyze problems and make better decisions.",
                "text/plain"
            )
        }
    )

    assert upload_response.status_code == 200

    chat_response = client.post(
        "/chat",
        headers={
            "Authorization": f"Bearer {token}"
        },
        json={
            "chat_id": chat_id,
            "message": "What was Falcon AI created to do?"
        }
    )

    assert chat_response.status_code == 200

    data = chat_response.json()

    assert (
        "businesses analyze problems"
        in data["response"]
    )

    mock_orchestrate.assert_called_once()
