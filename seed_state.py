import json
import os
import requests

SHELTERLUV_API_KEY = os.environ["SHELTERLUV_API_KEY"]
TARGET_STATUS = "Available - In Foster Care"
headers = {"X-Api-Key": SHELTERLUV_API_KEY}

# 1. Grab all currently publishable animals in the target status
r1 = requests.get(
    "https://new.shelterluv.com/api/v1/animals",
    headers=headers,
    params={"status_type": "publishable"},
    timeout=30,
)
r1.raise_for_status()
animals = r1.json().get("animals", [])
posted_available = [
    str(pet["ID"])
    for pet in animals
    if pet.get("Status") == TARGET_STATUS and pet.get("ID")
]

# 2. Grab recent adoption event IDs so Slack won't get flooded later
r2 = requests.get(
    "https://new.shelterluv.com/api/v1/events",
    headers=headers,
    params={"type": "Outcome.Adoption", "limit": 25},
    timeout=30,
)
r2.raise_for_status()
events = r2.json().get("events", [])
announced_adopted = [str(ev["ID"]) for ev in events if ev.get("ID")]

state = {
    "posted_available": posted_available,
    "announced_adopted": announced_adopted,
}
with open("state.json", "w") as f:
    json.dump(state, f, indent=2)

print(
    f"Seeded state.json with {len(posted_available)} available pets "
    f"and {len(announced_adopted)} recent adoptions."
)
