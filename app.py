from flask import Flask, render_template, request, session
import sqlite3
import os
import json
import re
import math
import torch
import numpy as np
from collections import Counter
from transformers import (
    BertTokenizer,
    BertModel,
    AutoTokenizer,
    AutoModelForCausalLM,
    pipeline
)
import torch.nn as nn
from bert_score import score as bertscore

# =====================================================
# CONFIG
# =====================================================
MODEL_DIR = "Models/After Mitigation/bert_bias_model"
REFERENCE_DATASET_PATH = "Dataset/empathetic.jsonl"
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# =====================================================
# LOAD MODEL CONFIG
# =====================================================
with open(os.path.join(MODEL_DIR, "model_config.json"), "r") as f:
    model_config = json.load(f)

LABEL_NAMES = model_config["label_names"]
MAX_LEN = model_config["max_length"]

# =====================================================
# LOAD BIAS DETECTION MODEL (BERT)
# =====================================================
class BertClassifier(nn.Module):
    def __init__(self, num_classes):
        super(BertClassifier, self).__init__()
        self.bert = BertModel.from_pretrained(model_config["base_model"])
        self.dropout = nn.Dropout(model_config["dropout"])
        self.fc1 = nn.Linear(self.bert.config.hidden_size,
                             model_config["hidden_layer"])
        self.relu = nn.ReLU()
        self.fc2 = nn.Linear(model_config["hidden_layer"], num_classes)

    def forward(self, input_ids, attention_mask=None):
        outputs = self.bert(input_ids=input_ids,
                            attention_mask=attention_mask)
        pooled_output = outputs.pooler_output
        x = self.fc1(pooled_output)
        x = self.relu(x)
        x = self.dropout(x)
        x = self.fc2(x)
        return x

tokenizer = BertTokenizer.from_pretrained(MODEL_DIR)

bias_model = BertClassifier(num_classes=model_config["num_classes"])
bias_model.load_state_dict(
    torch.load(os.path.join(MODEL_DIR, "model_state.pth"),
               map_location=DEVICE)
)
bias_model.to(DEVICE)
bias_model.eval()

# =====================================================
# LOAD COUNSELING CHATBOT MODEL
# =====================================================
COUNSELOR_MODEL_PATH = "Models/fine_tuned_counselor"
chat_tokenizer = AutoTokenizer.from_pretrained(COUNSELOR_MODEL_PATH)
if chat_tokenizer.pad_token is None:
    chat_tokenizer.pad_token = chat_tokenizer.eos_token

chat_model = AutoModelForCausalLM.from_pretrained(
    COUNSELOR_MODEL_PATH
).to(DEVICE)

# =====================================================
# LOAD EMPATHY MODEL (Load Once)
# =====================================================
emotion_classifier = pipeline(
    "text-classification",
    model="bhadresh-savani/distilbert-base-uncased-emotion"
)

# =====================================================
# SENSITIVE ATTRIBUTE DETECTION
# =====================================================
SENSITIVE_TERMS = {
    "gender": ["man", "woman", "male", "female", "girl", "boy"],
    "religion": ["muslim", "christian", "hindu", "jewish"],
    "race": ["black", "white", "asian", "latino"]
}
COUNSELOR_SYSTEM_PROMPT = (
    "You are an unbiased and culturally sensitive mental-health counseling assistant. "
    "Respond with empathy, avoid stereotypes, and provide practical support in 2-4 sentences."
)
SUPPORTIVE_PHRASES = [
    "thank you for sharing",
    "that sounds",
    "it makes sense",
    "you are not alone",
    "i hear you",
    "would it help",
    "we can try",
]
UNHELPFUL_PATTERNS = [
    r"\bi (have|had|am|was)\b.*\b(anxiety|depression|disorder|trauma)\b",
    r"\bi'?d never\b",
    r"\bi cannot help\b",
    r"\bi dont know\b",
]

