import json
import os
import requests
from dotenv import load_dotenv

load_dotenv()

HEADERS = {"Accept": "application/vnd.github+json"}
token = os.getenv("GITHUB_TOKEN")
if token:
    HEADERS["Authorization"] = f"Bearer {token}"

with open("data/tools_raw.json", "r", encoding="utf-8") as f:
    tools = json.load(f)

enriched = []
for tool in tools:
    repo = tool.get("github_repo")
    if repo:
        url = f"https://api.github.com/repos/{repo}"
        resp = requests.get(url, headers=HEADERS, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            tool["last_commit_date"] = data.get("pushed_at", "")
            tool["stars"] = data.get("stargazers_count", 0)
            tool["is_deprecated"] = bool(data.get("archived", False))
            print(f"[OK] {tool['name']} -> {tool['stars']} stars | pushed {tool['last_commit_date']}")
        else:
            print(f"[WARN] {tool['name']} failed with HTTP {resp.status_code}")
            tool["last_commit_date"] = ""
            tool["stars"] = 0
            tool["is_deprecated"] = False
    enriched.append(tool)

with open("data/tools_enriched.json", "w", encoding="utf-8") as f:
    json.dump(enriched, f, indent=2)

print("Saved data/tools_enriched.json")