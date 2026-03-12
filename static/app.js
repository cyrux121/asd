const socket = io();
let recognition = null;
let isListening = false;

// --- Web Speech API setup ---
function initSpeechRecognition() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
        setStatus("Speech recognition not supported in this browser. Use Chrome.");
        document.getElementById("btn-listen").disabled = true;
        return null;
    }

    const rec = new SpeechRecognition();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = "en-US";

    rec.onresult = (event) => {
        let interim = "";
        for (let i = event.resultIndex; i < event.results.length; i++) {
            const result = event.results[i];
            if (result.isFinal) {
                const text = result[0].transcript.trim();
                if (text) {
                    socket.emit("transcript_update", { text, is_final: true });
                    addTranscriptEntry(text);
                }
            } else {
                interim += result[0].transcript;
            }
        }
        document.getElementById("interim").textContent = interim ? `... ${interim}` : "";
    };

    rec.onerror = (event) => {
        if (event.error === "no-speech") return; // ignore silence
        console.error("Speech recognition error:", event.error);
        setStatus(`Error: ${event.error}`);
    };

    rec.onend = () => {
        // Auto-restart if still supposed to be listening
        if (isListening) {
            rec.start();
        }
    };

    return rec;
}

// --- UI Functions ---
function toggleListening() {
    const btn = document.getElementById("btn-listen");

    if (!isListening) {
        if (!recognition) {
            recognition = initSpeechRecognition();
            if (!recognition) return;
        }
        recognition.start();
        isListening = true;
        btn.classList.add("listening");
        btn.innerHTML = '<span class="dot"></span> Stop Listening';
        setStatus("Listening...");

        // Clear placeholder
        const area = document.getElementById("transcript");
        if (area.querySelector(".placeholder")) {
            area.innerHTML = "";
        }
    } else {
        recognition.stop();
        isListening = false;
        btn.classList.remove("listening");
        btn.innerHTML = '<span class="dot"></span> Start Listening';
        setStatus("Paused");
        document.getElementById("interim").textContent = "";
    }
}

function addTranscriptEntry(text) {
    const area = document.getElementById("transcript");
    const entry = document.createElement("div");
    entry.className = "transcript-entry";

    const time = new Date().toLocaleTimeString();
    entry.innerHTML = `<div class="time">${time}</div><div>${escapeHtml(text)}</div>`;
    area.appendChild(entry);
    area.scrollTop = area.scrollHeight;
}

function setStatus(msg) {
    document.getElementById("status").textContent = msg;
}

function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
}

// --- Analysis ---
function analyze(type) {
    const panel = document.getElementById(`${type}-content`);
    panel.innerHTML = '<p class="loading">Analyzing...</p>';
    socket.emit("analyze", { type });
}

function analyzeAll() {
    ["topics", "responses", "summary", "action_items", "insights"].forEach(type => {
        const panel = document.getElementById(`${type}-content`);
        panel.innerHTML = '<p class="loading">Analyzing...</p>';
    });
    socket.emit("analyze_all");
}

function clearSession() {
    socket.emit("clear_session");
    document.getElementById("transcript").innerHTML =
        '<p class="placeholder">Press "Start Listening" to begin capturing your conversation...</p>';
    document.getElementById("interim").textContent = "";
    ["topics", "responses", "summary", "action_items", "insights"].forEach(type => {
        document.getElementById(`${type}-content`).innerHTML =
            `<p class="placeholder">${getPlaceholder(type)}</p>`;
    });
    setStatus("Session cleared");
}

function getPlaceholder(type) {
    const labels = {
        topics: "Topics will appear after analysis",
        responses: "Response suggestions will appear after analysis",
        summary: "Summary will appear after analysis",
        action_items: "Action items will appear after analysis",
        insights: "Conversation insights will appear after analysis",
    };
    return labels[type] || "Waiting for analysis...";
}

// --- Render analysis results ---
function renderAnalysis(type, data) {
    const panel = document.getElementById(`${type}-content`);

    if (data.error) {
        panel.innerHTML = `<p class="error-text">${escapeHtml(data.error)}</p>`;
        return;
    }

    switch (type) {
        case "topics":
            if (data.topics && data.topics.length) {
                panel.innerHTML = data.topics.map(t =>
                    `<div class="topic-item">
                        <strong>${escapeHtml(t.title)}</strong>
                        <p>${escapeHtml(t.description)}</p>
                    </div>`
                ).join("");
            } else {
                panel.innerHTML = '<p class="placeholder">No topics identified yet</p>';
            }
            break;

        case "responses":
            if (data.responses && data.responses.length) {
                panel.innerHTML = data.responses.map(r =>
                    `<div class="response-item">${escapeHtml(r)}</div>`
                ).join("");
            } else {
                panel.innerHTML = '<p class="placeholder">No suggestions available</p>';
            }
            break;

        case "summary":
            if (data.summary) {
                panel.innerHTML = `<p class="summary-text">${escapeHtml(data.summary)}</p>`;
            } else {
                panel.innerHTML = '<p class="placeholder">No summary available</p>';
            }
            break;

        case "action_items":
            if (data.action_items && data.action_items.length) {
                panel.innerHTML = data.action_items.map(a =>
                    `<div class="action-item">
                        <strong>${escapeHtml(a.task)}</strong>
                        <p>${escapeHtml(a.context)}</p>
                    </div>`
                ).join("");
            } else {
                panel.innerHTML = '<p class="placeholder">No action items found</p>';
            }
            break;

        case "insights":
            let html = "";
            if (data.mood) html += `<span class="insight-badge mood-badge">Mood: ${escapeHtml(data.mood)}</span>`;
            if (data.engagement) html += `<span class="insight-badge engagement-badge">Engagement: ${escapeHtml(data.engagement)}</span>`;
            if (data.observations && data.observations.length) {
                html += '<div style="margin-top: 12px">';
                html += data.observations.map(o =>
                    `<div class="observation-item">${escapeHtml(o)}</div>`
                ).join("");
                html += "</div>";
            }
            panel.innerHTML = html || '<p class="placeholder">No insights available</p>';
            break;
    }
}

// --- Socket events ---
socket.on("status", (data) => setStatus(data.message));

socket.on("analysis_result", (data) => {
    renderAnalysis(data.type, data.data || data);
});

socket.on("connect", () => setStatus("Connected"));
socket.on("disconnect", () => setStatus("Disconnected"));
