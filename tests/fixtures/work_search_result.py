import json
import sys

request = json.load(sys.stdin)
sys.stdout.write("FALCON_WORK_SEARCH_RESULT:" + json.dumps({"ok": True, "response": {
    "results": [{"url": "https://example.gov/data", "content": request["query"]}],
}}) + "\n")
