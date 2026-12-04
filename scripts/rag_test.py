
import torch
import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

print("CUDA available:", torch.cuda.is_available())
print("FAISS version:", faiss.__version__)

print("\nLoading embedding model...")

model = SentenceTransformer(
    "sentence-transformers/all-MiniLM-L6-v2",
    device="cpu"
)

sentences = [
    "A scientist travels through space to save humanity.",
    "A romantic story about two people falling in love.",
    "A superhero protects the world from evil forces."
]

embeddings = model.encode(
    sentences,
    normalize_embeddings=True
)

print("\nEmbedding shape:", embeddings.shape)
print("Embedding dtype:", embeddings.dtype)

# Create FAISS index
dimension = embeddings.shape[1]
index = faiss.IndexFlatIP(dimension)

index.add(np.asarray(embeddings, dtype="float32"))

# Test semantic search
query = "Movies about space exploration and saving humanity"

query_embedding = model.encode(
    [query],
    normalize_embeddings=True
).astype("float32")

scores, indices = index.search(query_embedding, k=2)

print("\nSearch results:")

for score, idx in zip(scores[0], indices[0]):
    print(f"Score: {score:.4f} | {sentences[idx]}")
