# Provenance Guard

An AI-content detection API that takes a piece of text and returns a confidence score, verdict, and transparency label indicating whether the text was likely written by an AI or a human.

---

## Architecture

Text enters through `POST /submit`. Flask validates length and applies rate limiting, then passes the text to `detector.py` — the central orchestrator. The detector calls two independent signals: **Gemini 2.0 Flash** (semantic judgment) and a **pure-Python stylometric analyzer** (structural statistics). Each returns a float score in [0, 1]. The detector combines them via weighted average, maps the score to a verdict and transparency label, and writes a complete record to `audit_log.jsonl` before returning the response. Appeals arrive at `POST /appeal`, are validated, and appended to the same log as a linked record — no automatic re-classification occurs.

```
POST /submit
  └─> detector.py
        ├─> gemini_signal.py   (semantic, weight 0.6)
        └─> stylometrics.py    (structural, weight 0.4)
  └─> audit_log.jsonl (append)
  └─> JSON response { content_id, attribution, confidence, label, signals }

POST /appeal
  └─> audit_log.jsonl (append, status: "under_review")
  └─> JSON response { appeal_id, status, message }
```

---

## Stack

| Component | Tool | Notes |
|---|---|---|
| API framework | Flask 3 | Lightweight, no ORM needed |
| Detection signal 1 | Gemini 2.0 Flash (`google-genai`) | Semantic / holistic |
| Detection signal 2 | Stylometric heuristics | Pure Python, no dependencies |
| Rate limiting | Flask-Limiter | `memory://` storage for local dev |
| Audit log | JSON Lines (`audit_log.jsonl`) | One record per line, append-only |

---

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Mac/Linux

