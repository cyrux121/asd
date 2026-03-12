import os
import re
import math
import string
from collections import Counter
from datetime import datetime

from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit

app = Flask(__name__)
app.config["SECRET_KEY"] = os.urandom(24)
socketio = SocketIO(app, cors_allowed_origins="*")

# Store transcript per session
sessions = {}

# Common English stop words to filter out
STOP_WORDS = {
    "i", "me", "my", "myself", "we", "our", "ours", "ourselves", "you", "your",
    "yours", "yourself", "yourselves", "he", "him", "his", "himself", "she", "her",
    "hers", "herself", "it", "its", "itself", "they", "them", "their", "theirs",
    "themselves", "what", "which", "who", "whom", "this", "that", "these", "those",
    "am", "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "having", "do", "does", "did", "doing", "a", "an", "the", "and", "but", "if",
    "or", "because", "as", "until", "while", "of", "at", "by", "for", "with",
    "about", "against", "between", "through", "during", "before", "after", "above",
    "below", "to", "from", "up", "down", "in", "out", "on", "off", "over", "under",
    "again", "further", "then", "once", "here", "there", "when", "where", "why",
    "how", "all", "both", "each", "few", "more", "most", "other", "some", "such",
    "no", "nor", "not", "only", "own", "same", "so", "than", "too", "very", "s",
    "t", "can", "will", "just", "don", "should", "now", "d", "ll", "m", "o", "re",
    "ve", "y", "ain", "aren", "couldn", "didn", "doesn", "hadn", "hasn", "haven",
    "isn", "ma", "mightn", "mustn", "needn", "shan", "shouldn", "wasn", "weren",
    "won", "wouldn", "also", "got", "get", "going", "go", "like", "know", "think",
    "thing", "things", "really", "yeah", "yes", "okay", "ok", "right", "well",
    "would", "could", "actually", "basically", "just", "kind", "sort", "um", "uh",
    "oh", "ah", "gonna", "wanna", "gotta", "let", "say", "said", "one", "two",
}

# Action-related keywords
ACTION_KEYWORDS = [
    "need to", "have to", "should", "will", "going to", "gonna", "plan to",
    "let's", "let me", "follow up", "schedule", "send", "email", "call",
    "meet", "set up", "check", "look into", "figure out", "make sure",
    "remind", "don't forget", "remember to", "deadline", "by friday",
    "by monday", "next week", "tomorrow", "asap",
]

# Positive / negative sentiment words
POSITIVE_WORDS = {
    "great", "good", "awesome", "amazing", "love", "enjoy", "happy", "excited",
    "fantastic", "wonderful", "excellent", "fun", "interesting", "cool", "nice",
    "glad", "perfect", "beautiful", "brilliant", "best", "impressive", "thrilled",
    "passionate", "grateful", "thankful", "appreciate", "positive", "helpful",
}
NEGATIVE_WORDS = {
    "bad", "terrible", "awful", "hate", "boring", "annoying", "frustrated",
    "difficult", "hard", "problem", "issue", "worry", "worried", "stress",
    "stressed", "tough", "unfortunately", "sad", "disappointed", "wrong",
    "fail", "failed", "worse", "worst", "struggle", "struggling", "concern",
}

# Question starters for generating responses
QUESTION_STARTERS = [
    "Can you tell me more about {}?",
    "What's your take on {}?",
    "How did you get into {}?",
    "That's interesting — what happened next with {}?",
    "What are you most excited about with {}?",
]


def get_session(sid):
    if sid not in sessions:
        sessions[sid] = {
            "transcript": [],
            "started_at": datetime.now().isoformat(),
        }
    return sessions[sid]


def tokenize(text):
    """Split text into lowercase words, stripping punctuation."""
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return [w for w in text.split() if w and w not in STOP_WORDS and len(w) > 1]


def extract_keyphrases(sentences):
    """Extract key phrases using bigrams and word frequency."""
    all_words = []
    bigrams = []
    for sent in sentences:
        words = tokenize(sent)
        all_words.extend(words)
        for i in range(len(words) - 1):
            bigram = f"{words[i]} {words[i+1]}"
            bigrams.append(bigram)

    word_freq = Counter(all_words)
    bigram_freq = Counter(bigrams)

    # Combine top unigrams and bigrams as topics
    top_words = [w for w, _ in word_freq.most_common(10)]
    top_bigrams = [b for b, c in bigram_freq.most_common(8) if c >= 1]

    return top_bigrams + top_words


def extract_topics(sentences):
    """Extract discussion topics from sentences."""
    keyphrases = extract_keyphrases(sentences)
    if not keyphrases:
        return {"topics": []}

    topics = []
    seen = set()
    for phrase in keyphrases[:6]:
        # Find the sentence that best represents this topic
        label = phrase.title()
        if label.lower() in seen:
            continue
        seen.add(label.lower())

        # Find a sentence containing this phrase for context
        context = ""
        for sent in sentences:
            if phrase in sent.lower():
                context = sent.strip()
                if len(context) > 100:
                    context = context[:100] + "..."
                break

        topics.append({
            "title": label,
            "description": context or f"Discussed during the conversation",
        })

        if len(topics) >= 5:
            break

    return {"topics": topics}


