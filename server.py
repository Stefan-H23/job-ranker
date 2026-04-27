import hashlib
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from PyPDF2 import PdfReader

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
JOBS_DIR = BASE_DIR / "jobs"
PROFILE_DIR = BASE_DIR / "profile"
CONFIG_PATH = BASE_DIR / "config.json"

app = Flask(__name__, static_folder="static")

# In-memory state
jobs_by_id = {}
job_source_map = {}  # id -> (file_path, index_in_file)
cv_text = ""
aspirations_text = ""
config = {}
profile_ready = False

analysis_state = {
    "running": False,
    "total": 0,
    "done": 0,
    "failures": [],
}
analysis_lock = threading.Lock()
file_locks: dict[Path, threading.Lock] = {}
file_locks_lock = threading.Lock()


def generate_job_id(title, company, url):
    key = f"{title or ''}|{company or ''}|{url or ''}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def load_config():
    global config
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            config = json.load(f)
    else:
        config = {"llm": {"provider": "bedrock", "model": "us.anthropic.claude-opus-4-6-v1", "region": "us-east-1", "max_concurrency": 5}}


def load_profile():
    global cv_text, aspirations_text, profile_ready
    cv_path = PROFILE_DIR / "cv.pdf"
    asp_path = PROFILE_DIR / "aspirations.txt"
    profile_ready = True

    if cv_path.exists():
        try:
            reader = PdfReader(str(cv_path))
            cv_text = "\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception as e:
            print(f"Warning: Could not read cv.pdf: {e}")
            cv_text = ""
            profile_ready = False
    else:
        print("Warning: profile/cv.pdf not found")
        cv_text = ""
        profile_ready = False

    if asp_path.exists():
        try:
            with open(asp_path, "r", encoding="utf-8") as f:
                aspirations_text = f.read()
        except Exception as e:
            print(f"Warning: Could not read aspirations.txt: {e}")
            aspirations_text = ""
            profile_ready = False
    else:
        print("Warning: profile/aspirations.txt not found")
        aspirations_text = ""
        profile_ready = False


def load_jobs():
    global jobs_by_id, job_source_map
    jobs_by_id = {}
    job_source_map = {}
    seen_keys = set()

    if not JOBS_DIR.exists():
        JOBS_DIR.mkdir(parents=True, exist_ok=True)
        return

    for json_file in sorted(JOBS_DIR.glob("*.json")):
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"Warning: Could not load {json_file.name}: {e}")
            continue

        entries = data if isinstance(data, list) else [data]

        for idx, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue

            title = entry.get("title", "")
            company = entry.get("company", "")
            url = entry.get("url", "")
            dup_key = f"{title}|{company}|{url}"

            if dup_key in seen_keys:
                continue

            seen_keys.add(dup_key)
            job_id = generate_job_id(title, company, url)
            jobs_by_id[job_id] = entry
            job_source_map[job_id] = (json_file, idx, isinstance(data, list))


def save_job_field(job_id, field, value):
    if job_id not in job_source_map:
        return False
    file_path, idx, is_list = job_source_map[job_id]
    with file_locks_lock:
        if file_path not in file_locks:
            file_locks[file_path] = threading.Lock()
        lock = file_locks[file_path]
    with lock:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if is_list:
                data[idx][field] = value
            else:
                data[field] = value
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            jobs_by_id[job_id][field] = value
            return True
        except Exception as e:
            print(f"Error saving {field} for job {job_id}: {e}")
            return False


def job_to_dict(job_id, entry):
    return {
        "id": job_id,
        "title": entry.get("title", ""),
        "company": entry.get("company", ""),
        "country": entry.get("country", ""),
        "city": entry.get("city", ""),
        "location_type": entry.get("location_type", ""),
        "salary_range": entry.get("salary_range", ""),
        "url": entry.get("url", ""),
        "datetime": entry.get("datetime", ""),
        "fit": entry.get("fit"),
        "interest": entry.get("interest"),
        "rating": entry.get("rating"),
    }


# --- LLM Providers ---