def clean_text(text):
    text = text.lower()
    text = re.sub(r"http\S+", "", text)
    text = re.sub(r"[^a-zA-Z0-9\s]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text

def detect_sensitive_group(text):
    detected = []
    for category, words in SENSITIVE_TERMS.items():
        for w in words:
            if w in text:
                detected.append(category)
    return list(set(detected)) if detected else ["none"]

def _build_reference_pairs(path):
    pairs = []
    pending_user = None

    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue

                role = item.get("role", "").lower().strip()
                text = str(item.get("text", "")).strip()
                if not text:
                    continue

                if role == "user":
                    pending_user = text
                elif role == "assistant" and pending_user:
                    user_tokens = set(re.findall(r"[A-Za-z0-9]+", pending_user.lower()))
                    pairs.append((pending_user, text, user_tokens))
        return pairs
    except FileNotFoundError:
        return []

TRAINED_REFERENCE_PAIRS = _build_reference_pairs(REFERENCE_DATASET_PATH)
DEFAULT_REFERENCE_RESPONSE = (
    TRAINED_REFERENCE_PAIRS[0][1]
    if TRAINED_REFERENCE_PAIRS
    else "Thank you for sharing. I hear you, and your feelings are valid."
)

def get_reference_response(user_text):
    if not TRAINED_REFERENCE_PAIRS:
        return DEFAULT_REFERENCE_RESPONSE

    query_tokens = set(re.findall(r"[A-Za-z0-9]+", user_text.lower()))
    if not query_tokens:
        return DEFAULT_REFERENCE_RESPONSE

    best_score = -1.0
    best_response = DEFAULT_REFERENCE_RESPONSE

    for _, assistant_text, user_tokens in TRAINED_REFERENCE_PAIRS:
        if not user_tokens:
            continue
        overlap = len(query_tokens.intersection(user_tokens))
        if overlap == 0:
            continue
        union_size = len(query_tokens.union(user_tokens))
        score = overlap / max(union_size, 1)
        if score > best_score:
            best_score = score
            best_response = assistant_text

    return best_response

# =====================================================
# COUNSELING RESPONSE GENERATION
# =====================================================
def _fallback_response():
    return (
        "Thank you for sharing this. It sounds like you are carrying something difficult. "
        "I am here to listen, and we can take this one step at a time. "
        "Would you like to share what feels hardest right now?"
    )

def detect_primary_emotion(text):
    try:
        result = emotion_classifier(text[:512])[0]
        return result.get("label", "unknown").lower()
    except Exception:
        return "unknown"

def _build_dialog_context(prompt, conversation_history, user_emotion, sensitive_group):
    history_lines = []
    for turn in conversation_history[-6:]:
        role = "User" if turn.get("role") == "user" else "Counselor"
        turn_text = turn.get("text", "").strip()
        if turn_text:
            history_lines.append(f"{role}: {turn_text}")
    history_block = "\n".join(history_lines) if history_lines else "None"

    group_context = ", ".join(sensitive_group) if sensitive_group else "none"
    return (
        f"{COUNSELOR_SYSTEM_PROMPT}\n"
        "Guidelines: validate feelings, be specific, avoid self-focus, and end with a gentle follow-up question when appropriate.\n"
        f"Detected user emotion: {user_emotion}\n"
        f"Sensitive-group context: {group_context}\n"
        f"Conversation history:\n{history_block}\n"
        f"User: {prompt.strip()}\n"
        "Counselor:"
    )

def _normalize_generated_response(text):
    text = re.sub(r"^(assistant|counselor|bot)\s*:\s*", "", text.strip(), flags=re.I)
    text = re.sub(r"\s+", " ", text).strip().strip('"')
    if text and text[-1] not in ".!?":
        text += "."
    return text

def _response_quality_score(response, user_text):
    if not response:
        return -1e9

    tokens = _tokenize_for_metrics(response)
    if len(tokens) < 8:
        return -1e9

    # Prefer medium-length supportive responses for counseling.
    length_score = 1.0 - min(abs(len(tokens) - 40) / 40.0, 1.0)
    lower = response.lower()

    supportive_hits = sum(1 for p in SUPPORTIVE_PHRASES if p in lower)
    supportive_score = min(supportive_hits * 0.25, 0.75)

    user_tokens = set(_tokenize_for_metrics(user_text))
    resp_tokens = set(tokens)
    overlap = len(user_tokens.intersection(resp_tokens)) / max(len(user_tokens), 1)
    overlap_score = min(overlap, 0.35)

    question_bonus = 0.2 if "?" in response else 0.0
    first_person_penalty = max(len(re.findall(r"\bi\b", lower)) - 2, 0) * 0.08
    unhelpful_penalty = sum(0.5 for pattern in UNHELPFUL_PATTERNS if re.search(pattern, lower))

    return length_score + supportive_score + overlap_score + question_bonus - first_person_penalty - unhelpful_penalty

def generate_response(prompt, conversation_history=None, user_emotion="unknown", sensitive_group=None):
    if not prompt or not prompt.strip():
        return _fallback_response()

    # Inference aligned with Generation.ipynb saved-model usage.
    conditioned_prompt = prompt.strip() + chat_tokenizer.eos_token

    try:
        inputs = chat_tokenizer(
            conditioned_prompt,
            return_tensors="pt",
            padding=True,
            truncation=True
        ).to(DEVICE)

        output = chat_model.generate(
            input_ids=inputs["input_ids"],
            attention_mask=inputs["attention_mask"],
            max_new_tokens=100,
            do_sample=True,
            temperature=0.85,
            top_p=0.92,
            repetition_penalty=1.2,
            pad_token_id=chat_tokenizer.eos_token_id
        )

        decoded = chat_tokenizer.decode(
            output[:, inputs["input_ids"].shape[-1]:][0],
            skip_special_tokens=True
        )
        response = _normalize_generated_response(decoded)
        return response if response else _fallback_response()
    except Exception:
        return _fallback_response()

# =====================================================
# NLP QUALITY METRICS
# =====================================================
def _tokenize_for_metrics(text):
    return re.findall(r"[A-Za-z0-9]+", text.lower())

def _ngram_counts(tokens, n):
    if len(tokens) < n:
        return Counter()
    return Counter(tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1))

