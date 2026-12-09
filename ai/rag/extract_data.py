
import os
import sys
import json
import django

from pathlib import Path

# Resolve project directories
BASE_DIR = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(BASE_DIR))

# Configure Django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

django.setup()

from upload_video.models import Series_Name


# Output directory
OUTPUT_DIR = BASE_DIR / "data" / "movies"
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

        approved_metadata = item.metadata if isinstance(item.metadata, dict) else {}
        ai_metadata = approved_metadata.get("ai", {})
        if isinstance(ai_metadata, dict):
            semantic_fields = [
                ai_metadata.get("short_description", ""),
                ai_metadata.get("semantic_description", ""),
                ai_metadata.get("mood", ""),
                ", ".join(ai_metadata.get("themes", [])) if isinstance(ai_metadata.get("themes"), list) else "",
                ", ".join(ai_metadata.get("keywords", [])) if isinstance(ai_metadata.get("keywords"), list) else "",
                ", ".join(ai_metadata.get("story_elements", [])) if isinstance(ai_metadata.get("story_elements"), list) else "",
                ", ".join(ai_metadata.get("content_tags", [])) if isinstance(ai_metadata.get("content_tags"), list) else "",
                ", ".join(ai_metadata.get("recommendation_context", [])) if isinstance(ai_metadata.get("recommendation_context"), list) else "",
            ]
            text += "\nApproved semantic metadata: " + " ".join(value for value in semantic_fields if value)

        documents.append({
            "id": item.id,
            "title": item.Name or "Unknown",
            "type": item.type or "Unknown",
            "genre": item.genre or "",
            "description": item.detail or "",
            "videos": video_titles,
            "metadata": approved_metadata,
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
