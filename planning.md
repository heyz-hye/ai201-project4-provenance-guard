# Provenance Guard — Planning Document

---

## 1. Detection Signals

### Signal 1 — LLM classification (Gemini 2.0 Flash)

**What it measures:** Semantic and stylistic coherence holistically. Gemini reads the text as a whole and judges whether its tone, word choice, rhetorical structure, and hedging patterns resemble LLM output.

**Why it differs:** LLMs produce text that is statistically likely given their training distribution — polished, cautious, and coherent in ways that human writers are not *consistently*. A model asked to classify text it recognizes as "its own type" can detect the tell-tale uniformity.

**Output format:**
```python
{"score": float,      # ∈ [0.0, 1.0], higher = more AI-like
 "reasoning": str}    # one sentence from the model
```

**Blind spots:**
- Highly polished human writing (academic abstracts, legal briefs) can look AI-like to the model.
- Texts under ~100 words give too little signal for a reliable judgment.
- A human deliberately imitating GPT-style output will score high.

---

### Signal 2 — Stylometric heuristics (pure Python)

**What it measures:** Five structural / statistical properties computed without any external library:

| Feature | AI-like direction | Threshold (neutral = 0.5 output) |
|---|---|---|
| Avg sentence length | Higher | center = 20 words, scale = 5 |
| Sentence-length CV | Lower (more uniform) | center = 0.45, scale = 0.10 |
| Type-token ratio | Lower (more repetitive) | center = 0.55, scale = 0.10 |
| Transition-word density | Higher | center = 0.02, scale = 0.01 |
| Avg word length | Higher (more formal) | center = 5.2 chars, scale = 0.50 |

Each feature is passed through a sigmoid so it returns a value in [0, 1]. Features are combined via fixed weights: `[0.25, 0.30, 0.15, 0.20, 0.10]`.

**Output format:**
```python
{"score": float,       # ∈ [0.0, 1.0]
 "features": dict}     # raw values for all 5 features
```

**Blind spots:**
- Academic prose (long, uniform sentences; formal vocabulary; heavy transitions) is structurally identical to AI output.
- Non-native English writers often produce more uniform sentence lengths than native speakers.
- Paraphrased AI text with deliberate variation can fool the uniformity check.
- Poetry with intentional repetition (refrains) will produce a low TTR and low sentence-length CV.

---

### How the signals are combined

```
combined = 0.6 × llm_score + 0.4 × stylo_score
```

The LLM signal gets higher weight because it captures semantics and context; the stylometric signal is a supporting, independent check. Both signals return floats, so weighted averaging is the natural combiner. Neither is binarized before combining.

---

## 2. Uncertainty Representation

### What a score of 0.6 means

A combined score of 0.6 means: *60 % of the weighted signal mass points toward AI origin.* It is **not** a frequentist probability that the text is AI-generated. It is a calibrated heuristic — a score of 0.6 says "more AI-like than human-like, but not decisively so."

### Thresholds

| Score range | Verdict | Meaning |
|---|---|---|
| ≥ 0.75 | `likely_ai` | Both signals agree strongly; high confidence |
| 0.45 – 0.74 | `uncertain` | Signals disagree or are both weak; reserve judgment |
| < 0.45 | `likely_human` | Both signals lean human; high confidence |

The `uncertain` band is intentionally wide. A false accusation of AI authorship is more harmful than a missed detection, so borderline scores must not produce a confident verdict.

### Calibration approach

The sigmoid parameters in `stylometrics.py` are set so that the center of each sigmoid corresponds to the empirical midpoint between average AI and average human text for that feature. A score of 0.5 from stylometrics means "indistinguishable from the midpoint" — not "likely AI." Scores only rise above 0.7 when multiple features simultaneously skew AI-like.

---

## 3. Transparency Label Design

Three label variants, written out exactly as they appear in API responses:

### High-confidence AI (combined ≥ 0.75)

> **"This content shows strong indicators of AI-generated text (confidence: high). If you believe this result is incorrect, you may submit an appeal using your submission ID."**

### Uncertain (0.45 ≤ combined < 0.75)

> **"This content shows mixed signals — some AI-like patterns are present, but confidence is moderate. Formal or academic writing styles may produce similar patterns. If you believe this result is incorrect, you may submit an appeal using your submission ID."**

### High-confidence human (combined < 0.45)

> **"This content shows patterns consistent with human writing. No strong AI indicators detected."**

### Design rationale

