"""Harvest X/Twitter bookmarks and likes from your actual Chrome browser.

Uses AppleScript to inject JavaScript into your real Chrome — reads tweet
data directly from the rendered DOM. No fetch interception needed (X.com
pre-caches fetch references, making interception unreliable).

One-time setup:
  Chrome → View → Developer → Allow JavaScript from Apple Events ✓

Usage:
  mxlm harvest x             Capture bookmarks
  mxlm harvest x --likes     Capture bookmarks + likes
  mxlm harvest x --path f    Parse pre-exported JSON/HAR (no browser)
"""

import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

DESCRIPTION = "X/Twitter bookmarks and likes from your real Chrome"

# JavaScript: extract all tweet data from visible DOM, scroll, repeat.
# Runs as a single self-contained script that returns when done.
EXTRACT_AND_SCROLL_JS = r"""
window.__mxlm_result = [];
window.__mxlm_done = false;
setTimeout(async () => {
    const seen = new Set();
    const allTweets = [];

    function extractVisible() {
        const articles = document.querySelectorAll('article');
        let newCount = 0;
        articles.forEach(a => {
            const timeEl = a.querySelector('time');
            const datetime = timeEl ? timeEl.getAttribute('datetime') : '';

            // Get tweet permalink (contains /status/ID)
            const links = a.querySelectorAll('a[role="link"]');
            let tweetUrl = '';
            let tweetId = '';
            for (const link of links) {
                const href = link.getAttribute('href') || '';
                const match = href.match(/\/(\w+)\/status\/(\d+)/);
                if (match) {
                    tweetUrl = 'https://x.com' + href;
                    tweetId = match[2];
                    break;
                }
            }

            if (!tweetId || seen.has(tweetId)) return;
            seen.add(tweetId);
            newCount++;

            // Author info
            const userNameEl = a.querySelector('[data-testid="User-Name"]');
            let authorName = '';
            let authorHandle = '';
            if (userNameEl) {
                const spans = userNameEl.querySelectorAll('span');
                for (const s of spans) {
                    const t = s.textContent.trim();
                    if (t.startsWith('@')) { authorHandle = t.substring(1); break; }
                }
                authorName = spans[0] ? spans[0].textContent.trim() : '';
            }

            // Tweet text - get all text content after the user info area
            let text = '';
            const textDiv = a.querySelector('[data-testid="tweetText"]');
            if (textDiv) {
                text = textDiv.textContent;
            } else {
                // Fallback: grab the article text minus the header/footer
                text = a.innerText.substring(0, 500);
            }

            // Media
            const images = Array.from(a.querySelectorAll('img[src*="pbs.twimg.com/media"]'))
                .map(img => img.src);

            // Engagement metrics from aria-labels
            let likes = 0, retweets = 0, replies = 0;
            const groups = a.querySelectorAll('[role="group"]');
            groups.forEach(g => {
                const label = g.getAttribute('aria-label') || '';
                const lm = label.match(/(\d+)\s+lik/i);
                const rm = label.match(/(\d+)\s+repost/i);
                const cm = label.match(/(\d+)\s+repl/i);
                if (lm) likes = parseInt(lm[1]);
                if (rm) retweets = parseInt(rm[1]);
                if (cm) replies = parseInt(cm[1]);
            });

            allTweets.push({
                id: tweetId,
                text: text,
                author: authorHandle || 'unknown',
                author_name: authorName,
                created_at: datetime,
                url: tweetUrl,
                favorite_count: likes,
                retweet_count: retweets,
                reply_count: replies,
                media: images.map(u => ({type: 'photo', url: u})),
                urls: [],
                hashtags: [],
                quoted_tweet: null,
                lang: ''
            });
        });
        return newCount;
    }

    // Initial extract
    extractVisible();

    // Scroll and extract loop
    let stalls = 0;
    while (stalls < 6) {
        window.scrollBy(0, 800);
        await new Promise(r => setTimeout(r, 1800));
        const found = extractVisible();
        if (found === 0) {
            stalls++;
        } else {
            stalls = 0;
        }
    }

    window.__mxlm_result = allTweets;
    window.__mxlm_done = true;
}, 0);
'started';
"""


def source_exists() -> bool:
    return True


def harvest(
    entries_dir: Path,
    path: str | None = None,
    setup: bool = False,
    login: bool = False,
    likes: bool = False,
    verbose: bool = False,
) -> list[Path]:
    if path:
        return _parse_export_file(Path(path).expanduser(), entries_dir, verbose)

    if setup or login:
        _show_setup()
        return []

    if not _chrome_running():
        print("  Chrome is not running. Open Chrome and log in to x.com first.")
        return []

    if not _test_applescript_js():
        print("  Cannot execute JavaScript in Chrome.")
        print("")
        print("  One-time setup needed:")
        print("    Chrome → View → Developer → Allow JavaScript from Apple Events")
        return []

    all_entries = []

    # Bookmarks
    print("  Capturing bookmarks...")
    tweets = _capture_page("https://x.com/i/bookmarks", verbose)
    if tweets:
        entries = _save_tweets(tweets, entries_dir, "x-bookmark", verbose)
        all_entries.extend(entries)
        print(f"  {len(entries)} bookmark entries saved")
    else:
        print("  No bookmarks found")

    # Likes
    if likes:
        username = _detect_username(verbose)
        if username:
            print(f"  Capturing likes for @{username}...")
            like_tweets = _capture_page(f"https://x.com/{username}/likes", verbose)
            if like_tweets:
                entries = _save_tweets(like_tweets, entries_dir, "x-like", verbose)
                all_entries.extend(entries)
                print(f"  {len(entries)} like entries saved")
        else:
            print("  Could not detect X username for likes page")

    return all_entries


