
import json
import numpy as np
import faiss

from pathlib import Path
from sentence_transformers import SentenceTransformer


# Paths
BASE_DIR = Path(__file__).resolve().parents[2]

DATA_FILE = BASE_DIR / "data" / "movies" / "movies.json"
INDEX_DIR = BASE_DIR / "data" / "faiss"

INDEX_DIR.mkdir(parents=True, exist_ok=True)

INDEX_FILE = INDEX_DIR / "faiss.index"
METADATA_FILE = INDEX_DIR / "metadata.json"


# Embedding model
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


def build_index():

    print("Loading extracted movie data...")

    with open(DATA_FILE, "r", encoding="utf-8") as file:
        documents = json.load(file)

    if not documents:
        raise ValueError("No movie documents found!")

    print("Total documents:", len(documents))

    print("\nLoading embedding model...")

    model = SentenceTransformer(
        MODEL_NAME,
        device="cpu"
    )

    # Extract searchable text
    texts = [
        document["text"]
        for document in documents
    ]

    print("\nGenerating embeddings...")

    embeddings = model.encode(
        texts,
        batch_size=16,
        show_progress_bar=True,
        normalize_embeddings=True
    )

    embeddings = np.asarray(
        embeddings,
        dtype="float32"
    )

    print("Embedding shape:", embeddings.shape)

    # Build FAISS index
    dimension = embeddings.shape[1]

    index = faiss.IndexFlatIP(dimension)

    index.add(embeddings)

    # Save index
    faiss.write_index(
        index,
        str(INDEX_FILE)
    )

    # Save associated movie metadata
    with open(METADATA_FILE, "w", encoding="utf-8") as file:
        json.dump(
            documents,
            file,
            indent=4,
            ensure_ascii=False
        )

    print("\nIndex successfully created!")
    print("Total indexed documents:", index.ntotal)
    print("Vector dimensions:", dimension)
    print("FAISS index:", INDEX_FILE)
    print("Metadata:", METADATA_FILE)


if __name__ == "__main__":
    build_index()
