
import logging

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import status

from .services import generate_cosmo_reply


logger = logging.getLogger(__name__)


@api_view(["POST"])
@permission_classes([AllowAny])
def chat_view(request):
    """
    CosmicFlix Cosmo chat API.
    """

    message = request.data.get("message", "")
    history = request.data.get("history", [])

    # Validate message
    if not isinstance(message, str) or not message.strip():
        return Response(
            {"error": "Please provide a valid message."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if len(message) > 2000:
        return Response(
            {"error": "Message cannot exceed 2000 characters."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Validate conversation history
    if not isinstance(history, list):
        return Response(
            {"error": "History must be a list."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    clean_history = []

    for item in history[-8:]:
        if not isinstance(item, dict):
            continue

        role = item.get("role")
        content = item.get("content")

        if (
            role in ["user", "assistant"]
            and isinstance(content, str)
            and content.strip()
        ):
            clean_history.append({
                "role": role,
                "content": content[:2000],
            })

    try:
        reply = generate_cosmo_reply(
            message=message,
            history=clean_history,
        )

        return Response({
            "reply": reply,
        })

    except ValueError as error:
        return Response(
            {"error": str(error)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    except Exception:
        logger.exception("Cosmo API error")

        return Response(
            {"error": "Cosmo encountered an internal error. Please try again."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
