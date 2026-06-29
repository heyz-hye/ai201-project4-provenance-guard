from gemini_signal import get_gemini_score
from stylometrics import get_stylometric_score

_LLM_WEIGHT = 0.6
_STYLO_WEIGHT = 0.4

_LABELS = {
    "likely_ai": (
        "This content shows strong indicators of AI-generated text (confidence: high). "
        "If you believe this result is incorrect, you may submit an appeal using your submission ID."
    ),
    "uncertain": (
        "This content shows mixed signals — some AI-like patterns are present, but confidence is moderate. "
        "Formal or academic writing styles may produce similar patterns. "
        "If you believe this result is incorrect, you may submit an appeal using your submission ID."
    ),
    "likely_human": (
        "This content shows patterns consistent with human writing. "
        "No strong AI indicators detected."
    ),
}


def analyze_text(text: str) -> dict:
    gemini = get_gemini_score(text)
    stylo = get_stylometric_score(text)

    confidence = round(_LLM_WEIGHT * gemini["score"] + _STYLO_WEIGHT * stylo["score"], 3)

    if confidence >= 0.75:
        attribution = "likely_ai"
    elif confidence >= 0.45:
        attribution = "uncertain"
    else:
        attribution = "likely_human"

    return {
        "attribution": attribution,
        "confidence": confidence,
        "label": _LABELS[attribution],
        "signals": {
            "llm": {
                "score": round(gemini["score"], 3),
                "reasoning": gemini.get("reasoning", ""),
            },
            "stylometric": {
                "score": round(stylo["score"], 3),
                "features": stylo.get("features", {}),
            },
        },
    }
