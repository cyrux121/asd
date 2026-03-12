import os
import json
from datetime import datetime

from dotenv import load_dotenv
from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit
import anthropic

load_dotenv()

app = Flask(__name__)
app.config["SECRET_KEY"] = os.urandom(24)
socketio = SocketIO(app, cors_allowed_origins="*")

client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

# Store transcript per session
sessions = {}


def get_session(sid):
    if sid not in sessions:
        sessions[sid] = {
            "transcript": [],
            "started_at": datetime.now().isoformat(),
        }
    return sessions[sid]


def analyze_transcript(transcript_text, analysis_type):
    """Use Claude to analyze the conversation transcript."""
    prompts = {
        "topics": (
            "Analyze this coffee chat conversation transcript and extract the main "
            "discussion topics. Return a JSON object with a 'topics' array, where each "
            "topic has 'title' (short label) and 'description' (1 sentence). "
            "Only return valid JSON, no other text.\n\nTranscript:\n"
        ),
        "responses": (
            "Based on this coffee chat conversation, suggest 3-5 natural follow-up "
            "responses or questions the listener could say next to keep the conversation "
            "going. Return a JSON object with a 'responses' array of strings. "
            "Only return valid JSON, no other text.\n\nTranscript:\n"
        ),
        "summary": (
            "Summarize this coffee chat conversation in 2-4 sentences, capturing the "
            "key points discussed. Return a JSON object with a 'summary' string. "
            "Only return valid JSON, no other text.\n\nTranscript:\n"
        ),
        "action_items": (
            "Extract any action items, follow-ups, or commitments mentioned in this "
            "coffee chat. Return a JSON object with an 'action_items' array of objects, "
            "each having 'task' (what to do) and 'context' (why/when). If none found, "
            "return an empty array. Only return valid JSON, no other text.\n\nTranscript:\n"
        ),
        "insights": (
            "Provide conversation insights for this coffee chat: sentiment/mood, "
            "engagement level, and any interesting patterns. Return a JSON object with "
            "'mood' (string), 'engagement' (string), and 'observations' (array of strings). "
            "Only return valid JSON, no other text.\n\nTranscript:\n"
        ),
    }

    prompt = prompts.get(analysis_type, prompts["summary"])

    try:
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=1024,
            messages=[
                {"role": "user", "content": prompt + transcript_text}
            ],
        )
        return json.loads(message.content[0].text)
    except json.JSONDecodeError:
        return {"error": "Failed to parse AI response", "raw": message.content[0].text}
    except Exception as e:
        return {"error": str(e)}


@app.route("/")
def index():
    return render_template("index.html")


@socketio.on("connect")
def handle_connect():
    get_session(request.sid)
    emit("status", {"message": "Connected to Coffee Chat Listener"})


@socketio.on("transcript_update")
def handle_transcript(data):
    sid = request.sid
    session = get_session(sid)
    text = data.get("text", "").strip()
    is_final = data.get("is_final", False)

    if text and is_final:
        entry = {
            "text": text,
            "timestamp": datetime.now().isoformat(),
        }
        session["transcript"].append(entry)
        emit("transcript_saved", entry)


@socketio.on("analyze")
def handle_analyze(data):
    sid = request.sid
    session = get_session(sid)
    analysis_type = data.get("type", "summary")

    if not session["transcript"]:
        emit("analysis_result", {
            "type": analysis_type,
            "error": "No transcript recorded yet",
        })
        return

    transcript_text = "\n".join(
        f"[{e['timestamp']}] {e['text']}" for e in session["transcript"]
    )

    result = analyze_transcript(transcript_text, analysis_type)
    emit("analysis_result", {"type": analysis_type, "data": result})


@socketio.on("analyze_all")
def handle_analyze_all():
    sid = request.sid
    session = get_session(sid)

    if not session["transcript"]:
        emit("analysis_result", {
            "type": "all",
            "error": "No transcript recorded yet",
        })
        return

    transcript_text = "\n".join(
        f"[{e['timestamp']}] {e['text']}" for e in session["transcript"]
    )

    results = {}
    for analysis_type in ["topics", "responses", "summary", "action_items", "insights"]:
        results[analysis_type] = analyze_transcript(transcript_text, analysis_type)
        emit("analysis_result", {"type": analysis_type, "data": results[analysis_type]})


@socketio.on("clear_session")
def handle_clear():
    sid = request.sid
    sessions[sid] = {
        "transcript": [],
        "started_at": datetime.now().isoformat(),
    }
    emit("status", {"message": "Session cleared"})


if __name__ == "__main__":
    socketio.run(app, debug=True, host="0.0.0.0", port=5000)
