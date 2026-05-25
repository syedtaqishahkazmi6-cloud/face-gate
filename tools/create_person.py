#!/usr/bin/env python3
"""
tools/create_person.py — Enroll a new person into the recognition database.

Usage:
  python tools/create_person.py \
    --person-id P001 \
    --name "Ali Khan" \
    --card-id "35202-1234567-1" \
    --phone "+92 300 1234567" \
    --pin 1234 \
    --photo "C:/path/to/ali.jpg"
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description="Enroll a person")
    parser.add_argument("--person-id", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--card-id", default="")
    parser.add_argument("--phone", default="")
    parser.add_argument("--pin", default="")
    parser.add_argument("--photo", help="Path to a clear frontal face photo")
    args = parser.parse_args()

    person_dir = ROOT / "data" / "enrolled_people" / args.person_id
    photos_dir = person_dir / "photos"
    photos_dir.mkdir(parents=True, exist_ok=True)

    profile = {
        "person_id": args.person_id,
        "name": args.name,
        "card_id": args.card_id,
        "phone": args.phone,
        "pin": args.pin,
        "active": True,
    }

    if args.photo:
        src = Path(args.photo)
        if not src.exists():
            print(f"ERROR: Photo not found: {src}")
            sys.exit(1)
        dest = photos_dir / src.name
        shutil.copy2(src, dest)
        profile["profile_photo_url"] = f"/data/{args.person_id}/photos/{src.name}"
        print(f"  Photo copied → {dest}")

    profile_path = person_dir / "profile.json"
    with open(profile_path, "w") as f:
        json.dump(profile, f, indent=2)

    print(f"\n✓ Enrolled: {args.name} ({args.person_id})")
    print(f"  Profile  → {profile_path}")
    print(f"\nAdd more photos to {photos_dir}/ for better accuracy.")
    print("Then press 'Reload DB' in the web app or restart the server.")


if __name__ == "__main__":
    main()