pip install -r requirements.txt
```

Copy `.env.example` to `.env` and add your Gemini API key:

```
GEMINI_API_KEY=your_key_here
```

## Run

```bash
python app.py
# Server starts at http://127.0.0.1:5000
```

---

## API Reference

### `POST /submit`
Rate-limited: **10 per minute, 100 per day** per IP.

**Request**
```json
{ "text": "string (50–10,000 chars)", "creator_id": "string" }
```

**Response**
```json
{
  "content_id":  "uuid4",
  "attribution": "likely_ai",
  "confidence":  0.821,
  "label":       "This content shows strong indicators of AI-generated text...",
  "signals": {
    "llm":         { "score": 0.90, "reasoning": "..." },
    "stylometric": { "score": 0.68, "features": { ... } }
  }
}
```

### `POST /appeal`
Rate-limited: **5 per minute, 50 per day** per IP.

**Request**
```json
{ "content_id": "uuid4", "creator_reasoning": "string (10–2,000 chars)" }
```

**Response**
```json
{ "appeal_id": "uuid4", "content_id": "uuid4", "status": "under_review", "message": "Appeal logged. A reviewer will examine your submission." }
```

### `GET /log?n=20`
Returns the last *n* audit entries (max 100).

### `GET /health`
Returns `{"status": "ok"}`.

---

## Detection Signals

### Signal 1 — Gemini 2.0 Flash (weight: 60%)

Gemini reads the text holistically and estimates the probability it was written by an LLM. It considers semantic coherence, hedging language, rhetorical structure, and stylistic uniformity. This signal captures things structural statistics can't — context, tone, and meaning.

**Why this signal:** LLMs have a recognizable "voice" that emerges from training on human-rated text — overly formal, cautious, and seamlessly coherent. A language model can recognize this pattern in other models' output better than any hand-crafted rule.

**What it misses:** Polished human writing (legal briefs, academic abstracts) can look AI-like to the model. Short texts (< 100 words) give insufficient signal.

### Signal 2 — Stylometric Heuristics (weight: 40%)

Five structural features computed in pure Python:

| Feature | AI-like direction | Rationale |
|---|---|---|
| Avg sentence length | Higher (> 20 words) | LLMs pad with qualifiers |
| Sentence-length CV | Lower (more uniform) | LLM output lacks natural rhythm variation |
| Type-token ratio | Lower (more repetitive) | LLMs re-use vocabulary in long contexts |
| Transition-word density | Higher | LLMs overuse "furthermore", "moreover", etc. |
| Avg word length | Higher (more Latinate) | LLMs favor formal vocabulary |

Each feature is mapped to [0, 1] via a sigmoid centered at the midpoint between average AI and human text for that feature. The five sub-scores are combined with fixed weights `[0.25, 0.30, 0.15, 0.20, 0.10]`.

**Why this signal:** It is completely independent from the LLM signal — one is semantic, one is structural. A false positive on both simultaneously is much less likely than on either alone. It also runs without any API call, making it fast and free.

**What it misses:** Academic and legal human prose is structurally indistinguishable from AI output on several of these features. Non-native English writers tend to produce more uniform sentence lengths.

**What I'd change for real deployment:** Replace the fixed sigmoid thresholds with thresholds calibrated on a labeled dataset. Add a burstiness feature (local variance in sentence length within a paragraph), which is more robust than global CV.

---

## Confidence Scoring

Combined score = **0.6 × LLM score + 0.4 × stylometric score**

The LLM signal receives higher weight because it captures semantics and context; the stylometric signal is a supporting, independent check.

| Combined score | Verdict | Meaning |
|---|---|---|
| ≥ 0.75 | `likely_ai` | Both signals agree strongly |
| 0.45 – 0.74 | `uncertain` | Signals disagree or are both weak |
| < 0.45 | `likely_human` | Both signals lean human |

The `uncertain` band is intentionally wide. A false accusation of AI authorship is more harmful than a missed detection.

### Example submissions with different confidence scores

**High-confidence AI** — formal paragraph with transition words:
> "Artificial intelligence represents a transformative paradigm shift in modern society. It is important to note that while the benefits of AI are numerous, it is equally essential to consider the ethical implications. Furthermore, stakeholders across various sectors must collaborate to ensure responsible deployment."

| Signal | Score |
|---|---|
| Stylometric | 0.543 (transition density: 0.046, avg word length: 6.2) |
| LLM (Gemini) | ~0.88 |
| **Combined** | **~0.74 → `uncertain` / `likely_ai`** |

**Low-confidence (human)** — casual, irregular prose:
> "ok so i finally tried that new ramen place downtown and honestly? underwhelming. the broth was fine but they put WAY too much sodium in it and i was thirsty for like three hours after."

| Signal | Score |
|---|---|
| Stylometric | 0.128 (short words, high sentence variation) |
| LLM (Gemini) | ~0.08 |
| **Combined** | **~0.10 → `likely_human`** |

---

## Transparency Labels

The label returned by `/submit` depends on the confidence score. All three variants are reachable.

**`likely_ai` (confidence ≥ 0.75)**
> "This content shows strong indicators of AI-generated text (confidence: high). If you believe this result is incorrect, you may submit an appeal using your submission ID."

**`uncertain` (0.45 ≤ confidence < 0.75)**
> "This content shows mixed signals — some AI-like patterns are present, but confidence is moderate. Formal or academic writing styles may produce similar patterns. If you believe this result is incorrect, you may submit an appeal using your submission ID."

**`likely_human` (confidence < 0.45)**
> "This content shows patterns consistent with human writing. No strong AI indicators detected."

---

## Rate Limiting

| Endpoint | Limit | Rationale |
|---|---|---|
| `POST /submit` | 10/min, 100/day | A writer submitting their own work would rarely need more than 10/min. 100/day prevents scripted abuse while allowing genuine batch use. |
| `POST /appeal` | 5/min, 50/day | Appeals are deliberate human actions; 5/min is generous for legitimate use and low enough to prevent flooding. |

Exceeding either limit returns HTTP 429 with `{"error": "Rate limit exceeded", "detail": "..."}`.

**Evidence of rate limiting working** (12 rapid requests to `/submit`):
```
200  ← request 1
200  ← request 2
...
200  ← request 10
429  ← request 11
429  ← request 12
```

---

## Audit Log

Every submission and appeal is appended to `audit_log.jsonl` (one JSON object per line).

**Submission record:**
```json
{
  "type": "submission",
  "content_id": "3f7a2b1e-...",
  "creator_id": "test-user-1",
  "attribution": "likely_ai",
  "confidence": 0.78,
  "llm_score": 0.88,
  "stylometric_score": 0.57,
  "status": "classified",
  "timestamp": "2025-04-01T14:32:10.123Z"
}
```

**Appeal record:**
```json
{
  "type": "appeal",
  "appeal_id": "9a1c3d...",
  "content_id": "3f7a2b1e-...",
  "creator_reasoning": "I wrote this myself from personal notes.",
  "status": "under_review",
  "timestamp": "2025-04-01T14:35:22.001Z"
}
```

View recent entries: `GET /log?n=20`

---

## Known Limitations

**Academic and formal human prose produces false positives.** The stylometric signal measures structural uniformity, transition-word density, and Latinate vocabulary — all of which are stylistic requirements in academic, legal, and professional writing. A PhD abstract can score 0.51 on stylometrics alone. The LLM signal partially compensates (Gemini recognizes domain vocabulary), but combined scores for formal human writing often land in `uncertain` rather than `likely_human`. This is a fundamental signal property, not a tuning issue — the features genuinely overlap.

**Short texts (< 100 words) are unreliable.** Both signals degrade with short inputs. Stylometric features like sentence-length CV and type-token ratio are statistically unstable at low word counts. The minimum 50-character input limit is a floor, not a confidence guarantee.

---

## Spec Reflection

**One way the spec helped:** The uncertainty representation section in `planning.md` forced me to answer "what does a score of 0.6 actually mean?" before writing any scoring code. Without that, I would have written `if score > 0.5: verdict = "AI"` — a binary split that treats 0.51 and 0.95 identically. Defining the `uncertain` band (0.45–0.75) before implementation made the label text much more honest about what the system actually knows.

**One way the implementation diverged:** The spec described the appeal endpoint as "updating the content's status" — implying an in-place mutation of the original record. The implementation uses an append-only JSONL file, which can't update existing records. Instead, appeals are stored as separate records linked by `content_id`. This is architecturally cleaner (no rewriting the log file under concurrent load) but means `GET /log` returns two records for an appealed submission rather than one updated record.

---

## AI Usage

**Instance 1 — Flask app skeleton and stylometric module**
I provided Claude with the detection signals section and architecture diagram from `planning.md` and asked it to generate the Flask app skeleton with `POST /submit` and the stylometric feature computation. It produced working code, but the sigmoid parameters were initially wrong — the centers were set relative to absolute counts rather than proportions, so the transition-word density sigmoid was centered at 2 occurrences instead of 2%. I corrected the parameters based on my understanding of what the midpoint should represent for each feature.

**Instance 2 — Gemini prompt template and JSON parsing**
I asked Claude to write the Gemini prompt and response parser. The initial version assumed the model would always return clean JSON, but in testing Gemini sometimes wrapped the output in ```json code fences. Claude added the fence-stripping logic after I reported this, but I also added a fallback `score: 0.5` so a malformed response doesn't crash the endpoint — that fallback wasn't in the original generated code.

**Instance 3 — SDK migration**
When running tests, Claude flagged a FutureWarning that `google.generativeai` was deprecated in favor of `google.genai`. It rewrote `gemini_signal.py` to use the new SDK with lazy client initialization (so importing the module doesn't crash without a `.env` file). I verified the new API call syntax against the Gemini docs before accepting the change.
