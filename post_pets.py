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
    details = build_pet_details(pet)
    lines = [f"Available for adoption: {name}!"]
    if details:
        lines.append(" | ".join(details))
    lines.append("Apply: https://www.longleafanimalrescue.org/adopt")
    return "\n\n".join(lines)[:300]


def stage_facebook_draft(pet):
    name = pet.get("Name", "Meet our newest foster!")
    details = build_pet_details(pet)
    description = (pet.get("Description") or "").strip()
    photo_url = (pet.get("CoverPhoto") or "").strip()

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
    print(f"Successfully staged draft for {name} (ID: {pet.get('ID')}, Post ID: {feed_resp.json().get('id')})")
    return has_bio


def main():
    state = load_state()
    updated = False
    animals = get_all_animals()
    print(f"Fetched {len(animals)} total animals from Shelterluv.")

    for pet in animals:
        pet_id = str(pet.get("ID", ""))
        name = pet.get("Name", "Unknown")
        status = pet.get("Status", "")
        photo = (pet.get("CoverPhoto") or "").strip()

        # 1. Newly Available In-Foster pets -> Meta Draft + Bluesky (no bio) + Slack
        if status == TARGET_STATUS and pet_id not in state["posted_available"]:
            if not photo:
                print(f"Skipping {name} ({pet_id}): missing cover photo.")
                send_slack(
                    f":warning: *{name}* (ID: `{pet_id}`) was set to *{TARGET_STATUS}*, but is missing a cover photo. Add a photo in Shelterluv to stage a Facebook draft!"
                )
                continue

            try:
                has_bio = stage_facebook_draft(pet)
                state["posted_available"].append(pet_id)
                updated = True

                # Auto-post concise no-bio version to Bluesky
                try:
                    bsky_text = build_bluesky_available_text(pet)
                    post_to_bluesky(bsky_text, image_url=photo, alt_text=f"{name}, adoptable pet from Longleaf Animal Rescue")
                except Exception as be:
                    print(f"Bluesky post failed for {name} ({pet_id}): {be}")

                bio_note = (
                    "Includes unreviewed foster bio."
                    if has_bio
                    else "No foster bio included yet."
                )
                send_slack(
                    f":memo: *Facebook Draft Ready:* *{name}* (ID: `{pet_id}`) is now *{TARGET_STATUS}* "
                    f"and has been staged in Meta Business Suite Drafts.\n"
                    f"• Check photo (make sure it's not a shelter intake shot)\n"
                    f"• {bio_note}\n"
                    f"Review & publish in Meta Business Suite → Content → Drafts."
                )
            except Exception as e:
                print(f"Failed to stage draft for {pet_id}: {e}")
                send_slack(f":x: Failed to stage Facebook draft for *{name}* (ID: `{pet_id}`): `{e}`")

        # 2. Newly Adopted pets (Healthy in Home) -> #all-longleaf-animal-rescue Slack + Bluesky
        elif status == ADOPTED_STATUS and pet_id not in state["announced_adopted"]:
            send_slack(
                f":tada: *ADOPTED!* *{name}* has officially found their forever home! :house_with_garden:",
                webhook_url=SLACK_ADOPTION_WEBHOOK_URL,
            )
            try:
                post_to_bluesky(
                    f"ADOPTED! {name} from Longleaf Animal Rescue has officially found their forever home!",
                    image_url=photo or None,
                    alt_text=f"{name}, recently adopted from Longleaf Animal Rescue",
                )
            except Exception as be:
                print(f"Bluesky adoption post failed for {name} ({pet_id}): {be}")

            print(f"[Announced adoption] {name} (ID: {pet_id})")
            state["announced_adopted"].append(pet_id)
            updated = True

    if updated:
        save_state(state)


if __name__ == "__main__":
    main()
