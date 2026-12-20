import datetime
import json
import os
import requests

SHELTERLUV_API_KEY = os.environ["SHELTERLUV_API_KEY"]

AVAILABLE_STATUS = "Available In-Foster"
MEDICAL_STATUS = "Unavailable In-Foster (Medical)"
FOSPICE_STATUSES = {
    "Sanctuary",
    "Hospice",
    "Fospice",
    "Available - Sanctuary/Hospice",
}
OUTCOME_STATUSES = {
    "",
    "Healthy in Home",
    "Adopted",
    "Deceased",
    "Transferred Out",
    "Return to Owner",
}

ADOPTABLES_FILE = "adoptables.json"
FOSPICE_FILE = "fospice.json"
STATS_FILE = "stats.json"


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


def detect_species(pet):
    raw = (
        pet.get("Species")
        or pet.get("Type")
        or pet.get("AnimalType")
        or ""
    ).strip().lower()
    if "dog" in raw or "canine" in raw:
        return "Dog"
    if "cat" in raw or "feline" in raw:
        return "Cat"

    # Fallback: infer from Breed if Shelterluv omits or varies Species
    breed = (pet.get("Breed") or "").strip().lower()
    if any(w in breed for w in (
        "shorthair", "longhair", "medium hair", "domestic", "siamese",
        "tabby", "calico", "ragdoll", "maine coon", "persian", "bengal",
    )):
        return "Cat"
    if any(w in breed for w in (
        "terrier", "poodle", "chihuahua", "shih tzu", "corgi", "spaniel",
        "havanese", "dachshund", "pomeranian", "hound", "retriever",
        "shepherd", "pit bull", "yorkie", "beagle", "boxer", "husky",
        "labrador", "pug", "bulldog", "collie", "mix",
    )):
        return "Dog"
    return "Other"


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


def serialize_pet(pet):
    species = detect_species(pet)
    cta_species = species if species in ("Dog", "Cat") else "Dog"

    cover = (pet.get("CoverPhoto") or "").strip()
    raw_photos = pet.get("Photos") or []
    photos = []
    if cover:
        photos.append(cover)
    for p in raw_photos:
        url = p.strip() if isinstance(p, str) else ""
        if url and url not in photos:
            photos.append(url)

    return {
        "id": str(pet.get("ID", "")).strip(),
        "name": (pet.get("Name") or "Unknown").strip(),
        "species": species,
        "breed": (pet.get("Breed") or "").strip(),
        "age": format_age(pet.get("Age")),
        "sex": (pet.get("Sex") or "").strip(),
        "weight_lbs": str(pet.get("CurrentWeightPounds") or "").strip(),
        "status": (pet.get("Status") or "").strip(),
        "photo": cover,
        "photos": photos,
        "bio": (pet.get("Description") or "").strip(),
        "cta_url": f"https://new.shelterluv.com/matchme/adopt/PINE/{cta_species}",
    }


def write_json(path, payload):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)


def main():
    animals = get_all_animals()
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")

    adoptables = []
    fospice = []
    dogs_available = 0
    cats_available = 0
    medical_count = 0
    total_in_care = 0

    for pet in animals:
        status = (pet.get("Status") or "").strip()
        status_lower = status.lower()
        species = detect_species(pet)

        if status not in OUTCOME_STATUSES:
            total_in_care += 1

        if status == AVAILABLE_STATUS or ("available in-foster" in status_lower and "unavailable" not in status_lower):
            adoptables.append(serialize_pet(pet))
            if species == "Dog":
                dogs_available += 1
            elif species == "Cat":
                cats_available += 1
        elif status == MEDICAL_STATUS:
            medical_count += 1
        elif status in FOSPICE_STATUSES or "hospice" in status_lower or "sanctuary" in status_lower:
            fospice.append(serialize_pet(pet))

    write_json(
        ADOPTABLES_FILE,
        {"updated_at": now_iso, "count": len(adoptables), "pets": adoptables},
    )
    write_json(
        FOSPICE_FILE,
        {"updated_at": now_iso, "count": len(fospice), "pets": fospice},
    )

    # Preserve existing adopted_2027 count if already tracked in stats.json
    adopted_2027 = 0
    if os.path.exists(STATS_FILE):
        try:
            with open(STATS_FILE, "r", encoding="utf-8") as f:
                adopted_2027 = json.load(f).get("adopted_2027", 0)
        except Exception:
            pass

    stats = {
        "updated_at": now_iso,
        "total_in_care": total_in_care,
        "dogs_available": dogs_available,
        "cats_available": cats_available,
        "medical_count": medical_count,
        "fospice_count": len(fospice),
        "adopted_2027": adopted_2027,
    }
    write_json(STATS_FILE, stats)
    print(f"Updated feeds: {json.dumps(stats)}")


if __name__ == "__main__":
    main()
