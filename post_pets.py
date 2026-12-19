import json
import os
import requests

SHELTERLUV_API_KEY = os.environ["SHELTERLUV_API_KEY"]
FB_PAGE_ID = os.environ["FB_PAGE_ID"]
FB_PAGE_TOKEN = os.environ["FB_PAGE_TOKEN"]
SLACK_WEBHOOK_URL = os.environ.get("SLACK_WEBHOOK_URL", "")
SLACK_ADOPTION_WEBHOOK_URL = os.environ.get("SLACK_ADOPTION_WEBHOOK_URL", "")

TARGET_STATUS = "Available In-Foster"
STATE_FILE = "state.json"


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


def get_publishable_pets():
    url = "https://new.shelterluv.com/api/v1/animals"
    headers = {"X-Api-Key": SHELTERLUV_API_KEY}
    params = {"status_type": "publishable"}
    resp = requests.get(url, headers=headers, params=params, timeout=30)
    resp.raise_for_status()
    return resp.json().get("animals", [])


def get_recent_adoptions():
    url = "https://new.shelterluv.com/api/v1/events"
    headers = {"X-Api-Key": SHELTERLUV_API_KEY}
    params = {"type": "Outcome.Adoption", "limit": 25}
    resp = requests.get(url, headers=headers, params=params, timeout=30)
    resp.raise_for_status()
    return resp.json().get("events", [])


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


def stage_facebook_draft(pet):
    name = pet.get("Name", "Meet our newest foster!")
    breed = (pet.get("Breed") or "").strip()
    sex = (pet.get("Sex") or "").strip()
    age_str = format_age(pet.get("Age"))
    weight = (pet.get("CurrentWeightPounds") or "").strip()
    description = (pet.get("Description") or "").strip()
    photo_url = (pet.get("CoverPhoto") or "").strip()

    details = []
    if breed:
        details.append(f"Breed: {breed}")
    if age_str:
        details.append(f"Age: {age_str}")
    if sex:
        details.append(f"Sex: {sex}")
    if weight:
        details.append(f"Weight: {weight} lbs")

    caption_parts = [f"Now Available for Adoption: {name}!"]
    if details:
        caption_parts.append("\n".join(details))
    if description:
        caption_parts.append(description)
    caption_parts.append("Learn more and apply at https://www.longleafanimalrescue.org/adopt")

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
    print(
        f"Successfully staged draft for {name} (ID: {pet.get('ID')}, Post ID: {feed_resp.json().get('id')})"
    )
    return has_bio


def main():
