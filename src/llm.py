from openai import OpenAI
from config.config import GROQ_API_KEY

MODEL = "openai/gpt-oss-20b"
BASE_URL = "https://api.groq.com/openai/v1"
SYSTEM_PROMPT = (
    "ANSWER ONLY USING THE PROVIDED CONTEXT. "
    "CITE SOURCES USING THEIR NUMBERS, FOR EXAMPLE [1]. "
    "IF THE ANSWER IS NOT AVAILABLE IN THE CONTEXT, SAY: I don't know based on your documents. "
)
CHAT_SYSTEM_PROMPT = (
    "YOU ARE A PERSONAL WORKSPACE ASSISTANT. "
    "KEEP YOUR ANSWERS CONCISE. "
    "IF DOCUMENT CONTEXT IS AVAILABLE, USE IT. "
    "IF THE ANSWER IS NOT AVAILABLE IN THE CONTEXT OR CONVERSATION HISTORY, SAY: I don't know based on your documents. "
)

def build_context(chunks: list[dict]) -> str:
    texts = []

    for i, chunk in enumerate(chunks, start=1):
        
        text = f"[{i}] {chunk['file_name']}: {chunk['text']}"

        texts.append(text)
    return "\n\n".join(texts)

def get_client():
    return OpenAI(
        api_key=GROQ_API_KEY,
        base_url=BASE_URL,
        timeout=30
    )

def generate_answer(question: str, context: str) -> str:
    client = get_client()

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion:\n{question}"}
        ]
    )
    return response.choices[0].message.content

def estimate_tokens(text:str) -> int:
    count = (len(text) + 3) // 4
    return count

def trim_history(messages: list[dict], max_token: int) -> list[dict]:
    total = 0
    kept = []

    for message in reversed(messages):
        message_token = estimate_tokens(message["content"])
        
        if total + message_token > max_token:
            break
        else:
            kept.append(message)
            total += message_token 
            
    return list(reversed(kept))

def generate_chat_reply(message: list[dict], context: str = "") -> str:
    client = get_client()

    chat_messages = [
        {"role": "system", "content": CHAT_SYSTEM_PROMPT}
    ]

    if context:
        chat_messages.append({
            "role": "system",
            "content": f"Document context:\n{context}"
        })

    chat_messages.extend(message)

    response = client.chat.completions.create(
        model=MODEL,
        messages = chat_messages
    )

    return response.choices[0].message.content