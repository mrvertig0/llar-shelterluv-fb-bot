import datetime
import json
import os
import re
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


def extract_url_facets(text):
    facets = []
    # Matches http/https URLs in the post text using UTF-8 byte offsets
    for match in re.finditer(r"https?://[^\s]+", text):
        url = match.group(0).rstrip(".,!?;:")
        start = len(text[: match.start()].encode("utf-8"))
        end = start + len(url.encode("utf-8"))
        facets.append(
            {
                "index": {"byteStart": start, "byteEnd": end},
                "features": [{"$type": "app.bsky.richtext.facet#link", "uri": url}],
            }
        )
    return facets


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
    post_text = text[:300]
    record = {
        "$type": "app.bsky.feed.post",
        "text": post_text,
        "createdAt": now_iso,
    }
    facets = extract_url_facets(post_text)
    if facets:
        record["facets"] = facets
    if embed:
        record["embed"] = embed

    post_resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.repo.createRecord",
        headers=headers,
        json={"repo": did, "collection": "app.bsky.feed.post", "record": record},
        timeout=20,
    )
    post_resp.raise_for_status()
    print(f"[Bluesky posted] {post_text[:60]}...")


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
    header = f"Available for adoption: {name}!"
    footer = f"Apply: {share_url}"
    details = " | ".join(build_pet_details(pet))

    # Reserve room for header, footer, and blank lines so the link is never cut off
    max_details_len = 300 - len(header) - len(footer) - 4
    if details and max_details_len > 10:
        if len(details) > max_details_len:
            details = details[: max_details_len - 3].rstrip() + "..."
        return f"{header}\n\n{details}\n\n{footer}"
    return f"{header}\n\n{footer}"[:300]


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

    photo_endpoint = f"https://graph.facebook.com/v27.0/{FB_PAGE_ID}/photos"
    photo_payload = {
        "url": photo_url,
        "published": "false",
        "access_token": FB_PAGE_TOKEN,
    }
    photo_resp = requests.post(photo_endpoint, data=photo_payload, timeout=30)
    photo_resp.raise_for_status()
    media_fbid = photo_resp.json()["id"]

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
    today_iso = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")

    for pet in animals:
        pet_id = str(pet.get("ID", ""))
        name = pet.get("Name", "Unknown")
        status = pet.get("Status", "")
        photo = (pet.get("CoverPhoto") or "").strip()
        description = (pet.get("Description") or "").strip()
        share_url = get_pet_share_url(pet_id)

        # 1. Newly Available In-Foster pets -> Meta Draft + Bluesky + Slack + Feed Post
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

                details = build_pet_details(pet)
                body_parts = []
                if details:
                    body_parts.append(" | ".join(details))
                if description:
                    body_parts.append(description)
                else:
                    body_parts.append(f"{name} is now available for adoption in the Triangle Region of North Carolina. Check out our Adopt page to learn more and apply.")

                append_blog_post({
                    "id": f"available-{pet_id}",
                    "category": "New Arrivals",
                    "title": f"Meet {name}: Now Available for Adoption!",
                    "date": today_iso,
                    "image": photo,
                    "summary": body_parts[0][:160],
                    "body": "\n\n".join(body_parts),
                    "cta_label": f"Meet {name}",
                    "cta_url": share_url,
                })

                try:
                    bsky_text = build_bluesky_available_text(pet)
                    post_to_bluesky(bsky_text, image_url=photo, alt_text=f"{name}, adoptable pet from Longleaf Animal Rescue")
                except Exception as be:
                    print(f"Bluesky post failed for {name} ({pet_id}): {be}")

                bio_note = "Includes unreviewed foster bio." if has_bio else "No foster bio included yet."
                send_slack(
                    f":memo: *Facebook Draft Ready:* *{name}* (ID: `{pet_id}`) is now *{TARGET_STATUS}* "
                    f"and has been staged in Meta Business Suite Drafts.\n"
                    f"• Direct link: {share_url}\n"
                    f"• Check photo (make sure it's not a shelter intake shot)\n"
                    f"• {bio_note}\n"
                    f"Review & publish in Meta Business Suite → Content → Drafts."
                )
            except Exception as e:
                print(f"Failed to stage draft for {pet_id}: {e}")
                send_slack(f":x: Failed to stage Facebook draft for *{name}* (ID: `{pet_id}`): `{e}`")

        # 2. Newly Adopted pets -> Slack + Bluesky + Feed Post
        elif status == ADOPTED_STATUS and pet_id not in state["announced_adopted"]:
            send_slack(
                f":tada: *ADOPTED!* *{name}* has officially found their forever home! :house_with_garden:",
                webhook_url=SLACK_ADOPTION_WEBHOOK_URL,
            )

            append_blog_post({
                "id": f"adopted-{pet_id}",
                "category": "Happy Tails",
                "title": f"Happy Tails: {name} Has Found a Forever Home!",
                "date": today_iso,
                "image": photo,
                "summary": f"Congratulations to {name} and their new family in the Triangle Region of North Carolina.",
                "body": f"{name} has officially been adopted and is settling into their forever home! Thank you to everyone who fostered, cared for, and cheered on {name} along the way.",
                "cta_label": "See More Adoptable Pets",
                "cta_url": ADOPT_BASE_URL,
            })

            try:
                post_to_bluesky(
                    f"ADOPTED! {name} from Longleaf Animal Rescue has officially found their forever home!\n\nSee more adoptable pets: {ADOPT_BASE_URL}",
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
