"""Ingest raw data files into structured entries.

Supports:
  - Markdown / text files (pass-through with frontmatter)
  - JSON files (pretty-printed)
  - X/Twitter exports (bookmarks/likes JSON → one entry per tweet)
  - HAR files (extracts X/Twitter responses automatically)
"""

from pathlib import Path
from datetime import datetime
import json

SUPPORTED_EXTENSIONS = {".md", ".markdown", ".txt", ".text", ".json", ".har"}


def ingest_file(source: Path, entries_dir: Path) -> list[Path]:
    """Ingest a single file. Returns list of new entry paths."""
    suffix = source.suffix.lower()

    # X/Twitter JSON export → multiple entries (one per tweet)
    if suffix == ".json":
        try:
            data = json.loads(source.read_text(errors="replace"))
            if _is_x_export(data):
                return _ingest_x_tweets(data, source, entries_dir)
        except json.JSONDecodeError:
            pass

    # HAR file → extract X/Twitter responses, then ingest tweets
    if suffix == ".har":
        try:
            data = json.loads(source.read_text(errors="replace"))
            tweets = _extract_tweets_from_har(data)
            if tweets:
                return _ingest_x_tweets(tweets, source, entries_dir)
        except json.JSONDecodeError:
            pass

    # Default: single file → single entry
    entry_name = source.stem + ".md"
    entry_path = entries_dir / entry_name
    if entry_path.exists():
        return []

    content = source.read_text(errors="replace")

    if suffix in (".md", ".markdown"):
        file_type = "markdown"
    elif suffix in (".txt", ".text"):
        file_type = "text"
    elif suffix == ".json":
        file_type = "json"
        try:
            content = json.dumps(json.loads(content), indent=2, ensure_ascii=False)
        except json.JSONDecodeError:
            pass
    else:
        file_type = "unknown"

    entry_content = (
        f"---\n"
        f"source: {source.name}\n"
        f"ingested: {datetime.now().isoformat()}\n"
        f"type: {file_type}\n"
        f"---\n\n"
        f"{content}\n"
    )

    entries_dir.mkdir(parents=True, exist_ok=True)
    entry_path.write_text(entry_content)
    return [entry_path]


def ingest_all(data_dir: Path, entries_dir: Path) -> list[Path]:
    """Ingest all supported files from data/. Returns new entries."""
    new_entries: list[Path] = []
    if not data_dir.exists():
        return new_entries

    for source in sorted(data_dir.rglob("*")):
        if source.is_file() and source.suffix.lower() in SUPPORTED_EXTENSIONS:
            entries = ingest_file(source, entries_dir)
            new_entries.extend(entries)

    return new_entries


# --- X/Twitter detection and parsing ---


def _is_x_export(data) -> bool:
    """Detect if a JSON file is an X/Twitter export (array of tweet objects)."""
    if isinstance(data, list) and len(data) > 0:
        first = data[0]
        # Our parser output format: has id, text, author, url
        if isinstance(first, dict) and "id" in first and "author" in first and "text" in first:
            return True
    return False


def _extract_tweets_from_har(har_data: dict) -> list[dict]:
    """Extract tweet objects from a HAR file containing X/Twitter responses."""
    tweets = []
    seen = set()

    entries = har_data.get("log", {}).get("entries", [])
    for entry in entries:
        url = entry.get("request", {}).get("url", "")
        status = entry.get("response", {}).get("status", 0)

        if status != 200:
            continue
        if "/graphql/" not in url:
            continue
        if "Bookmarks" not in url and "Likes" not in url:
            continue

        try:
            text = entry["response"]["content"].get("text", "")
            response = json.loads(text)
            for tweet in _walk_graphql_response(response):
                if tweet["id"] not in seen:
                    seen.add(tweet["id"])
                    tweets.append(tweet)
        except (json.JSONDecodeError, KeyError):
            continue

    return tweets