# --- AppleScript helpers ---


def _chrome_js(js: str, timeout: int = 30) -> str:
    """Execute JavaScript in Chrome's active tab via AppleScript using Python for proper escaping."""
    escaped = js.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    script = f'''tell application "Google Chrome" to execute front window's active tab javascript "{escaped}"'''
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True, text=True, timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return result.stdout.strip()


def _chrome_running() -> bool:
    result = subprocess.run(["pgrep", "-x", "Google Chrome"], capture_output=True)
    return result.returncode == 0


def _test_applescript_js() -> bool:
    try:
        result = _chrome_js("'mxlm_ok'")
        return "mxlm_ok" in result
    except Exception:
        return False


def _show_setup():
    print("  Setup for X/Twitter harvesting:")
    print("")
    print("  1. Open Chrome and log in to x.com")
    print("  2. Enable JS from Apple Events (one time):")
    print("     Chrome → View → Developer → Allow JavaScript from Apple Events")
    print("  3. Run: mxlm harvest x")


# --- Core capture ---


def _capture_page(url: str, verbose: bool) -> list[dict]:
    """Open URL in Chrome, scroll through it extracting tweets from the DOM."""
    import subprocess

    # Open new tab
    open_script = f'''tell application "Google Chrome"
        activate
        tell front window
            make new tab with properties {{URL:"{url}"}}
        end tell
    end tell'''
    subprocess.run(["osascript", "-e", open_script], capture_output=True, timeout=10)

    if verbose:
        print(f"    Opened {url}")

    # Wait for page load
    time.sleep(6)

    # Inject the extract-and-scroll script (runs async via setTimeout)
    try:
        result = _chrome_js(EXTRACT_AND_SCROLL_JS, timeout=15)
        if verbose:
            print(f"    Script injected: {result}")
    except Exception as e:
        if verbose:
            print(f"    Injection error: {e}")
        _close_tab()
        return []

    # Poll for completion
    if verbose:
        print("    Scrolling and extracting...")

    for i in range(120):  # Max ~4 minutes
        time.sleep(2)
        try:
            done = _chrome_js("String(window.__mxlm_done === true)")
            if "true" in done:
                break
            if verbose and i % 5 == 0:
                count = _chrome_js("String(window.__mxlm_result ? window.__mxlm_result.length : 0)")
                print(f"    ... {count} tweets found so far")
        except Exception:
            pass

    # Extract results in chunks
    try:
        total_str = _chrome_js("String(window.__mxlm_result ? window.__mxlm_result.length : 0)")
        total = int(total_str)
    except (ValueError, RuntimeError):
        total = 0

    if verbose:
        print(f"    Extraction complete: {total} tweets")

    if total == 0:
        _close_tab()
        return []

    all_tweets = []
    # Extract in batches of 10 to avoid AppleScript string limits
    batch_size = 10
    for start in range(0, total, batch_size):
        try:
            chunk_js = f"JSON.stringify(window.__mxlm_result.slice({start}, {start + batch_size}))"
            chunk_str = _chrome_js(chunk_js, timeout=30)
            if chunk_str and chunk_str != "missing value":
                tweets = json.loads(chunk_str)
                all_tweets.extend(tweets)
        except (json.JSONDecodeError, RuntimeError) as e:
            if verbose:
                print(f"    Error extracting batch at {start}: {e}")

    if verbose:
        print(f"    Retrieved {len(all_tweets)} tweets")

    _close_tab()
    return all_tweets


def _close_tab():
    try:
        subprocess.run(["osascript", "-e",
            'tell application "Google Chrome" to tell front window to close active tab'],
            capture_output=True, timeout=5)
    except Exception:
        pass


def _detect_username(verbose: bool) -> str | None:
    """Detect X username from Chrome."""
    open_script = '''tell application "Google Chrome"
        tell front window
            make new tab with properties {URL:"https://x.com/home"}
        end tell
    end tell'''
    subprocess.run(["osascript", "-e", open_script], capture_output=True, timeout=10)
    time.sleep(4)

    try:
        username = _chrome_js(
            r"(document.querySelector('a[data-testid=\"AppTabBar_Profile_Link\"]')"
            r"|| {}).getAttribute('href')?.replace('/', '') || ''"
        )
        username = username.strip()
        if username and username != "missing value" and len(username) <= 15:
            _close_tab()
            return username
    except Exception as e:
        if verbose:
            print(f"    Username detection error: {e}")

    _close_tab()
    return None


# --- Save and parse ---


def _save_tweets(tweets: list[dict], entries_dir: Path, prefix: str, verbose: bool) -> list[Path]:
    from ..ingest import _ingest_x_tweets
    source = Path(f"{prefix}-{datetime.now().strftime('%Y%m%d')}.json")
    return _ingest_x_tweets(tweets, source, entries_dir)


def _parse_export_file(path: Path, entries_dir: Path, verbose: bool) -> list[Path]:
    from ..ingest import ingest_file
    return ingest_file(path, entries_dir)
