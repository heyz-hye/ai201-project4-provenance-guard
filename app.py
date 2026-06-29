import uuid
from flask import Flask, request, jsonify
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from dotenv import load_dotenv
from detector import analyze_text
import audit_log

load_dotenv()

app = Flask(__name__)

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)


@app.get("/health")
def health():
    return jsonify({"status": "ok"})


@app.post("/submit")
@limiter.limit("10 per minute;100 per day")
def submit():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "JSON body is required"}), 400

    missing = [f for f in ("text", "creator_id") if f not in data]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400

    text = data["text"]
    creator_id = data["creator_id"]

    if not isinstance(text, str) or len(text.strip()) < 50:
        return jsonify({"error": "text must be at least 50 characters"}), 400
    if len(text) > 10_000:
        return jsonify({"error": "text must be 10,000 characters or fewer"}), 400
    if not isinstance(creator_id, str) or not creator_id.strip():
        return jsonify({"error": "creator_id must be a non-empty string"}), 400

    content_id = str(uuid.uuid4())
    result = analyze_text(text)

    audit_log.append_entry({
        "type":              "submission",
        "content_id":        content_id,
        "creator_id":        creator_id,
        "attribution":       result["attribution"],
        "confidence":        result["confidence"],
        "llm_score":         result["signals"]["llm"]["score"],
        "stylometric_score": result["signals"]["stylometric"]["score"],
        "status":            "classified",
    })

    return jsonify({
        "content_id":  content_id,
        "attribution": result["attribution"],
        "confidence":  result["confidence"],
        "label":       result["label"],
        "signals":     result["signals"],
    })


@app.post("/appeal")
@limiter.limit("5 per minute;50 per day")
def appeal():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "JSON body is required"}), 400

    missing = [f for f in ("content_id", "creator_reasoning") if f not in data]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400

    content_id = data["content_id"]
    creator_reasoning = data["creator_reasoning"]

    if not isinstance(content_id, str) or not content_id.strip():
        return jsonify({"error": "content_id must be a non-empty string"}), 400
    if not isinstance(creator_reasoning, str) or len(creator_reasoning.strip()) < 10:
        return jsonify({"error": "creator_reasoning must be at least 10 characters"}), 400
    if len(creator_reasoning) > 2000:
        return jsonify({"error": "creator_reasoning must be 2,000 characters or fewer"}), 400

    appeal_id = str(uuid.uuid4())

    audit_log.append_entry({
        "type":               "appeal",
        "appeal_id":          appeal_id,
        "content_id":         content_id,
        "creator_reasoning":  creator_reasoning,
        "status":             "under_review",
    })

    return jsonify({
        "appeal_id": appeal_id,
        "content_id": content_id,
        "status": "under_review",
        "message": "Appeal logged. A reviewer will examine your submission.",
    })


@app.get("/log")
def get_log():
    try:
        n = min(int(request.args.get("n", 20)), 100)
    except ValueError:
        n = 20
    return jsonify({"entries": audit_log.read_recent(n)})


@app.errorhandler(429)
def rate_limit_handler(e):
    return jsonify({"error": "Rate limit exceeded", "detail": str(e.description)}), 429


if __name__ == "__main__":
    app.run(debug=True)