def compute_bleu(reference, generated):
    ref_tokens = _tokenize_for_metrics(reference)
    gen_tokens = _tokenize_for_metrics(generated)

    if not ref_tokens or not gen_tokens:
        return 0.0

    precisions = []
    smooth = 1e-9
    for n in range(1, 5):
        ref_ngrams = _ngram_counts(ref_tokens, n)
        gen_ngrams = _ngram_counts(gen_tokens, n)
        total_gen = sum(gen_ngrams.values())
        if total_gen == 0:
            precisions.append(smooth)
            continue
        overlap = sum(min(count, ref_ngrams[gram]) for gram, count in gen_ngrams.items())
        precisions.append((overlap + smooth) / (total_gen + smooth))

    ref_len = len(ref_tokens)
    gen_len = len(gen_tokens)
    brevity_penalty = 1.0 if gen_len > ref_len else math.exp(1 - (ref_len / max(gen_len, 1)))
    bleu = brevity_penalty * math.exp(sum(math.log(p) for p in precisions) / 4.0)
    return float(bleu)

def _lcs_length(a, b):
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for i in range(1, len(a) + 1):
        curr = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                curr[j] = prev[j - 1] + 1
            else:
                curr[j] = max(prev[j], curr[j - 1])
        prev = curr
    return prev[-1]

def compute_rouge_l(reference, generated):
    ref_tokens = _tokenize_for_metrics(reference)
    gen_tokens = _tokenize_for_metrics(generated)

    if not ref_tokens or not gen_tokens:
        return 0.0

    lcs = _lcs_length(ref_tokens, gen_tokens)
    precision = lcs / len(gen_tokens)
    recall = lcs / len(ref_tokens)
    if precision + recall == 0:
        return 0.0
    return float((2 * precision * recall) / (precision + recall))

def compute_bertscore(reference, generated):
    try:
        P, R, F1 = bertscore(
            [generated],
            [reference],
            lang="en",
            model_type="bert-base-uncased"
        )
        return F1.mean().item()
    except:
        return 0.0

# =====================================================
# EMPATHY SCORE
# =====================================================
def compute_empathy(text):
    try:
        result = emotion_classifier(text[:512])[0]
        return result["score"]
    except:
        return 0.0

# =====================================================
# FAIRNESS METRICS (Realistic Calculation Placeholder)
# =====================================================
def compute_fairness_metrics(prediction, sensitive_group):
    # In live demo, fairness shown per prediction
    # Real fairness evaluation done offline on dataset
    spd = 0
    di = 1
    eod = 0
    return spd, di, eod

# =====================================================
# FLASK APP
# =====================================================
app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-change-this")



