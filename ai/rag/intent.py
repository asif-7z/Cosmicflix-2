
import re


MOVIE_KEYWORDS = {
    "movie", "movies", "film", "films",
    "series", "show", "shows", "tv",
    "cinema", "actor", "actress",
    "director", "genre", "watchlist",
    "horror", "comedy", "romance",
    "romantic", "thriller", "action",
    "adventure", "fantasy", "mystery",
    "sci-fi", "scifi", "animation",
    "documentary"
}

MOVIE_PHRASES = [
    "what should i watch",
    "what can i watch",
    "recommend something to watch",
    "suggest something to watch",
    "recommend a movie",
    "recommend a series",
    "suggest a movie",
    "suggest a series",
    "movies like",
    "films like",
    "shows like",
    "similar to",
    "tell me about the movie",
    "tell me about the series",
    "is it available",
    "is this available",
    "available on cosmicflix",
    "what to watch"
]

FOLLOW_UP_PHRASES = [
    "tell me more",
    "more about it",
    "more about that",
    "explain the first one",
    "explain the second one",
    "the first one",
    "the second one",
    "that movie",
    "that series",
    "its story",
    "what is its story",
    "who is the actor",
    "who directed it"
]


def classify_intent(question, history=None):
    """
    Returns:
        'movie'   -> Movie/series related request
        'general' -> General conversation
    """

    if not question or not question.strip():
        return "general"

    text = question.lower().strip()

    # Check explicit movie-related phrases.
    if any(phrase in text for phrase in MOVIE_PHRASES):
        return "movie"

    # Check individual movie-related keywords.
    words = set(re.findall(r"[a-z0-9-]+", text))

    if words.intersection(MOVIE_KEYWORDS):
        return "movie"

    # Check whether this is a follow-up to a movie conversation.
    if history and any(
        phrase in text for phrase in FOLLOW_UP_PHRASES
    ):
        recent_history = history[-6:]

        for message in recent_history:
            content = message.get("content", "").lower()

            if (
                any(word in content for word in MOVIE_KEYWORDS)
                or any(phrase in content for phrase in MOVIE_PHRASES)
            ):
                return "movie"

    return "general"
