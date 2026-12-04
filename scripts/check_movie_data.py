
import os
import django
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from upload_video.models import Series_Name, video

print("Total movies and series:", Series_Name.objects.count())
print("Total video records:", video.objects.count())

print("\n--- Data quality ---")

print(
    "Missing titles:",
    Series_Name.objects.filter(Name__isnull=True).count()
)

print(
    "Missing genres:",
    Series_Name.objects.filter(genre__isnull=True).count()
)

print(
    "Missing descriptions:",
    Series_Name.objects.filter(detail__isnull=True).count()
)

print(
    "Empty descriptions:",
    Series_Name.objects.filter(detail="").count()
)

print("\n--- Sample records ---")

records = Series_Name.objects.prefetch_related("video_set")[:5]

for item in records:
    print({
        "id": item.id,
        "title": item.Name,
        "genre": item.genre,
        "type": item.type,
        "description": item.detail[:150] if item.detail else None,
        "videos": [v.title for v in item.video_set.all()]
    })