def _walk_graphql_response(response: dict) -> list[dict]:
    """Walk an X GraphQL response and extract tweet objects."""
    tweets = []

    # Find instructions (works for Bookmarks, Likes, and Timeline)
    instructions = None
    for path_fn in [
        lambda r: r.get("data", {}).get("bookmark_timeline_v2", {}).get("timeline", {}).get("instructions"),
        lambda r: r.get("data", {}).get("user", {}).get("result", {}).get("timeline_v2", {}).get("timeline", {}).get("instructions"),
        lambda r: r.get("data", {}).get("home", {}).get("home_timeline_urt", {}).get("instructions"),
    ]:
        instructions = path_fn(response)
        if instructions:
            break

    if not instructions:
        return tweets

    for inst in instructions:
        for entry in inst.get("entries", []):
            content = entry.get("content", {})
            if content.get("cursorType"):
                continue

            result = (
                content.get("itemContent", {}).get("tweet_results", {}).get("result")
            )
            if not result:
                continue

            # Handle TweetWithVisibilityResults wrapper
            if result.get("__typename") == "TweetWithVisibilityResults":
                result = result.get("tweet", result)

            legacy = result.get("legacy")
            if not legacy:
                continue

            user = (
                result.get("core", {})
                .get("user_results", {})
                .get("result", {})
                .get("legacy", {})
            )

            # Media
            media = []
            for m in legacy.get("entities", {}).get("media", []):
                item = {
                    "type": m.get("type", "photo"),
                    "url": m.get("media_url_https", m.get("url", "")),
                }
                if m.get("video_info", {}).get("variants"):
                    mp4s = [
                        v for v in m["video_info"]["variants"]
                        if v.get("content_type") == "video/mp4"
                    ]
                    if mp4s:
                        mp4s.sort(key=lambda v: v.get("bitrate", 0), reverse=True)
                        item["video_url"] = mp4s[0]["url"]
                media.append(item)

            # Quoted tweet
            quoted = None
            qr = result.get("quoted_status_result", {}).get("result")
            if qr and qr.get("legacy"):
                q_user = qr.get("core", {}).get("user_results", {}).get("result", {}).get("legacy", {})
                quoted = {
                    "id": qr["legacy"].get("id_str"),
                    "text": qr["legacy"].get("full_text"),
                    "author": q_user.get("screen_name"),
                }

            tweets.append({
                "id": legacy.get("id_str", ""),
                "text": legacy.get("full_text", ""),
                "author": user.get("screen_name", "unknown"),
                "author_name": user.get("name", ""),
                "created_at": legacy.get("created_at", ""),
                "url": f"https://x.com/{user.get('screen_name', '_')}/status/{legacy.get('id_str', '')}",
                "favorite_count": legacy.get("favorite_count", 0),
                "retweet_count": legacy.get("retweet_count", 0),
                "bookmark_count": legacy.get("bookmark_count", 0),
                "media": media,
                "urls": [
                    u.get("expanded_url", u.get("url", ""))
                    for u in legacy.get("entities", {}).get("urls", [])
                ],
                "hashtags": [
                    h.get("text", "") for h in legacy.get("entities", {}).get("hashtags", [])
                ],
                "quoted_tweet": quoted,
                "lang": legacy.get("lang", ""),
            })

    return tweets


def _ingest_x_tweets(data: list[dict], source: Path, entries_dir: Path) -> list[Path]:
    """Convert X/Twitter tweet objects into individual markdown entries."""
    entries_dir.mkdir(parents=True, exist_ok=True)
    new_entries = []

    for tweet in data:
        tweet_id = tweet.get("id", "")
        if not tweet_id:
            continue

        entry_name = f"x-{tweet_id}.md"
        entry_path = entries_dir / entry_name
        if entry_path.exists():
            continue

        author = tweet.get("author", "unknown")
        author_name = tweet.get("author_name", "")
        text = tweet.get("text", "")
        created = tweet.get("created_at", "")
        url = tweet.get("url", "")
        hashtags = tweet.get("hashtags", [])

        # Build markdown content
        lines = [
            f"---",
            f"source: {source.name}",
            f"ingested: {datetime.now().isoformat()}",
            f"type: x-tweet",
            f"tweet_id: {tweet_id}",
            f"author: {author}",
            f"created_at: {created}",
            f"---",
            f"",
            f"# Tweet by @{author}" + (f" ({author_name})" if author_name else ""),
            f"",
            f"> {text}",
            f"",
            f"- **Date**: {created}",
            f"- **Link**: {url}",
        ]

        if tweet.get("favorite_count"):
            lines.append(f"- **Likes**: {tweet['favorite_count']}")
        if tweet.get("retweet_count"):
            lines.append(f"- **Retweets**: {tweet['retweet_count']}")

        # Media
        media = tweet.get("media", [])
        if media:
            lines.append(f"- **Media**: {len(media)} attachment(s)")
            for m in media:
                lines.append(f"  - [{m.get('type', 'media')}]({m.get('url', '')})")

        # URLs
        urls = tweet.get("urls", [])
        if urls:
            lines.append(f"- **Links**:")
            for u in urls:
                lines.append(f"  - {u}")

        # Hashtags
        if hashtags:
            lines.append(f"- **Tags**: {', '.join('#' + h for h in hashtags)}")

        # Quoted tweet
        quoted = tweet.get("quoted_tweet")
        if quoted:
            lines.extend([
                f"",
                f"**Quoting @{quoted.get('author', '?')}**:",
                f"> {quoted.get('text', '')}",
            ])

        lines.append("")
        entry_path.write_text("\n".join(lines))
        new_entries.append(entry_path)

    return new_entries
