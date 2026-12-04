
import json
import faiss
import numpy as np

from pathlib import Path
from sentence_transformers import SentenceTransformer


BASE_DIR = Path(__file__).resolve().parents[2]

INDEX_FILE = BASE_DIR / "data" / "faiss" / "faiss.index"
METADATA_FILE = BASE_DIR / "data" / "faiss" / "metadata.json"

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


class CosmicFlixSearch:

    def __init__(self):

        print("Loading CosmicFlix search engine...")

        self.model = SentenceTransformer(
            MODEL_NAME,
            device="cpu"
        )

        self.index = faiss.read_index(str(INDEX_FILE))

        with open(METADATA_FILE, "r", encoding="utf-8") as file:
            self.documents = json.load(file)

        print("Search engine ready!")
        print("Indexed movies:", self.index.ntotal)

    
    def search(self, query, top_k=3, min_similarity=0.30):

        if not query or not query.strip():
            return []

        query_lower = query.lower()

        query_embedding = self.model.encode(
            [query],
            normalize_embeddings=True
        )

        query_embedding = np.asarray(
            query_embedding,
            dtype="float32"
        )

        # Retrieve more candidates for filtering
        k = min(10, self.index.ntotal)

        scores, indices = self.index.search(
            query_embedding,
            k
        )

        # Basic genre intent detection
        genre_keywords = {
            "science fiction": ["science fiction", "sci-fi", "science"],
            "science-fiction": ["science fiction", "sci-fi", "science"],
            "sci-fi": ["sci-fi", "science fiction", "science"],
            "scifi": ["sci-fi", "science fiction", "science"],

            "horror": ["horror"],
            "romantic": ["romance", "romantic"],
            "romance": ["romance", "romantic"],
            "fantasy": ["fantasy"],
            "comedy": ["comedy"],
            "action": ["action"],
            "adventure": ["adventure"],
            "mystery": ["mystery"],
        }

        requested_genres = []

        for keyword, genres in genre_keywords.items():
            if keyword in query_lower:
                requested_genres.extend(genres)

        requested_genres = set(requested_genres)

        # Detect whether the user wants movies or series
        
        requested_type = None

        if "series" in query_lower or "shows" in query_lower or "tv shows" in query_lower:
            requested_type = "series"

        elif "movie" in query_lower or "movies" in query_lower or "films" in query_lower:
            requested_type = "movie"

        results = []

        for score, idx in zip(scores[0], indices[0]):

            if idx < 0:
                continue

            similarity = float(score)

            if not requested_genres and similarity < min_similarity:
                continue

            document = self.documents[idx]
            
            if requested_type and document["type"].lower() != requested_type:
                continue

            actual_genres = {
                genre.strip().lower()
                for genre in document["genre"].split(",")
            }

            # Filter by requested genre when a genre is explicit
            if requested_genres and not any(
                genre in actual_genres
                for genre in requested_genres
            ):
                continue

            results.append({
                "id": document["id"],
                "title": document["title"],
                "type": document["type"],
                "genre": document["genre"],
                "description": document["description"],
                "similarity": round(similarity, 4)
            })

            if len(results) >= top_k:
                break

        return results



if __name__ == "__main__":

    search_engine = CosmicFlixSearch()

    while True:

        query = input("\nWhat would you like to watch? ")

        if query.lower() in ["exit", "quit"]:
            break

        results = search_engine.search(
            query,
            top_k=5,
            min_similarity=0.30
        )

        print("\n--- Recommended CosmicFlix titles ---")

        if not results:
            print("No sufficiently relevant titles found.")
            continue

        for movie in results:
            print(f"\nTitle: {movie['title']}")
            print(f"Type: {movie['type']}")
            print(f"Genre: {movie['genre']}")
            print(f"Similarity: {movie['similarity']}")
            print(f"Description: {movie['description'][:200]}")
