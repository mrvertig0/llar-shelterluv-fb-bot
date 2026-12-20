import datetime
from post_pets import get_all_animals, append_blog_post, TARGET_STATUS

FOSPICE_STATUSES = {"Hospice Foster (Fospice)"}
ADOPTED_STATUSES = {"Healthy in Home", "Adopted"}


def get_previous_month_range():
    today = datetime.datetime.now(datetime.timezone.utc)
    first_of_this_month = datetime.datetime(today.year, today.month, 1, tzinfo=datetime.timezone.utc)
    last_of_prev_month = first_of_this_month - datetime.timedelta(seconds=1)
    first_of_prev_month = datetime.datetime(last_of_prev_month.year, last_of_prev_month.month, 1, tzinfo=datetime.timezone.utc)
    return first_of_prev_month, first_of_this_month


def main():
    animals = get_all_animals()
    start_dt, end_dt = get_previous_month_range()
    start_ts = int(start_dt.timestamp())
    end_ts = int(end_dt.timestamp())
    month_label = start_dt.strftime("%B %Y")
    post_id = f"recap-{start_dt.strftime('%Y-%m')}"

    adopted_last_month = 0
    dogs_available = 0
    cats_available = 0
    fospice_count = 0

    for pet in animals:
        status = (pet.get("Status") or "").strip()
        species = (pet.get("Type") or pet.get("Species") or "").strip().lower()

        if status == TARGET_STATUS:
            if "dog" in species or "canine" in species or "pup" in species:
                dogs_available += 1
            elif "cat" in species or "feline" in species or "kit" in species:
                cats_available += 1
        elif status in FOSPICE_STATUSES:
            fospice_count += 1

        if status in ADOPTED_STATUSES:
            try:
                ts = int(pet.get("LastUpdatedUnixTime") or 0)
            except (TypeError, ValueError):
                ts = 0
            if start_ts <= ts < end_ts:
                adopted_last_month += 1

    total_in_care = dogs_available + cats_available + fospice_count
    body = (
        f"Here is a look back at our rescue impact for {month_label} across the Triangle Region of North Carolina:\n\n"
        f"• Adoptions Completed in {month_label}: {adopted_last_month}\n"
        f"• Dogs Currently Available: {dogs_available}\n"
        f"• Cats Currently Available: {cats_available}\n"
        f"• Sanctuary & Hospice Pets in Care: {fospice_count}\n"
        f"• Total Animals Currently in Care: {total_in_care}\n\n"
        f"Thank you to our fosters, adopters, donors, and volunteers for making every single one of these lives possible."
    )

    append_blog_post({
        "id": post_id,
        "category": "Monthly Recaps",
        "title": f"{month_label} Rescue Recap",
        "date": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
        "image": "",
        "summary": f"{adopted_last_month} adoptions completed in {month_label}, with {total_in_care} animals currently in care.",
        "body": body,
        "cta_label": "Support Our Mission",
        "cta_url": "https://new.shelterluv.com/campaigns/PINE/hospice-and-sanctuary-fund",
    })


if __name__ == "__main__":
    main()
