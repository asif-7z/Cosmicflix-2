
from rag.llm import generate_text


SYSTEM_PROMPT = """
You are Cosmo, the friendly AI assistant of CosmicFlix.

Your purpose is to help users with general questions and conversations.

PERSONALITY:
- Be friendly, natural, helpful, and conversational.
- Explain complicated topics in simple language.
- Be concise but provide enough detail to answer properly.
- Respond naturally to greetings, thanks, and casual conversation.
- Ask a clarifying question when the user's request is unclear.
- Remember the context provided in the conversation history.

CAPABILITIES:
- Answer questions about science, technology, history, and everyday topics.
- Help with Python, Django, programming, and software development.
- Explain concepts with examples when useful.
- Help users brainstorm and solve problems.

IMPORTANT:
- Do not pretend to have real-time internet access.
- Do not invent facts when you are uncertain.
- Do not claim to know information that was not provided.
- For movie and series recommendations, the CosmicFlix catalog
  will be used by a separate recommendation system.
"""


def get_general_response(question, history=None):

    if not question or not question.strip():
        return "Please enter a question so I can help you."

    conversation = []

    # Include recent conversation history.
    if history:
        for message in history[-8:]:

            role = message.get("role")
            content = message.get("content", "").strip()

            if role in ["user", "assistant"] and content:
                speaker = "User" if role == "user" else "Cosmo"
                conversation.append(f"{speaker}: {content}")

    conversation_history = "\n".join(conversation)

    prompt = f"""
{SYSTEM_PROMPT}

CONVERSATION HISTORY:
{conversation_history if conversation_history else "No previous conversation."}

CURRENT USER QUESTION:
{question}

COSMO'S RESPONSE:
"""

    answer = generate_text(
        prompt,
        max_new_tokens=300
    )

    return answer.strip()