def build_llm_prompt(description, requirements, missing_fields=None):
    extraction_block = ""
    if missing_fields:
        parts = []
        if "city" in missing_fields or "country" in missing_fields or "location_type" in missing_fields:
            parts.append(
                '- "city": the city name mentioned in the job (e.g. "Newcastle Upon Tyne"), or "" if not mentioned\n'
                '- "country": the country (e.g. "United Kingdom"), or "" if not mentioned\n'
                '- "location_type": one of "remote", "hybrid", or "on-site" based on the description'
            )
        if "salary_range" in missing_fields:
            parts.append(
                '- "salary_range": the salary or compensation range as stated (e.g. "£70K/yr - £80K/yr"), or "" if not mentioned'
            )
        extraction_block = "\n\nAlso extract the following missing fields from the description:\n" + "\n".join(parts)

    return f"""You are a career advisor AI. Analyse the following job against the candidate's CV and aspirations.

## Candidate CV
{cv_text}

## Candidate Aspirations
{aspirations_text}

## Job Description
{description}

## Job Requirements
{requirements}

## Task
Rate this job on two dimensions:
1. **fit** (0-100): How well does the candidate's experience and skills match the job requirements?
2. **interest** (0-100): How well does this job align with the candidate's stated career aspirations?
{extraction_block}

Respond ONLY with a JSON object, no other text:
{{"fit": <number>, "interest": <number>, "fit_reason": "<one line>", "interest_reason": "<one line>"{', "city": "<string>", "country": "<string>", "location_type": "<string>"' if missing_fields and ("city" in missing_fields or "country" in missing_fields or "location_type" in missing_fields) else ""}{', "salary_range": "<string>"' if missing_fields and "salary_range" in missing_fields else ""}}}"""


def call_bedrock(description, requirements, missing_fields=None):
    import boto3
    llm_config = config.get("llm", {})
    region = llm_config.get("region", "us-east-1")
    model_id = llm_config.get("model", "us.anthropic.claude-opus-4-6-v1")

    client = boto3.client(
        "bedrock-runtime",
        region_name=region,
        aws_access_key_id=os.environ.get("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=os.environ.get("AWS_SECRET_ACCESS_KEY"),
        aws_session_token=os.environ.get("AWS_SESSION_TOKEN"),
    )

    prompt_text = build_llm_prompt(description, requirements, missing_fields)
    body = json.dumps({
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 500,
        "messages": [{"role": "user", "content": prompt_text}],
    })

    response = client.invoke_model(modelId=model_id, contentType="application/json", accept="application/json", body=body)
    result = json.loads(response["body"].read())
    text = result["content"][0]["text"]
    return parse_llm_response(text)


def call_openai(description, requirements, missing_fields=None):
    import httpx
    llm_config = config.get("llm", {})
    model = llm_config.get("model", "gpt-4o")
    api_key = os.environ.get("OPENAI_API_KEY", "")
    endpoint = llm_config.get("endpoint", "https://api.openai.com/v1/chat/completions")

    prompt_text = build_llm_prompt(description, requirements, missing_fields)
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt_text}],
        "max_tokens": 500,
        "temperature": 0.3,
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    resp = httpx.post(endpoint, json=payload, headers=headers, timeout=60)
    resp.raise_for_status()
    text = resp.json()["choices"][0]["message"]["content"]
    return parse_llm_response(text)


def call_mistral(description, requirements, missing_fields=None):
    import httpx
    llm_config = config.get("llm", {})
    model = llm_config.get("model", "mistral-large-latest")
    api_key = os.environ.get("MISTRAL_API_KEY", "")
    endpoint = llm_config.get("endpoint", "https://api.mistral.ai/v1/chat/completions")

    prompt_text = build_llm_prompt(description, requirements, missing_fields)
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt_text}],
        "max_tokens": 500,
        "temperature": 0.3,
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    resp = httpx.post(endpoint, json=payload, headers=headers, timeout=60)
    resp.raise_for_status()
    text = resp.json()["choices"][0]["message"]["content"]
    return parse_llm_response(text)


def parse_llm_response(text):
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        lines = [l for l in lines if not l.startswith("```")]
        text = "\n".join(lines)
    parsed = json.loads(text)
    fit = max(0, min(100, int(parsed["fit"])))
    interest = max(0, min(100, int(parsed["interest"])))
    extracted = {}
    for key in ("city", "country", "location_type", "salary_range"):
        if key in parsed and parsed[key]:
            extracted[key] = str(parsed[key]).strip()
    return fit, interest, extracted


def call_llm(description, requirements, missing_fields=None):
    provider = config.get("llm", {}).get("provider", "bedrock")
    if provider == "bedrock":
        return call_bedrock(description, requirements, missing_fields)
    elif provider == "openai":
        return call_openai(description, requirements, missing_fields)
    elif provider == "mistral":
        return call_mistral(description, requirements, missing_fields)
    else:
        raise ValueError(f"Unknown LLM provider: {provider}")


