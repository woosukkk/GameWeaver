"""Collect public game-development titles for RAG: itch.io devlogs and the Godot/Unreal forums.

Scope is fixed to the planner's 7 genres x 3 engines. Only titles, tags and links are stored, never post bodies.
Unity Discussions is not collected: it refuses automated clients (HTTP 403), and itch.io's made-with-unity
filter covers Unity instead.
"""

import argparse
import json
from pathlib import Path
import re
import sys
from time import sleep
from urllib.error import HTTPError
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.refresh_github_issues import fetch

DOCUMENTS = ROOT / "knowledge" / "documents"
HEADERS = {"User-Agent": "GameWeaver-knowledge-refresh"}
ENGINES = {"Unity": "unity", "Unreal Engine": "unreal-engine", "Godot": "godot"}
GENRES = {"Action": "genre-action", "Platformer": "genre-platformer", "Puzzle": "genre-puzzle", "RPG": "genre-rpg",
          "Simulation": "genre-simulation", "Visual Novel": "genre-visual-novel", "Roguelike": "tag-roguelike"}
FORUMS = {"Godot": "https://forum.godotengine.org", "Unreal Engine": "https://forums.unrealengine.com"}
# Announcements, community and UEFN/Fab product areas are not game-development questions.
SKIP = re.compile(r"announce|release notes|forum|archive|event|showcase|uefn|lego|fab\b|verse|devices|validation|"
                  r"^general$|^games$|jobs|marketplace|community", re.I)
WORDS = re.compile(r"[A-Za-z가-힣]{3,}")


def devlog_documents(feed, game, engine, genres, limit):
    """Devlog posts from one itch.io devlog RSS; version-only titles ("v1.2") carry no task and are dropped."""
    documents = []
    for item in list(ET.fromstring(feed).iter("item"))[:limit]:
        title, url = (item.findtext("title") or "").strip(), (item.findtext("link") or "").strip()
        post = re.search(r"/devlog/(\d+)", url)
        if len(WORDS.findall(title)) < 2 or not url.startswith("https://") or not post:
            continue
        documents.append({
            "source_id": f"itch-devlog-{post[1]}",
            "title": title,
            "topic": "devlog",
            "tags": [engine, *genres, "itch.io", game],
            "excerpt": f"itch.io devlog of {game} ({', '.join(genres)}, {engine}): {title}",
            "lesson": f"Public devlog title; genre {', '.join(genres)}; engine {engine}",
            "citation": url,
        })
    return documents


def forum_documents(topics, categories, engine, host):
    documents = []
    for topic in topics:
        category = categories.get(topic.get("category_id"), "")
        if topic.get("pinned") or not category or SKIP.search(category):
            continue
        tags = [tag if isinstance(tag, str) else tag.get("name", "") for tag in topic.get("tags", [])]
        documents.append({
            "source_id": f"forum-{ENGINES[engine]}-{topic['id']}",
            "title": topic["title"],
            "topic": "forum",
            "tags": [engine, category, *tags],
            "excerpt": f"{engine} forum question in {category}: {topic['title']}",
            "lesson": f"Forum category: {category}",
            "citation": f"{host}/t/{topic['slug']}/{topic['id']}",
        })
    return documents


def itch(pages, per_game, delay):
    games = {}
    for engine, made_with in ENGINES.items():
        for genre, browse in GENRES.items():
            for page in range(1, pages + 1):
                feed = fetch(f"https://itch.io/games/{browse}/made-with-{made_with}.xml?page={page}", HEADERS)
                sleep(delay)
                for item in ET.fromstring(feed).iter("item"):
                    link = (item.findtext("link") or "").rstrip("/")
                    game = games.setdefault(link, {"name": item.findtext("plainTitle") or "", "engine": engine, "genres": []})
                    if game["engine"] == engine and genre not in game["genres"]:
                        game["genres"].append(genre)
        print(f"itch.io {engine}: {len(games)} games so far")
    documents = {}
    for number, (link, game) in enumerate(games.items(), 1):
        if not link.startswith("https://"):
            continue
        try:
            feed = fetch(f"{link}/devlog.rss", HEADERS)
            for document in devlog_documents(feed, game["name"], game["engine"], game["genres"], per_game):
                documents.setdefault(document["source_id"], document)
        except HTTPError as exc:
            if exc.code not in (404, 410):
                raise
        except ET.ParseError:
            print(f"skip malformed devlog feed: {link}")
        sleep(delay)
        if number % 100 == 0:
            print(f"itch.io devlogs: {number}/{len(games)} games, {len(documents)} posts")
    return list(documents.values())


def forums(pages, delay):
    documents = {}
    for engine, host in FORUMS.items():
        categories = {row["id"]: row["name"] for row in json.loads(fetch(f"{host}/site.json", HEADERS))["categories"]}
        for page in range(pages):  # Discourse pages start at 0
            topics = json.loads(fetch(f"{host}/latest.json?page={page}", HEADERS))["topic_list"]["topics"]
            sleep(delay)
            for document in forum_documents(topics, categories, engine, host):
                documents.setdefault(document["source_id"], document)
            if not topics:
                break
        print(f"{engine} forum: {len(documents)} topics so far")
    return list(documents.values())


def save(name, documents):
    path = DOCUMENTS / name
    path.write_text(json.dumps(documents, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(documents)} records to {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=("itch", "forums"))
    parser.add_argument("--itch-pages", type=int, default=1, help="36-game browse pages per genre x engine")
    parser.add_argument("--per-game", type=int, default=10, help="newest devlog posts kept per game")
    parser.add_argument("--forum-pages", type=int, default=20, help="30-topic pages per forum")
    parser.add_argument("--delay", type=float, default=0.5, help="seconds between requests to the same site")
    args = parser.parse_args()
    # Each source is written only after it completes, so a failed run never truncates an existing file.
    if args.only != "itch":
        save("engine-forum-topics.json", forums(args.forum_pages, args.delay))
    if args.only != "forums":
        save("itch-devlogs.json", itch(args.itch_pages, args.per_game, args.delay))
