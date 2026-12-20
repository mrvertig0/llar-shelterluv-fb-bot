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

TARGET_STATUS = "Available In-Foster"
ADOPTED_STATUS = "Healthy in Home"
STATE_FILE = "state.json"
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


def send_slack(text, webhook_url=None):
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

    # 1. Authenticate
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

    # 2. Optional image upload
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

    # 3. Publish post (capped at 300 chars)
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
    record = {
        "$type": "app.bsky.feed.post",
        "text": text[:300],
        "createdAt": now_iso,
    }
    if embed:
        record["embed"] = embed

    post_resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.repo.createRecord",
        headers=headers,
        json={"repo": did, "collection": "app.bsky.feed.post", "record": record},
        timeout=20,
    )
    post_resp.raise_for_status()
    print(f"[Bluesky posted] {text[:60]}...")


def get_all_animals():
    url = "https://new.shelterluv.com/api/v1/animals"
    headers = {"X-Api-Key": SHELTERLUV_API_KEY}
    animals = []
    offset = 0
    limit = 100

    while True:
        params = {"limit": limit, "offset": offset}
        resp = requests.get(url, headers=headers, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        batch = data.get("animals", [])
        animals.extend(batch)
        if not data.get("has_more", False) or not batch:
            break
        offset += limit

    return animals


def format_age(age_months):
    if age_months is None:
        return ""
    try:
        total_months = int(age_months)
    except (TypeError, ValueError):
        return ""
    if total_months < 12:
        return f"{total_months} month{'s' if total_months != 1 else ''}"
    years, months = divmod(total_months, 12)
    year_str = f"{years} year{'s' if years != 1 else ''}"
    if months:
        return f"{year_str}, {months} month{'s' if months != 1 else ''}"
    return year_str


def build_pet_details(pet):
    breed = (pet.get("Breed") or "").strip()
    sex = (pet.get("Sex") or "").strip()
    age_str = format_age(pet.get("Age"))
    weight = (pet.get("CurrentWeightPounds") or "").strip()

    details = []
    if breed:
        details.append(f"Breed: {breed}")
    if age_str:
        details.append(f"Age: {age_str}")
    if sex:
        details.append(f"Sex: {sex}")
    if weight:
        details.append(f"Weight: {weight} lbs")
    return details


def build_bluesky_available_text(pet):
    name = pet.get("Name", "Meet our newest foster!")
    share_url = get_pet_share_url(pet.get("ID"))
    details = build_pet_details(pet)
    lines = [f"Available for adoption: {name}!"]
    if details:
        lines.append(" | ".join(details))
    lines.append(f"Apply: {share_url}")
    return "\n\n".join(lines)[:300]


def stage_facebook_draft(pet):
    name = pet.get("Name", "Meet our newest foster!")
    pet_id = pet.get("ID")
    share_url = get_pet_share_url(pet_id)
    details = build_pet_details(pet)
    description = (pet.get("Description") or "").strip()
    photo_url = (pet.get("CoverPhoto") or "").strip()

    caption_parts = [f"Now Available for Adoption: {name}!"]
    if details:
        caption_parts.append("\n".join(details))
    if description:
        caption_parts.append(description)
    caption_parts.append(f"Learn more and apply: {share_url}")

    caption = "\n\n".join(caption_parts)

    # Step 1: Upload photo as an unpublished media asset to get its ID
    photo_endpoint = f"https://graph.facebook.com/v27.0/{FB_PAGE_ID}/photos"
    photo_payload = {
        "url": photo_url,
        "published": "false",
        "access_token": FB_PAGE_TOKEN,
    }
    photo_resp = requests.post(photo_endpoint, data=photo_payload, timeout=30)
    photo_resp.raise_for_status()
    media_fbid = photo_resp.json()["id"]

    # Step 2: Create the actual DRAFT post on /feed attaching that photo
    feed_endpoint = f"https://graph.facebook.com/v27.0/{FB_PAGE_ID}/feed"
    feed_payload = {
        "message": caption,
        "published": "false",
        "unpublished_content_type": "DRAFT",
        "attached_media": json.dumps([{"media_fbid": media_fbid}]),
        "access_token": FB_PAGE_TOKEN,
    }
    feed_resp = requests.post(feed_endpoint, data=feed_payload, timeout=30)
    feed_resp.raise_for_status()

    has_bio = bool(description)
    print(f"Successfully staged draft for {name} (ID: {pet_id}, Post ID: {feed_resp.json().get('id')})")
    return has_bio


def main():
    state = load_state()
    updated = False
    animals = get_all_animals()
    print(f"Fetched {len(animals)} total animals from Shelterluv.")

    for pet in animals:
        pet_id = str(pet.get("ID", ""))
        name = pet.get("Name", "Unknown")
        status