- Every non-human label includes the appeal instruction, so the path to recourse is always visible.
- The uncertain label names the specific false-positive risk (formal/academic style) so reviewers don't over-rely on it.
- No label says "this IS AI-generated" — only "shows indicators of."

---

## 4. Appeals Workflow

### Who can appeal

Any caller who received a `submission_id` from `POST /submit`. The submission ID is the only credential required — no account system.

### What the caller provides

```json
{
  "submission_id": "uuid4 — required",
  "reason":        "string, 10–1000 chars — required"
}
```

### What the system does when an appeal arrives

1. Validates that `submission_id` is present and `reason` is within length bounds.
2. Generates a new `appeal_id` (UUID4).
3. Appends one record to `audit_log.jsonl`:
```json
{
  "type":           "appeal",
  "appeal_id":      "uuid4",
  "submission_id":  "uuid4 (links back to original)",
  "reason":         "caller's explanation",
  "status":         "pending",
  "timestamp":      "ISO-8601 UTC"
}
```
4. Returns `{"appeal_id": "…", "status": "pending", "message": "Appeal logged."}`.

No automatic re-scoring happens. The appeal is purely a paper trail.

### What a human reviewer sees

`GET /audit` returns all log entries in reverse-chronological order. Appeal records contain `submission_id`, which the reviewer can match against the original submission record (also in the log) to see: original score, signal breakdown, label assigned, and the caller's stated reason. Both records are in the same file, linked by `submission_id`.

---

## 5. Anticipated Edge Cases

### Edge case 1 — Repetitive poetry

**Scenario:** A human poet submits a villanelle — a form that requires two lines to repeat six times and uses a constrained vocabulary by design.

**What goes wrong:** The type-token ratio will be very low (high repetition), sentence-length CV will be near zero (refrains are identical length), and the stylometric signal will score it 0.80+. Gemini may hedge because it recognizes poetic form, pulling the combined score into `uncertain` territory — but a false `likely_ai` verdict is possible.

**Mitigation:** The `uncertain` band catches borderline cases. No label says "IS AI." The appeal path is always surfaced.

---

### Edge case 2 — Listicle / bullet-point content

**Scenario:** An AI writes a "5 productivity tips" article in a casual, punchy style: short sentences, no transition words, simple vocabulary.

**What goes wrong:** Every stylometric feature points human (short sentences, high TTR, low transition density). The stylometric score might be 0.20. Gemini might also miss it if the casual register masks LLM origin. Combined score could land below 0.45 → `likely_human` — a false negative.

**Mitigation:** This is a known structural blind spot of the stylometric signal. The LLM signal is the primary guard here; if Gemini still scores it high (e.g., 0.70), the combined score (0.6×0.70 + 0.4×0.20 = 0.50) lands in `uncertain`, not `likely_human`.

---

### Edge case 3 — Professional translation

**Scenario:** A translator submits an English translation of a German legal document. Professional translation reads formal, uniform, and hedged — nearly identical patterns to LLM output.

**What goes wrong:** Both signals score it high. The original text is human-authored (in German), but the English version exhibits AI-like stylistic properties.

**Mitigation:** The appeal workflow is the only recourse here. No automated signal can distinguish translation from AI generation without external metadata.

---

## Architecture

### Narrative

Text enters through `POST /submit`. Flask validates length and applies per-IP rate limiting, then passes raw text to `detector.py`. The detector calls `gemini_signal.py` (semantic) and `stylometrics.py` (structural) independently, combines their float outputs via weighted average, maps the score to a verdict and transparency label, and writes a complete audit record to `audit_log.jsonl` before returning the response. Appeals arrive at `POST /appeal`, are validated, and appended to the same audit log as a linked record — no re-scoring occurs. `GET /audit` exposes the full log for human review.

### Submission Flow

