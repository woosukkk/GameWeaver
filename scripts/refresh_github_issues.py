"""Refresh public issue metadata used by RAG without copying issue bodies."""

import argparse
import json
import os
from pathlib import Path
from time import sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen


# Scope is fixed to the planner's genres and engines (knowledge/genres, knowledge/engines): each repository
# maps to one of them, and that tag lets retrieval match it to a project's genre or engine.
REPOSITORIES = {
    "00-Evan/shattered-pixel-dungeon": "Roguelike", "CleverRaven/Cataclysm-DDA": "Roguelike",
    "SuperTux/supertux": "Platformer",
    "OpenTTD/OpenTTD": "Simulation", "OpenRCT2/OpenRCT2": "Simulation", "OpenLoco/OpenLoco": "Simulation",
    "CorsixTH/CorsixTH": "Simulation", "pioneerspacesim/pioneer": "Simulation",
    "flareteam/flare-game": "RPG", "flareteam/flare-engine": "RPG",
    "ddnet/ddnet": "Action", "teeworlds/teeworlds": "Action", "Unvanquished/Unvanquished": "Action",
    "godotengine/godot": "Godot",
}
OUTPUT = Path(__file__).parents[1] / "knowledge" / "documents" / "github-issues-live.json"


def fetch(url, headers):
    for delay in (2, 5, 15, None):
        try:
            with urlopen(Request(url, headers=headers), timeout=30) as response:
                return response.read()
        except HTTPError as exc:
            # Public sites return transient 5xx under load; anything else is final.
            if exc.code < 500 or delay is None:
                raise
            sleep(delay)


def collect(pages=1, per_page=100, repositories=REPOSITORIES):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "GameWeaver-knowledge-refresh"}
    if token := os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    documents = {}
    for repository in repositories:
        for page in range(1, pages + 1):
            url = (f"https://api.github.com/repos/{repository}/issues?state=all&per_page={per_page}"
                   f"&page={page}&sort=updated&direction=desc")
            try:
                issues = json.loads(fetch(url, headers))
            except HTTPError as exc:
                # Missing or issue-disabled repositories are skipped; rate limits abort before anything is written.
                if exc.code in (404, 410):
                    print(f"skip {repository}: HTTP {exc.code}")
                    break
                raise
            for issue in issues:
                if "pull_request" in issue:
                    continue
                labels = [label["name"] for label in issue.get("labels", [])]
                source_id = f"github-{repository.replace('/', '-').casefold()}-{issue['number']}"
                documents[source_id] = {
                    "source_id": source_id,
                    "title": issue["title"],
                    "topic": "issue",
                    "tags": [repository, repositories[repository], issue["state"], *labels],
                    "excerpt": f"Public issue metadata from {repository}: {issue['title']}",
                    "lesson": f"Classification labels: {', '.join(labels) or 'unlabeled'}",
                    "citation": issue["html_url"],
                }
            if len(issues) < per_page:
                break
        print(f"{repository}: {len(documents)} issues so far")
    return list(documents.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=1, help="100-issue pages per repository; >1 needs GITHUB_TOKEN")
    documents = collect(max(1, parser.parse_args().pages))
    OUTPUT.write_text(json.dumps(documents, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(documents)} issues to {OUTPUT}")
