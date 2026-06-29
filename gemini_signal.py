import os
import json
from google import genai
from google.genai import types
from dotenv import load_dotenv

load_dotenv()

_client = None

def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    return _client


_PROMPT = """\
You are an AI content detection expert. Analyze the text below and estimate \
the probability it was written by an AI language model rather than a human.

Consider: sentence uniformity, overuse of transition phrases, hedging language, \
unnatural fluency, and structural patterns typical of LLMs.

Return ONLY valid JSON — no markdown fences, no extra text:
{{"ai_probability": <float 0.0-1.0>, "reasoning": "<one concise sentence>"}}

Text:
\"\"\"
{text}
\"\"\""""


def get_gemini_score(text: str) -> dict:
    try:
        client = _get_client()
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=_PROMPT.format(text=text[:4000]),
            config=types.GenerateContentConfig(temperature=0.1),
        )
        raw = response.text.strip()

        # Strip markdown code fences if the model adds them anyway
        if raw.startswith("```"):
            parts = raw.split("```")
            raw = parts[1].lstrip("json").strip() if len(parts) > 1 else raw

        parsed = json.loads(raw)
        score = float(parsed.get("ai_probability", 0.5))
        score = max(0.0, min(1.0, score))
        return {"score": score, "reasoning": str(parsed.get("reasoning", ""))}
    except Exception as exc:
        return {"score": 0.5, "reasoning": f"LLM signal unavailable: {exc}"}
