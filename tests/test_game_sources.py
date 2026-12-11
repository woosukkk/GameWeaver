import unittest

from scripts.refresh_game_sources import devlog_documents, forum_documents


FEED = b"""<rss><channel>
<item><title>New enemy AI and boss fight</title><link>https://dev.itch.io/game/devlog/101/new-enemy-ai</link>
<description>body text that must not be stored</description></item>
<item><title>v1.0.2</title><link>https://dev.itch.io/game/devlog/102/v102</link></item>
<item><title>Inventory system rework</title><link>javascript:alert(1)</link></item>
</channel></rss>"""


class GameSourcesTest(unittest.TestCase):
    def test_devlogs_keep_titles_with_scope_tags_and_drop_bodies_versions_and_bad_links(self):
        [document] = devlog_documents(FEED, "Example Game", "Godot", ["Roguelike", "RPG"], limit=10)
        self.assertEqual("itch-devlog-101", document["source_id"])
        self.assertEqual(["Godot", "Roguelike", "RPG", "itch.io", "Example Game"], document["tags"])
        self.assertNotIn("body text", str(document))

    def test_forum_skips_pinned_and_non_development_categories(self):
        topics = [{"id": 1, "slug": "a", "title": "Shader flickers on Android", "category_id": 10, "tags": ["shaders"]},
                  {"id": 2, "slug": "b", "title": "Welcome", "category_id": 10, "pinned": True},
                  {"id": 3, "slug": "c", "title": "My game trailer", "category_id": 11}]
        documents = forum_documents(topics, {10: "Shaders", 11: "Showcase"}, "Godot", "https://forum.godotengine.org")
        self.assertEqual(["forum-godot-1"], [document["source_id"] for document in documents])
        self.assertEqual("https://forum.godotengine.org/t/a/1", documents[0]["citation"])
        self.assertEqual(["Godot", "Shaders", "shaders"], documents[0]["tags"])


if __name__ == "__main__":
    unittest.main()