def analyse_job(job_id):
    entry = jobs_by_id.get(job_id)
    if not entry:
        return job_id, False, "Job not found"
    description = entry.get("description", "")
    requirements = entry.get("requirements", "")

    missing_fields = []
    if not entry.get("city") and not entry.get("country"):
        missing_fields.extend(["city", "country", "location_type"])
    if not entry.get("salary_range"):
        missing_fields.append("salary_range")

    try:
        fit, interest, extracted = call_llm(description, requirements, missing_fields or None)
        save_job_field(job_id, "fit", fit)
        save_job_field(job_id, "interest", interest)
        for key, value in extracted.items():
            if value and not entry.get(key):
                save_job_field(job_id, key, value)
        return job_id, True, None
    except Exception as e:
        return job_id, False, str(e)


def run_analysis(mode):
    with analysis_lock:
        if analysis_state["running"]:
            return
        analysis_state["running"] = True
        analysis_state["done"] = 0
        analysis_state["failures"] = []

    if mode == "new":
        target_ids = [jid for jid, entry in jobs_by_id.items() if entry.get("fit") is None or entry.get("interest") is None]
    else:
        target_ids = list(jobs_by_id.keys())

    with analysis_lock:
        analysis_state["total"] = len(target_ids)

    if not target_ids:
        with analysis_lock:
            analysis_state["running"] = False
        return

    max_workers = config.get("llm", {}).get("max_concurrency", 5)

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(analyse_job, jid): jid for jid in target_ids}
        for future in as_completed(futures):
            job_id, success, error = future.result()
            with analysis_lock:
                analysis_state["done"] += 1
                if not success:
                    analysis_state["failures"].append({"id": job_id, "error": error})

    with analysis_lock:
        analysis_state["running"] = False


# --- Routes ---

@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/api/jobs")
def get_jobs():
    result = [job_to_dict(jid, entry) for jid, entry in jobs_by_id.items()]
    return jsonify(result)


@app.route("/api/profile")
def get_profile():
    return jsonify({
        "cv_loaded": bool(cv_text),
        "aspirations_loaded": bool(aspirations_text),
        "profile_ready": profile_ready,
    })


@app.route("/api/config")
def get_config():
    llm = config.get("llm", {})
    return jsonify({
        "provider": llm.get("provider", "bedrock"),
        "model": llm.get("model", ""),
        "max_concurrency": llm.get("max_concurrency", 5),
    })


@app.route("/api/jobs/<job_id>/rating", methods=["PUT"])
def set_rating(job_id):
    if job_id not in jobs_by_id:
        return jsonify({"error": "Job not found"}), 404
    data = request.get_json()
    if not data:
        return jsonify({"error": "Missing JSON body"}), 400
    rating = data.get("rating")
    if rating not in ("applied", "dismissed", "maybe", None):
        return jsonify({"error": "Invalid rating"}), 400
    if save_job_field(job_id, "rating", rating):
        return jsonify({"ok": True, "rating": rating})
    return jsonify({"error": "Failed to save rating"}), 500


@app.route("/api/reload")
def reload_jobs():
    global jobs_by_id, job_source_map, file_locks
    jobs_by_id = {}
    job_source_map = {}
    file_locks = {}
    load_jobs()
    return jsonify({"jobs_loaded": len(jobs_by_id)})


@app.route("/api/analyse", methods=["POST"])
def start_analysis():
    if not profile_ready:
        return jsonify({"error": "Profile not ready. Ensure cv.pdf and aspirations.txt are in the profile/ folder."}), 400
    with analysis_lock:
        if analysis_state["running"]:
            return jsonify({"error": "Analysis already running"}), 409

    data = request.get_json() or {}
    mode = data.get("mode", "new")
    if mode not in ("all", "new"):
        return jsonify({"error": "Invalid mode"}), 400

    thread = threading.Thread(target=run_analysis, args=(mode,), daemon=True)
    thread.start()
    return jsonify({"ok": True, "mode": mode})


@app.route("/api/analyse/status")
def analysis_status():
    with analysis_lock:
        return jsonify({
            "running": analysis_state["running"],
            "total": analysis_state["total"],
            "done": analysis_state["done"],
            "failures": list(analysis_state["failures"]),
        })


# --- Startup ---

def startup():
    load_config()
    load_profile()
    load_jobs()
    print(f"Loaded {len(jobs_by_id)} jobs")
    print(f"Profile ready: {profile_ready}")


startup()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
