
import os
import sys
import json
import django

from pathlib import Path

# Resolve project directories
BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR.parent / "src"

# Add Django project directory to Python import path
sys.path.insert(0, str(SRC_DIR))

# Configure Django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "unknown.settings")

django.setup()

from upload_video.models import Series_Name


# Output directory
OUTPUT_DIR = BASE_DIR / "data"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_FILE = OUTPUT_DIR / "movies.json"


def extract_movies():

    print("Extracting CosmicFlix movie and series data...")

    records = Series_Name.objects.prefetch_related(
        "video_set"
    ).all()

    documents = []

    for item in records:

        video_titles = [
            v.title
            for v in item.video_set.all()
            if v.title
        ]

        text = f"""
        Title: {item.Name or "Unknown"}
        Type: {item.type or "Unknown"}
        Genre: {item.genre or "Unknown"}
        Description: {item.detail or "No description available"}
        Related Videos: {", ".join(video_titles) if video_titles else "None"}
        """

        documents.append({
            "id": item.id,
            "title": item.Name or "Unknown",
            "type": item.type or "Unknown",
            "genre": item.genre or "",
            "description": item.detail or "",
            "videos": video_titles,
            "text": " ".join(text.split())
        })

    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:
        json.dump(
            documents,
            file,
            indent=4,
            ensure_ascii=False
        )

    print("\nExtraction completed!")
    print("Total documents:", len(documents))
    print("Output file:", OUTPUT_FILE)


if __name__ == "__main__":
    extract_movies()
