
from ai.rag.intent import classify_intent


questions = [
    "Hi Cosmo",
    "What is artificial intelligence?",
    "Explain Django middleware",
    "Suggest some horror movies",
    "Recommend science fiction films",
    "What series should I watch?",
    "Is Interstellar available on CosmicFlix?",
    "Suggest movies like Inception",
]

for question in questions:
    intent = classify_intent(question)

    print(f"\nQuestion: {question}")
    print(f"Intent: {intent}")
