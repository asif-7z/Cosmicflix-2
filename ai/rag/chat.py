
import json
import re

from .search_movies import CosmicFlixSearch
from .llm import generate_text
from .intent import classify_intent
from .general_chat import get_general_response


def normalize_title(title):
    """Normalize titles to compare catalog entries safely."""
    return re.sub(r"[^a-z0-9]", "", title.lower())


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


def parse_json_response(response):
    """Extract JSON from Gemma's response."""
    try:
        return json.loads(response)
    except json.JSONDecodeError:
        pass

    # Handle responses wrapped in Markdown code fences.
    match = re.search(r"\{.*\}", response, re.DOTALL)

    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            return None

    return None


def get_combined_response(question, search_engine):
    """
    Recommend titles from both:
    1. CosmicFlix catalog using FAISS.
    2. External titles suggested by Gemma.
    """

    # Step 1: Search the existing CosmicFlix FAISS index.
    results = search_engine.search(
        question,
        top_k=5
    )

    catalog_context = build_context(results)

    # Step 2: Build a set of every title in the full catalog.
    all_catalog_titles = {
        normalize_title(document["title"])
        for document in search_engine.documents
    }

    # Step 3: Ask Gemma to select catalog titles and suggest
    # additional titles outside the CosmicFlix catalog.
    prompt = f"""
You are Cosmo, the AI entertainment assistant for CosmicFlix.

The user wants movie or series recommendations.

COSMICFLIX CATALOG SEARCH RESULTS:
{catalog_context}

USER QUESTION:
{question}

Return ONLY valid JSON in this exact structure:

{{
    "catalog_recommendations": [
        {{
            "title": "Exact title from catalog",
            "reason": "Short recommendation reason"
        }}
    ],
    "external_recommendations": [
        {{
            "title": "Title outside the CosmicFlix catalog",
            "type": "movie or series",
            "reason": "Short recommendation reason"
        }}
    ]
}}

STRICT RULES:
- Catalog recommendations MUST use exact titles from the catalog search results.
- Never invent a catalog title.
- External recommendations must be different titles, not present in the catalog.
- Suggest real movies or series you know about.
- Do not invent actors, ratings, release dates, or factual details.
- Respect whether the user requested movies or series.
- Do not repeat titles.
- Give at most 3 catalog recommendations and 3 external recommendations.
- If no catalog title is relevant, return an empty catalog_recommendations list.
- If you cannot suggest external titles confidently, return an empty external_recommendations list.
- Do not include Markdown or text outside the JSON.
"""

    response = generate_text(
        prompt,
        max_new_tokens=450
    )

    data = parse_json_response(response)

    if not data:
        return (
            "I found these matching CosmicFlix titles:\n\n"
            + (
                "\n".join(
                    f"- {movie['title']} ({movie['type']})"
                    for movie in results
                )
                if results
                else "- No matching titles found in the catalog."
            )
            + "\n\nI couldn't reliably process the additional recommendations. "
              "Please try again."
        )

    # Step 4: Validate catalog recommendations.
    retrieved_titles = {
        normalize_title(movie["title"]): movie
        for movie in results
    }

    catalog_recommendations = []

    for item in data.get("catalog_recommendations", []):
        if not isinstance(item, dict):
            continue

        title = item.get("title", "").strip()
        normalized = normalize_title(title)

        # Only accept exact titles from FAISS search results.
        if normalized not in retrieved_titles:
            continue

        movie = retrieved_titles[normalized]

        catalog_recommendations.append({
            "title": movie["title"],
            "type": movie["type"],
            "reason": item.get("reason", "Matched your search.")
        })

    # Step 5: Validate external recommendations against
    # the COMPLETE CosmicFlix catalog.
    external_recommendations = []
    seen_external = set()

    for item in data.get("external_recommendations", []):
        if not isinstance(item, dict):
            continue

        title = item.get("title", "").strip()
        normalized = normalize_title(title)

        if not title or not normalized:
            continue

        # Never show a catalog title as external.
        if normalized in all_catalog_titles:
            continue

        if normalized in seen_external:
            continue

        title_type = item.get("type", "movie").lower()

        if title_type not in ["movie", "series"]:
            continue

        seen_external.add(normalized)

        external_recommendations.append({
            "title": title,
            "type": title_type,
            "reason": item.get("reason", "Suggested by Cosmo.")
        })

        if len(external_recommendations) >= 3:
            break

    # Step 6: Format the final response.
    output = []

    output.append("Here are some recommendations for you!\n")

    output.append("🎬 AVAILABLE ON COSMICFLIX")

    if catalog_recommendations:
        for movie in catalog_recommendations:
            output.append(
                f"\n• {movie['title']} ({movie['type']})"
                f"\n  {movie['reason']}"
            )
    else:
        output.append(
            "\nNo suitable matching titles were found in the "
            "CosmicFlix catalog."
        )

    output.append("\n\n🌍 EXTERNAL RECOMMENDATIONS")
    output.append("(Not found in the CosmicFlix catalog)")

    if external_recommendations:
        for movie in external_recommendations:
            output.append(
                f"\n• {movie['title']} ({movie['type']})"
                f"\n  {movie['reason']}"
            )
    else:
        output.append(
            "\nNo additional external recommendations were generated."
        )

    return "\n".join(output)


def get_cosmo_response(question, search_engine, history=None):
    """Route general questions and entertainment requests."""

    intent = classify_intent(question, history)

    if intent == "movie":
        return get_combined_response(
            question,
            search_engine
        )

    return get_general_response(
        question,
        history
    )


def main():

    print("\n====================================")
    print("       COSMICFLIX AI ASSISTANT")
    print("====================================")

    print("\nInitializing search engine...")

    search_engine = CosmicFlixSearch()

    history = []

    print("\nCosmo is ready!")
    print("Ask me anything or request movie recommendations.")
    print("Type 'exit' to quit.\n")

    while True:

        question = input("You: ").strip()

        if question.lower() in ["exit", "quit", "bye"]:
            print("\nCosmo: See you next time! Enjoy watching.")
            break

        if not question:
            continue

        print("\nCosmo is thinking...\n")

        try:
            answer = get_cosmo_response(
                question,
                search_engine,
                history
            )

            print("Cosmo:", answer)

            # Save conversation for follow-up questions.
            history.append({
                "role": "user",
                "content": question
            })

            history.append({
                "role": "assistant",
                "content": answer
            })

        except Exception as error:
            print("Error:", error)


if __name__ == "__main__":
    main()
