import base64
import json
import os
import re

from groq import Groq

_client = None
TEXT_MODEL   = "llama-3.3-70b-versatile"
VISION_MODEL = "llama-3.2-11b-vision-preview"


def _get_client() -> Groq:
    global _client
    if _client is None:
        _client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    return _client


def _parse_json(text: str) -> dict:
    text = text.strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return json.loads(match.group())
    return json.loads(text)


def _text(prompt: str, max_tokens: int = 256) -> str:
    resp = _get_client().chat.completions.create(
        model=TEXT_MODEL,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )
    return resp.choices[0].message.content


def _vision(image_bytes: bytes, mime_type: str, prompt: str, max_tokens: int = 512) -> str:
    b64 = base64.standard_b64encode(image_bytes).decode("utf-8")
    resp = _get_client().chat.completions.create(
        model=VISION_MODEL,
        max_tokens=max_tokens,
        messages=[{
            "role": "user",
            "content": [
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{b64}"},
                },
                {"type": "text", "text": prompt},
            ],
        }],
    )
    return resp.choices[0].message.content


def recommend_price(brand: str, model: str, size, condition: str) -> dict:
    """Return {"min_price", "max_price", "reasoning"} for a sneaker listing."""
    prompt = (
        f"You are a sneaker resale pricing expert. A seller is listing:\n"
        f"- Brand: {brand}\n- Model: {model}\n- Size: US {size}\n- Condition: {condition}\n\n"
        "Based on current sneaker resale market trends, recommend a fair reserve price range.\n"
        'Respond ONLY with valid JSON: {"min_price": <number>, "max_price": <number>, "reasoning": "<one sentence>"}'
    )
    return _parse_json(_text(prompt, max_tokens=256))


def analyze_sneaker_image(image_bytes: bytes, mime_type: str = "image/jpeg") -> dict:
    """Identify brand, model, colorway, condition, and category from a sneaker photo."""
    prompt = (
        "You are a sneaker identification expert. Analyze this sneaker image.\n"
        'Respond ONLY with valid JSON: {"brand": "<brand>", "model": "<model>", '
        '"colorway": "<colorway>", "condition": "<new|like_new|used|good|fair>", '
        '"category_hint": "<e.g. Basketball, Lifestyle, Running>", '
        '"confidence": "<high|medium|low>", '
        '"display_label": "<e.g. Nike Air Jordan 1 Retro High OG>"}'
    )
    return _parse_json(_vision(image_bytes, mime_type, prompt, max_tokens=512))


def check_authenticity(image_bytes: bytes, mime_type: str = "image/jpeg") -> dict:
    """Return {"risk_level": "low|medium|high", "notes": "..."} for counterfeit risk."""
    prompt = (
        "You are a sneaker authentication specialist. Assess the authenticity risk of this "
        "sneaker based on visible stitching quality, logo placement, sole shape, materials, "
        "and tag details.\n"
        'Respond ONLY with valid JSON: {"risk_level": "<low|medium|high>", "notes": "<one sentence>"}'
    )
    return _parse_json(_vision(image_bytes, mime_type, prompt, max_tokens=256))


def chat_with_listing(question: str, listing_context: str) -> str:
    """Answer a buyer question using listing data and Q&A history as context (RAG-style)."""
    prompt = (
        "You are a helpful assistant for the KicksBid sneaker auction platform. "
        "Answer the buyer's question using only the provided listing context and "
        "general sneaker knowledge. Be concise. If the answer isn't in the context, say so.\n\n"
        f"LISTING CONTEXT:\n{listing_context}\n\n"
        f"BUYER QUESTION: {question}"
    )
    return _text(prompt, max_tokens=512)


def parse_semantic_search(query: str) -> dict:
    """Parse a natural language sneaker query into structured DB filter fields."""
    prompt = (
        f'Parse this sneaker search query into structured filters: "{query}"\n'
        'Respond ONLY with valid JSON: {"brand": "<brand or null>", "model": "<keywords or null>", '
        '"condition": "<new|like_new|used|good|fair or null>", "max_price": <number or null>, '
        '"us_size": <number or null>, "q": "<general keyword fallback or null>"}'
    )
    return _parse_json(_text(prompt, max_tokens=256))