def suggest_responses(sentences):
    """Generate suggested follow-up responses based on recent topics."""
    if not sentences:
        return {"responses": []}

    # Focus on the last few sentences
    recent = sentences[-5:]
    keyphrases = extract_keyphrases(recent)

    responses = []
    for phrase in keyphrases[:5]:
        template = QUESTION_STARTERS[len(responses) % len(QUESTION_STARTERS)]
        responses.append(template.format(phrase))

    # Add a generic follow-up if we have few
    if len(responses) < 3:
        responses.extend([
            "That's a great point — could you elaborate on that?",
            "How do you see that evolving in the future?",
            "What advice would you give someone in a similar situation?",
        ])

    return {"responses": responses[:5]}


def generate_summary(sentences):
    """Generate a summary by picking the most representative sentences."""
    if not sentences:
        return {"summary": ""}

    if len(sentences) <= 3:
        return {"summary": " ".join(sentences)}

    # Score sentences by keyword density
    all_words = []
    for s in sentences:
        all_words.extend(tokenize(s))
    word_freq = Counter(all_words)

    scored = []
    for i, sent in enumerate(sentences):
        words = tokenize(sent)
        if not words:
            continue
        score = sum(word_freq[w] for w in words) / (len(words) + 1)
        # Slight boost for earlier and later sentences
        if i < 2 or i >= len(sentences) - 2:
            score *= 1.2
        scored.append((score, i, sent))

    scored.sort(reverse=True)
    # Pick top 3 sentences in original order
    top = sorted(scored[:3], key=lambda x: x[1])
    summary = " ".join(s.strip() for _, _, s in top)

    return {"summary": summary}


def extract_action_items(sentences):
    """Find sentences that contain action-oriented language."""
    items = []
    for sent in sentences:
        lower = sent.lower()
        for keyword in ACTION_KEYWORDS:
            if keyword in lower:
                items.append({
                    "task": sent.strip(),
                    "context": f"Mentioned keyword: \"{keyword}\"",
                })
                break
        if len(items) >= 8:
            break

    return {"action_items": items}


def analyze_insights(sentences):
    """Analyze mood, engagement, and patterns."""
    all_text = " ".join(sentences).lower()
    words = tokenize(all_text)
    word_set = set(words)

    # Sentiment
    pos_count = len(word_set & POSITIVE_WORDS)
    neg_count = len(word_set & NEGATIVE_WORDS)

    if pos_count > neg_count + 2:
        mood = "Positive and upbeat"
    elif neg_count > pos_count + 2:
        mood = "Somewhat negative or concerned"
    elif pos_count > 0 and neg_count > 0:
        mood = "Mixed — both positive and negative tones"
    else:
        mood = "Neutral and conversational"

    # Engagement based on transcript length and question marks
    question_count = sum(1 for s in sentences if "?" in s)
    if len(sentences) > 15 and question_count > 3:
        engagement = "High — active back-and-forth discussion"
    elif len(sentences) > 8:
        engagement = "Moderate — steady conversation"
    elif len(sentences) > 3:
        engagement = "Light — brief exchange"
    else:
        engagement = "Minimal — just getting started"

    # Observations
    observations = []
    avg_len = sum(len(s.split()) for s in sentences) / max(len(sentences), 1)
    observations.append(
        f"Average statement length: {avg_len:.0f} words across {len(sentences)} statements"
    )
    if question_count > 0:
        observations.append(f"{question_count} question(s) asked during the conversation")

    top_words = Counter(words).most_common(3)
    if top_words:
        top_str = ", ".join(f'"{w}"' for w, _ in top_words)
        observations.append(f"Most frequent terms: {top_str}")

    if pos_count > 0:
        pos_examples = list(word_set & POSITIVE_WORDS)[:3]
        observations.append(f"Positive language detected: {', '.join(pos_examples)}")
    if neg_count > 0:
        neg_examples = list(word_set & NEGATIVE_WORDS)[:3]
        observations.append(f"Concern-related language: {', '.join(neg_examples)}")

    return {"mood": mood, "engagement": engagement, "observations": observations}


def analyze_transcript(transcript_entries, analysis_type):
    """Run local analysis on the transcript."""
    sentences = [e["text"] for e in transcript_entries]

    analyzers = {
        "topics": extract_topics,
        "responses": suggest_responses,
        "summary": generate_summary,
        "action_items": extract_action_items,
        "insights": analyze_insights,
    }

    analyzer = analyzers.get(analysis_type)
    if not analyzer:
        return {"error": f"Unknown analysis type: {analysis_type}"}

    try:
        return analyzer(sentences)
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

    result = analyze_transcript(session["transcript"], analysis_type)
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

    for analysis_type in ["topics", "responses", "summary", "action_items", "insights"]:
        result = analyze_transcript(session["transcript"], analysis_type)
        emit("analysis_result", {"type": analysis_type, "data": result})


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
