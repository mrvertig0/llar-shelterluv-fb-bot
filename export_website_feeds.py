import datetime
import json
from post_pets import get_all_animals, format_age, TARGET_STATUS

# Update these to match the exact Status string(s) you use in Shelterluv for Fospice pets
FOSPICE_STATUSES = {"Hospice Foster (Fospice)"}

ADOPT_URL = "https://www.longleafanimalrescue.org/adopt"
SPONSOR_URL = "https://new.shelterluv.com/campaigns/PINE/hospice-and-sanctuary-fund"


def serialize_pet(pet, is_fospice=False):
    cover = (pet.get("CoverPhoto") or "").strip()
    raw_photos = pet.get("Photos") or []

    # Build a clean, deduplicated list with the CoverPhoto first
    photos = []
    if cover:
        photos.append(cover)
    for url in raw_photos:
        clean_url = (url or "").strip()
        if clean_url and clean_url not in photos:
            photos.append(clean_url)

    return {
        "id": str(pet.get("ID", "")),
        "name": (pet.get("Name") or "Unknown").strip(),
        "species": (pet.get("Type") or "").strip(),
        "breed": (pet.get("Breed") or "").strip(),
        "age": format_age(pet.get("Age")),
        "sex": (pet.get("Sex") or "").strip(),
        "weight_lbs": str(pet.get("CurrentWeightPounds") or "").strip(),
        "status": (pet.get("Status") or "").strip(),
        "photo": cover,
        "photos": photos,
        "bio": (pet.get("Description") or "").strip(),
        "cta_url": SPONSOR_URL if is_fospice else ADOPT_URL,
    }


def write_feed(filename, pets):
    payload = {
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
        "count": len(pets),
        "pets": pets,
    }
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"Wrote {len(pets)} pets to {filename}")


def main():
    animals = get_all_animals()
    adoptables = []
    fospice = []

    for pet in animals:
        status = (pet.get("Status") or "").strip()
        if status == TARGET_STATUS:
            adoptables.append(serialize_pet(pet, is_fospice=False))
        elif status in FOSPICE_STATUSES:
            fospice.append(serialize_pet(pet, is_fospice=True))

    write_feed("adoptables.json", adoptables)
    write_feed("fospice.json", fospice)


if __name__ == "__main__":
    main()
