"""Seed only Falcon's explicitly isolated local response-rendering QA database.

This is development fixture content, not generated analysis or execution evidence.
Never point this script at a user or production database.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QA_DB = ROOT / ".scratch" / "response-qa" / "falcon.db"
if not QA_DB.parent.is_dir():
    raise SystemExit("Start the isolated response QA environment first.")
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["APP_ENV"] = "testing"
os.environ["DATABASE_URL"] = "sqlite:///" + QA_DB.as_posix()
sys.path.insert(0, str(ROOT))

from app.auth import hash_password  # noqa: E402
from app.database import SessionLocal, ensure_schema  # noqa: E402
from app.models import Chat, Conversation, User  # noqa: E402

ensure_schema()
with SessionLocal() as db:
    username = "falcon_response_qa"
    if not db.query(User).filter(User.username == username).first():
        db.add(User(username=username, email="response-qa@example.test", email_verified=1,
                    password=hash_password("FalconResponse-QA-Only-2026!")))
        db.flush()
    chat = db.query(Chat).filter(Chat.username == username, Chat.title == "Development fixture — rich responses").first()
    if not chat:
        chat = Chat(username=username, title="Development fixture — rich responses", context_json={})
        db.add(chat)
        db.flush()
        db.add(Conversation(username=username, chat_id=chat.id, role="user", message="Show the labeled development rendering fixture."))
        db.add(Conversation(username=username, chat_id=chat.id, role="assistant", message="""# Development rendering fixture

This is persisted QA content, not a model-generated answer. No tools or tests were executed by this response.

## Comparison

| Feature | Expected rendering |
| --- | --- |
| Code | Highlighted and copyable |
| Mathematics | Accessible formula |
| Citations | Local footnote navigation |

## Formula and code

The example formula is $E = mc^2$.

```python
def greet(name: str) -> str:
    return f"Hello, {name}"
```

- [x] Labeled fixture content
- [ ] Live model generation remains a separate check

Citation navigation fixture.[^shared]

[^shared]: First response's footnote; example link: [Example domain](https://example.com/).
"""))
        db.add(Conversation(username=username, chat_id=chat.id, role="assistant", message="""## Second fixture response

This response deliberately reuses a footnote label.[^shared]

[^shared]: Second response's own footnote, not the first response's evidence.
"""))
        db.commit()
    chart_marker = "Development chart fixture — synthetic values"
    if not db.query(Conversation).filter(Conversation.chat_id == chat.id, Conversation.message.contains(chart_marker)).first():
        db.add(Conversation(username=username, chat_id=chat.id, role="assistant", message=f"""## {chart_marker}

These are synthetic rendering-test values, not market data or verified analysis.

| Period | Growth |
| --- | --- |
| A | -10% |
| B | 0% |
| C | 20% |
"""))
        db.commit()
    print(f"Local response QA fixture ready: username={username}, chat_id={chat.id}")
