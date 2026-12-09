
from ai.rag.chat import get_cosmo_response, get_quick_response
from ai.rag.runtime import get_search_engine


def generate_cosmo_reply(message, history=None):

    if not message or not message.strip():
        raise ValueError("Message cannot be empty.")

    message = message.strip()

    quick_response = get_quick_response(message)

    if quick_response is not None:
        return quick_response

    search_engine = get_search_engine()

    return get_cosmo_response(
        question=message,
        search_engine=search_engine,
        history=history or [],
    )
