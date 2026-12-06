
from rag.search_movies import CosmicFlixSearch
from rag.llm import generate_text


def build_context(results):

    if not results:
        return "No matching titles were found in the CosmicFlix catalog."

    context = []

    for movie in results:
        context.append(
            f"""
Title: {movie['title']}
Type: {movie['type']}
Genre: {movie['genre']}
Description: {movie['description']}
"""
        )

    return "\n".join(context)


def get_rag_response(question, search_engine):

    # Step 1: Retrieve relevant titles
    results = search_engine.search(
        question,
        top_k=5
    )

    if not results:
        return "I couldn't find matching titles in the CosmicFlix catalog."

    # Step 2: Build catalog context
    context = build_context(results)

    # Step 3: Create grounded prompt
    prompt = f"""
You are Cosmo, the AI entertainment assistant for CosmicFlix.

Answer the user's question using ONLY the catalog information below.

STRICT RULES:
- Recommend titles only from the provided context.
- Respect whether the user requested movies or series.
- Never describe a movie as a series or a series as a movie.
- Use the provided genres and descriptions.
- Do not invent actors, ratings, release dates, or plot details.
- If multiple titles match, recommend the most relevant ones.
- If the catalog does not contain a suitable title, say so.
- Do not mention similarity scores.
- Keep your answer friendly and concise.

COSMICFLIX CATALOG:
{context}

USER QUESTION:
{question}

COSMO'S RESPONSE:
"""

    # Step 4: Generate response using Gemma
    answer = generate_text(
        prompt,
        max_new_tokens=250
    )

    return answer.strip()


def main():

    print("\n====================================")
    print("       COSMICFLIX AI ASSISTANT")
    print("====================================")

    print("\nInitializing search engine...")

    search_engine = CosmicFlixSearch()

    print("\nCosmo is ready! Ask me what to watch.")
    print("Type 'exit' to quit.\n")

    while True:

        question = input("You: ").strip()

        if question.lower() in ["exit", "quit","bye"]:
            print("\nCosmo: See you next time! Enjoy watching.")
            break

        if not question:
            continue

        print("\nCosmo is thinking...\n")

        try:
            answer = get_rag_response(
                question,
                search_engine
            )

            print("Cosmo:", answer)

        except Exception as error:
            print("Error:", error)


if __name__ == "__main__":
    main()
