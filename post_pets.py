import datetime
import json
import os
import requests

SHELTERLUV_API_KEY = os.environ["SHELTERLUV_API_KEY"]
FB_PAGE_ID = os.environ["FB_PAGE_ID"]
FB_PAGE_TOKEN = os.environ["FB_PAGE_TOKEN"]
SLACK_WEBHOOK_URL = os.environ.get("SLACK_WEBHOOK_URL", "")
SLACK_ADOPTION_WEBHOOK_URL = os.environ.get("SLACK_ADOPTION_WEBHOOK_URL", "")
BSKY_HANDLE = os.environ.get("BSKY_HANDLE", "")
BSKY_APP_PASSWORD = os.environ.get("BSKY_APP_PASSWORD", "")
SKIP_SLACK = os.environ.get("SKIP_SLACK", "false").lower() == "true"

TARGET_STATUS = "Available In-Foster"
ADOPTED_STATUS = "Healthy in Home"
STATE_FILE = "state.json"
BLOG_FILE = "blog_posts.json"
MAX_BLOG_POSTS = 100
ADOPT_BASE_URL = "https://www.longleafanimalrescue.org/adopt"


def get_pet_share_url(pet_id):
    clean_id = str(pet_id or "").strip()
    return f"{ADOPT_BASE_URL}#{clean_id}" if clean_id else ADOPT_BASE_URL


def load_state():
    if not os.path.exists(STATE_FILE):
        return {"posted_available": [], "announced_adopted": []}
    with open(STATE_FILE, "r") as f:
        return json.load(f)


def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def load_blog_posts():
    if not os.path.exists(BLOG_FILE):
        return {"updated_at": "", "posts": []}
    with open(BLOG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def append_blog_post(post):
    data = load_blog_posts()
    posts = data.get("posts", [])
    # Avoid duplicate post IDs
    if any(p.get("id") == post["id"] for p in posts):
        return
    posts.insert(0, post)
    posts = posts[:MAX_BLOG_POSTS]
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
    payload = {"updated_at": now_iso, "posts": posts}
    with open(BLOG_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"[Blog updated] Added: {post['title']}")


def send_slack(text, webhook_url=None):
    if SKIP_SLACK:
        print(f"[Slack muted for test run] {text}")
        return
    url = webhook_url or SLACK_WEBHOOK_URL
    if not url:
        print(f"[Slack skipped] {text}")
        return
    resp = requests.post(url, json={"text": text}, timeout=15)
    resp.raise_for_status()


def post_to_bluesky(text, image_url=None, alt_text="Pet from Longleaf Animal Rescue"):
    if not BSKY_HANDLE or not BSKY_APP_PASSWORD:
        print("[Bluesky skipped] Missing credentials.")
        return

    auth = requests.post(
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": BSKY_HANDLE, "password": BSKY_APP_PASSWORD},
        timeout=15,
    )
    auth.raise_for_status()
    session = auth.json()
    token = session["accessJwt"]
    did = session["did"]
    headers = {"Authorization": f"Bearer {token}"}

    embed = None
    if image_url:
        img_resp = requests.get(image_url, timeout=20)
        img_resp.raise_for_status()
        content_type = img_resp.headers.get("Content-Type", "image/jpeg")
        blob_resp = requests.post(
            "https://bsky.social/xrpc/com.atproto.repo.uploadBlob",
            headers={**headers, "Content-Type": content_type},
            data=img_resp.content,
            timeout=30,
        )
        blob_resp.raise_for_status()
        blob = blob_resp.json()["blob"]
        embed = {
            "$type": "app.bsky.embed.images",
            "images": [{"image": blob, "alt": alt_text}],
        }

    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
    record = {
        "$type": "app.bsky.feed.post",
        "text": text[:300],
        "createdAt": now_iso,
    }
    if embed:
        record["embed"] = embed

    post
