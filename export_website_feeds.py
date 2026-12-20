import datetime
import json
from post_pets import get_all_animals, format_age, TARGET_STATUS

# Exact Shelterluv status strings
FOSPICE_STATUSES = {"Hospice Foster (Fospice)"}
ADOPTED_STATUSES = {"Healthy in Home", "Adopted"}
STATS_YEAR = 2027

# Species-specific adoption application URLs
DOG_ADOPT_URL = "https://new.shelterluv.com/matchme/adopt/PINE/Dog"
CAT_ADOPT_URL = "https://new.shelterluv.com/matchme/adopt/PINE/Cat"
FALLBACK_ADOPT_URL = "https://www.longleafanimalrescue.org/adopt"
SPONSOR_URL = "https://new.shelterluv.com/campaigns/PINE/hospice-and-sanctuary-fund"


def get_adopt_url(species):
    s = (species or "").strip().lower()
    if "dog" in s or "canine" in s or "pup" in s:
        return DOG_ADOPT_URL
    if "cat" in s or "feline" in s or "kit" in s:
        return CAT_ADOPT_URL
    return FALLBACK_ADOPT_URL


def extract_photos(pet):
    cover = (pet.get("CoverPhoto") or "").strip()
    raw_photos = pet.get("Photos") or []
    photos = []

    if cover:
        photos.append(cover)

    for item in raw_photos:
        url = ""
        if isinstance(item, str):
            url = item.strip()
        elif isinstance(item, dict):
            url = (
                item.get("url")
                or item.get("Url")
                or item.get("URL")
                or item.get("Photo")
                or ""
            ).strip()

        if url and url not in photos:
            photos.append(url)

    return cover, photos


def serialize_pet(pet, is_fospice=False):
    species = (pet.get("Type") or pet.get("Species") or "").strip()
    cover, photos = extract_photos(pet)

    return {
        "id": str(pet.get("ID", "")),
        "name": (pet.get("Name") or "Unknown").strip(),
        "species": species,
        "breed": (pet.get("Breed") or "").strip(),
        "age": format_age(pet.get("Age")),
        "sex": (pet.get("Sex") or "").strip(),
        "weight_lbs": str(pet.get("CurrentWeightPounds") or "").strip(),
        "status": (pet.get("Status") or "").strip(),
        "photo": cover or (photos[0] if photos else ""),
        "photos": photos,
        "bio": (pet.get("Description") or "").strip(),
        "cta_url": SPONSOR_URL if is_fospice else get_adopt_url(species),
    }


def count_adopted_in_year(animals, year=STATS_YEAR):
    start_ts = int(datetime.datetime(year, 1, 1, tzinfo=datetime.timezone.utc).timestamp())
    end_ts = int(datetime.datetime(year + 1, 1, 1, tzinfo=datetime.timezone.utc).timestamp())
    count = 0

    for pet in animals:
        status = (pet.get("Status") or "").strip()
        if status not in ADOPTED_STATUSES:
            continue

        ts = pet.get("LastUpdatedUnixTime") or 0
        try:
            ts = int(ts)
        except (TypeError, ValueError):
            ts = 0

        if start_ts <= ts < end_ts:
            count += 1

    return count


def write_feed(filename, pets):
    payload = {
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
        "count": len(pets),
        "pets": pets,
    }
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"Wrote {len(pets)} pets to {filename}")


def write_stats(filename, adoptables, fospice, adopted_2027):
    dogs = sum(
        1 for p in adoptables
        if "dog" in p["species"].lower() or "canine" in p["species"].lower() or "pup" in p["species"].lower()
    )
    cats = sum(
        1 for p in adoptables
        if "cat" in p["species"].lower() or "feline" in p["species"].lower() or "kit" in p["species"].lower()
    )
    payload = {
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
        "dogs_available": dogs,
        "cats_available": cats,
        "fospice_count": len(f
def write_stats(filename, adoptables, fospice, adopted_2027):
    dogs = sum(
        1 for p in adoptables
        if "dog" in p["species"].lower() or "canine" in p["species"].lower() or "pup" in p["species"].lower()
    )
    cats = sum(
        1 for p in adoptables
        if "cat" in p["species"].lower() or "feline" in p["species"].lower() or "kit" in p["species"].lower()
    )
    payload = {
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
        "dogs_available": dogs,
        "cats_available": cats,
        "fospice_count": len(fospice),
        "total_in_care": len(adoptables) + len(fospice),
        "adopted_2027": adopted_2027,
    }
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"Wrote stats to {filename}: {payload}")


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

    adopted_2027 = count_adopted_in_year(animals, STATS_YEAR)
    write_stats("stats.json", adoptables, fospice, adopted_2027)


if __name__ == "__main__":
    main()
