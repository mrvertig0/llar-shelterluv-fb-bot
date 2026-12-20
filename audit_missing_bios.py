import os
from post_pets import get_all_animals, send_slack, TARGET_STATUS

SLACK_WEBHOOK_URL = os.environ.get("SLACK_WEBHOOK_URL", "")


def main():
    animals = get_all_animals()
    missing_bios = []
    missing_photos = []

    for pet in animals:
        if pet.get("Status") != TARGET_STATUS:
            continue

        pet_id = str(pet.get("ID", ""))
        name = pet.get("Name", "Unknown")
        description = (pet.get("Description") or "").strip()
        photo = (pet.get("CoverPhoto") or "").strip()

        if not description:
            missing_bios.append(f"• *{name}* (ID: `{pet_id}`)")
        if not photo:
            missing_photos.append(f"• *{name}* (ID: `{pet_id}`)")

    if not missing_bios and not missing_photos:
        print("All Available In-Foster pets have bios and cover photos!")
        return

    lines = [":clipboard: *Weekly Foster Bio Check (Available In-Foster)*"]

    if missing_bios:
        lines.append(f"\n*Missing Bio ({len(missing_bios)}):*")
        lines.extend(missing_bios)

    if missing_photos:
        lines.append(f"\n*Missing Cover Photo ({len(missing_photos)}):*")
        lines.extend(missing_photos)

    lines.append("\nAdd these in Shelterluv so profiles are ready for adopters!")

    message = "\n".join(lines)
    print(message)
    send_slack(message, webhook_url=SLACK_WEBHOOK_URL)


if __name__ == "__main__":
    main()
