
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "ai"))

from rag.general_chat import get_general_response


print("Initializing Cosmo general chat...")

history = []

while True:

    question = input("\nYou: ").strip()

    if question.lower() in ["exit", "quit"]:
        print("Cosmo: Goodbye!")
        break

    if not question:
        continue

    try:
        answer = get_general_response(
            question,
            history
        )

        print("\nCosmo:", answer)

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
