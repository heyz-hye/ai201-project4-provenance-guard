import re
import math

# Phrases that LLMs overuse as sentence starters or connectives
_AI_TRANSITIONS = {
    "furthermore", "moreover", "additionally", "in conclusion", "in summary",
    "it is worth noting", "it should be noted", "notably", "importantly",
    "in other words", "to summarize", "to conclude", "as a result",
    "consequently", "therefore", "thus", "hence", "nevertheless",
    "nonetheless", "on the other hand", "in contrast", "for instance",
    "for example", "to illustrate", "specifically", "in particular",
    "in essence", "ultimately", "overall", "as mentioned", "delve", "tapestry",
    "it is important to note", "it is crucial", "it is essential",
}


def _split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def _extract_words(text: str) -> list[str]:
    return re.findall(r"\b[a-zA-Z]+\b", text.lower())


def _sigmoid(x: float, center: float, scale: float) -> float:
    """Smooth 0-1 mapping: 0.5 at `center`, steepness set by `scale`."""
    z = (x - center) / scale
    return 1.0 / (1.0 + math.exp(-z))


def get_stylometric_score(text: str) -> dict:
    sentences = _split_sentences(text)
    words = _extract_words(text)

    if len(sentences) < 2 or len(words) < 20:
        return {"score": 0.5, "features": {}}

    # Feature 1: average sentence length (words)  — AI tends toward 20-30
    sent_lengths = [len(_extract_words(s)) for s in sentences]
    avg_sent_len = sum(sent_lengths) / len(sent_lengths)

    # Feature 2: sentence-length coefficient of variation — AI is more uniform (low CV)
    mean = avg_sent_len
    variance = sum((x - mean) ** 2 for x in sent_lengths) / len(sent_lengths)
    cv = math.sqrt(variance) / mean if mean > 0 else 0.5

    # Feature 3: type-token ratio — AI can be slightly more repetitive
    ttr = len(set(words)) / len(words)

    # Feature 4: transition-word density — AI over-uses connective phrases
    text_lower = text.lower()
    hits = sum(1 for t in _AI_TRANSITIONS if t in text_lower)
    transition_density = hits / len(words)

    # Feature 5: average word length — AI favors slightly longer, formal words
    avg_word_len = sum(len(w) for w in words) / len(words)

    # Map each feature to an AI-likelihood sub-score in [0, 1]
    f_sent_len    = _sigmoid(avg_sent_len,       center=20,   scale=5)
    f_uniformity  = 1.0 - _sigmoid(cv,           center=0.45, scale=0.10)
    f_ttr         = 1.0 - _sigmoid(ttr,          center=0.55, scale=0.10)
    f_transitions = _sigmoid(transition_density, center=0.02, scale=0.01)
    f_word_len    = _sigmoid(avg_word_len,        center=5.2,  scale=0.50)

    weights = [0.25, 0.30, 0.15, 0.20, 0.10]
    sub_scores = [f_sent_len, f_uniformity, f_ttr, f_transitions, f_word_len]
    combined = sum(w * s for w, s in zip(weights, sub_scores))

    return {
        "score": round(combined, 3),
        "features": {
            "avg_sentence_length": round(avg_sent_len, 1),
            "sentence_length_cv":  round(cv, 3),
            "type_token_ratio":    round(ttr, 3),
            "transition_density":  round(transition_density, 4),
            "avg_word_length":     round(avg_word_len, 2),
        },
    }