```
Client
  │
  │  POST /submit  { "text": "…" }
  ▼
┌─────────────────────────────────────────────┐
│  app.py                                     │
│  • validate: 50–10,000 chars                │
│  • rate limit: 10 / min per IP              │
│  • 400 / 429 on failure                     │
└──────────────────┬──────────────────────────┘
                   │ raw text
                   ▼
┌─────────────────────────────────────────────┐
│  detector.py  (orchestrator)                │
│                                             │
│  ┌──────────────────────────────────────┐   │
│  │  gemini_signal.py                    │   │
│  │  Gemini 2.0 Flash prompt             │   │
│  │  → {"score": float, "reasoning": s} │   │
│  └─────────────────┬────────────────────┘   │
│                    │ llm_score              │
│  ┌─────────────────▼────────────────────┐   │
│  │  stylometrics.py                     │   │
│  │  5 features → sigmoid → weighted avg │   │
│  │  → {"score": float, "features": {…}} │   │
│  └─────────────────┬────────────────────┘   │
│                    │ stylo_score            │
│  combined = 0.6×llm + 0.4×stylo            │
│  verdict  = likely_ai / uncertain /        │
│             likely_human                   │
│  label    = one of 3 exact strings         │
└──────────────────┬──────────────────────────┘
                   │ result dict
                   ▼
┌─────────────────────────────────────────────┐
│  audit_log.py                               │
│  append: { type:"submission", submission_id,│
│    timestamp, ip, text_length, text_preview,│
│    ai_probability, verdict, label, signals }│
└──────────────────┬──────────────────────────┘
                   │
                   ▼
  Response: { submission_id, ai_probability,
              verdict, label, signals }
```

### Appeal Flow

```
Client
  │
  │  POST /appeal  { "submission_id": "…", "reason": "…" }
  ▼
┌─────────────────────────────────────────────┐
│  app.py                                     │
│  • validate: submission_id present,         │
│    reason 10–1000 chars                     │
│  • rate limit: 5 / min per IP               │
└──────────────────┬──────────────────────────┘
                   │ validated payload
                   ▼
┌─────────────────────────────────────────────┐
│  audit_log.py                               │
│  append: { type:"appeal", appeal_id,        │
│    submission_id, reason,                   │
│    status:"pending", timestamp }            │
└──────────────────┬──────────────────────────┘
                   │
                   ▼
  Response: { appeal_id, status:"pending",
              message: "Appeal logged." }
```

---

## AI Tool Plan

### M3 — Submission endpoint + first signal

**Spec sections to provide:** Detection Signals (Signal 1 only) + Architecture (submission flow diagram).

**What to ask for:**
> "Using the architecture diagram and the Signal 1 spec below, generate: (1) a Flask app skeleton with `POST /submit` that validates text length (50–10,000 chars) and returns 400 on failure; (2) a `gemini_signal.py` module with a `get_gemini_score(text: str) -> dict` function that calls Gemini 2.0 Flash and returns `{"score": float, "reasoning": str}`."

**How to verify:**
- Send a known AI-generated paragraph (e.g., a ChatGPT response) → expect score ≥ 0.70.
- Send a casual conversational text → expect score ≤ 0.45.
- Send text < 50 chars → expect 400 error.
- Confirm `reasoning` field is a non-empty string.

---

### M4 — Second signal + confidence scoring

**Spec sections to provide:** Detection Signals (both signals) + Uncertainty Representation + Architecture (submission flow diagram).

**What to ask for:**
> "Using the spec sections below, add: (1) `stylometrics.py` with `get_stylometric_score(text: str) -> dict` returning `{"score": float, "features": dict}` using the 5 features and sigmoid thresholds listed; (2) update `detector.py` to combine both signals as `0.6×llm + 0.4×stylo`, map the combined score to a verdict using the three threshold bands, and return the full result dict."

**How to verify:**
- Feed a paragraph with heavy transition words + long uniform sentences → stylometric score > 0.65.
- Feed a casual tweet-style text → stylometric score < 0.35.
- Feed the same AI paragraph as M3 → combined score higher than either signal alone would suggest.
- Verify all three verdict values (`likely_ai`, `uncertain`, `likely_human`) are reachable by crafting inputs near each threshold.

---

### M5 — Production layer (labels + appeals)

**Spec sections to provide:** Transparency Label Design + Appeals Workflow + Architecture (both flow diagrams).

**What to ask for:**
> "Using the label design and appeals spec below, add: (1) label generation logic in `detector.py` that maps the three verdict values to the exact label strings specified; (2) `POST /appeal` route in `app.py` that validates the request, generates an appeal_id (UUID4), appends a type:'appeal' record to the audit log, and returns the specified response shape; (3) update `POST /submit` to include `submission_id` (UUID4) and `label` in its response and audit record."

**How to verify:**
- Submit text that scores ≥ 0.75 → label contains "strong indicators" and "you may submit an appeal."
- Submit text that scores in 0.45–0.74 → label contains "mixed signals" and mentions formal/academic styles.
- Submit text that scores < 0.45 → label contains "consistent with human writing."
- POST /appeal with a valid submission_id → status is "pending" in response.
- GET /audit → appeal record contains submission_id matching the original submission record.