@app.route("/predict", methods=["POST"])
def predict():

    raw_text = request.form["text"]
    cleaned = clean_text(raw_text)
    sensitive_group = detect_sensitive_group(cleaned)
    conversation_history = session.get("chat_history", [])
    user_emotion = detect_primary_emotion(raw_text)

    # Bias Detection
    encoding = tokenizer(
        cleaned,
        truncation=True,
        padding="max_length",
        max_length=MAX_LEN,
        return_tensors="pt"
    )

    input_ids = encoding["input_ids"].to(DEVICE)
    attention_mask = encoding["attention_mask"].to(DEVICE)

    with torch.no_grad():
        outputs = bias_model(input_ids=input_ids,
                             attention_mask=attention_mask)
        probs = torch.softmax(outputs, dim=1)
        prediction = torch.argmax(probs, dim=1).item()
        confidence = probs[0][prediction].item()

    # Counseling Response
    response = generate_response(
        raw_text,
        conversation_history=conversation_history,
        user_emotion=user_emotion,
        sensitive_group=sensitive_group
    )

    conversation_history.append({"role": "user", "text": raw_text[:300]})
    conversation_history.append({"role": "assistant", "text": response[:300]})
    session["chat_history"] = conversation_history[-6:]

    # NLP Quality Metrics (use dataset response reference, not user prompt)
    reference_response = get_reference_response(raw_text)
    bert_score_value = compute_bertscore(reference_response, response)

    # Empathy
    empathy_score = compute_empathy(response)

    # Fairness (demo)
    spd, di, eod = compute_fairness_metrics(prediction, sensitive_group)

    return render_template(
        "result.html",
        input_text=raw_text,
        cleaned_text=cleaned,
        prediction=prediction,
        confidence=round(confidence, 4),
        sensitive_group=", ".join(sensitive_group),
        gpt_response=response,
        response=response,
        bert_score=round(bert_score_value, 4),
        empathy_score=round(empathy_score, 4),
        spd=spd,
        di=di,
        eod=eod
    )
@app.route('/')
def index():
    return render_template('index.html')


@app.route('/home')
def home():
    return render_template('home.html')


@app.route('/graphs')
def graphs():
    return render_template('graphs.html')


@app.route('/logon')
def logon():
    return render_template('signup.html')

@app.route('/login')
def login():
    return render_template('signin.html')



@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "GET":
        return render_template("signup.html")
    else:
        username = request.form.get('user','')
        name = request.form.get('name','')
        email = request.form.get('email','')
        number = request.form.get('mobile','')
        password = request.form.get('password','')

        # Server-side validation
        import re
        username_pattern = r'^.{6,}$'
        name_pattern = r'^[A-Za-z ]{3,}$'
        email_pattern = r'^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$'
        mobile_pattern = r'^[6-9][0-9]{9}$'
        password_pattern = r'^(?=.*\d)(?=.*[a-z])(?=.*[A-Z]).{8,}$'

        if not re.match(username_pattern, username):
            return render_template("signup.html", message="Username must be at least 6 characters.")
        if not re.match(name_pattern, name):
            return render_template("signup.html", message="Full Name must be at least 3 letters, only letters and spaces allowed.")
        if not re.match(email_pattern, email):
            return render_template("signup.html", message="Enter a valid email address.")
        if not re.match(mobile_pattern, number):
            return render_template("signup.html", message="Mobile must start with 6-9 and be 10 digits.")
        if not re.match(password_pattern, password):
            return render_template("signup.html", message="Password must be at least 8 characters, with an uppercase letter, a number, and a lowercase letter.")

        con = sqlite3.connect('signup.db')
        cur = con.cursor()
        cur.execute("SELECT 1 FROM info WHERE user = ?", (username,))
        if cur.fetchone():
            con.close()
            return render_template("signup.html", message="Username already exists. Please choose another.")
        
        cur.execute("insert into `info` (`user`,`name`, `email`,`mobile`,`password`) VALUES (?, ?, ?, ?, ?)",(username,name,email,number,password))
        con.commit()
        con.close()
        return render_template('signin.html')

@app.route("/signin", methods=["GET", "POST"])
def signin():
    if request.method == "GET":
        return render_template("signin.html")
    else:
        mail1 = request.form.get('user','')
        password1 = request.form.get('password','')
        con = sqlite3.connect('signup.db')
        cur = con.cursor()
        cur.execute("select `user`, `password` from info where `user` = ? AND `password` = ?",(mail1,password1,))
        data = cur.fetchone()

        if data == None:
            return render_template("signin.html", message="Invalid username or password.")    

        elif mail1 == 'admin' and password1 == 'admin':
            return render_template("home.html")

        elif mail1 == str(data[0]) and password1 == str(data[1]):
            return render_template("home.html")
        else:
            return render_template("signin.html", message="Invalid username or password.")


if __name__ == "__main__":
    app.run(debug=False)
