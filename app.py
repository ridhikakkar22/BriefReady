
import json
import os
import urllib.request
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

app = FastAPI(title="BriefReady", version="2.0.0")

from round3 import router as round3_router
app.include_router(round3_router)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openrouter/free").strip()


class Request(BaseModel):
    request: str = Field(min_length=15, max_length=12000)


RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "original_request": {"type": "STRING"},
        "confirmed": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "text": {"type": "STRING"},
                    "evidence": {"type": "STRING"}
                },
                "required": ["text", "evidence"]
            }
        },
        "unclear": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "text": {"type": "STRING"},
                    "evidence": {"type": "STRING"},
                    "why": {"type": "STRING"}
                },
                "required": ["text", "evidence", "why"]
            }
        },
        "missing": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "field": {"type": "STRING"},
                    "question": {"type": "STRING"},
                    "status": {"type": "STRING"}
                },
                "required": ["field", "question", "status"]
            }
        },
        "deliverables": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "item": {"type": "STRING"},
                    "done": {"type": "BOOLEAN"}
                },
                "required": ["item", "done"]
            }
        },
        "questions": {"type": "ARRAY", "items": {"type": "STRING"}},
        "brief": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "label": {"type": "STRING"},
                    "value": {"type": "STRING"}
                },
                "required": ["label", "value"]
            }
        },
        "notice": {"type": "STRING"}
    },
    "required": [
        "original_request", "confirmed", "unclear", "missing",
        "deliverables", "questions", "brief", "notice"
    ]
}

SYSTEM_INSTRUCTIONS = """
You are BriefReady, a careful business requirements analyst.
Turn a client's informal project request into a structured, evidence-based project brief.

Rules:
1. Treat only explicitly stated requirements as confirmed. Do not invent details.
2. For every confirmed item, quote the exact supporting phrase from the original request in evidence.
3. Put vague, subjective, conflicting, or ambiguous wording in unclear. Quote its exact original phrase in evidence and explain why it needs clarification.
4. Identify genuinely missing information relevant to this project type. Tailor missing fields to the project:
   - For ecommerce/clothing stores consider payment methods/gateway, product catalogue and variants,
     stock/inventory, shipping/delivery, returns/refunds, taxes, customer accounts/guest checkout,
     order notifications, admin management, and product images/content.
   - For booking systems consider availability, time zones, cancellation rules, reminders, and payment.
   - For dashboards consider data sources, metrics, user roles, refresh frequency, and exports.
   Do not mark something missing if it is already clearly specified.
5. Ask concise, non-duplicated client questions. Combine related gaps where useful.
6. Create an actionable deliverables checklist. Do not merely repeat the entire request as one checklist item.
7. Populate the editable brief with useful sections: Project overview, Confirmed scope,
   Unclear items to resolve, Missing decisions, Suggested deliverables, and Assumptions (if any).
8. Keep wording neutral and practical. Do not pretend assumptions are client-confirmed.
9. Return only data matching the required JSON schema. Do not use markdown fences.
"""


def _validate_analysis(result: dict, project_request: str) -> dict:
    required_lists = (
        "confirmed", "unclear", "missing",
        "deliverables", "questions", "brief"
    )
    if not isinstance(result, dict) or any(
        not isinstance(result.get(key), list) for key in required_lists
    ):
        raise ValueError("AI returned an unexpected analysis structure.")

    result["original_request"] = project_request.strip()
    result.setdefault(
        "notice",
        "AI-generated first draft. Verify every requirement with the client before approval."
    )
    return result



def _ask_openrouter(prompt: str) -> dict:
    if not OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not configured.")

    payload = {
        "model": OPENROUTER_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    SYSTEM_INSTRUCTIONS
                    + "\nReturn a concise, complete JSON object only. "
                    "Do not include explanations or lengthy reasoning."
                )
            },
            {"role": "user", "content": prompt}
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.2,
        "max_tokens": 6000,
        "reasoning_effort": "low"
    }

    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://briefready.app",
            "X-Title": "BriefReady"
        },
        method="POST"
    )

    with urllib.request.urlopen(req, timeout=120) as response:
        api_data = json.loads(response.read().decode("utf-8"))

    choices = api_data.get("choices") or []

    if not choices:
        raise ValueError(
            f"OpenRouter returned no choices: "
            f"{api_data.get('error', 'unknown error')}"
        )

    choice = choices[0]
    message = choice.get("message") or {}
    content = message.get("content")

    if isinstance(content, str):
        raw_text = content.strip()
    elif isinstance(content, list):
        raw_text = "\n".join(
            item["text"]
            for item in content
            if isinstance(item, dict)
            and isinstance(item.get("text"), str)
        ).strip()
    else:
        raw_text = ""

    if not raw_text:
        print("OPENROUTER EMPTY RESPONSE:", {
            "model": api_data.get("model"),
            "finish_reason": choice.get("finish_reason"),
            "usage": api_data.get("usage"),
            "message_keys": list(message.keys())
        })

        raise ValueError(
            f"OpenRouter returned empty content. "
            f"Finish reason: {choice.get('finish_reason')}"
        )

    # Handle JSON wrapped in Markdown code fences.
    if raw_text.startswith("```"):
        raw_text = raw_text.split("\n", 1)[-1]
        if raw_text.rstrip().endswith("```"):
            raw_text = raw_text.rstrip()[:-3].strip()

    try:
        result = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"OpenRouter returned invalid JSON: {exc}"
        ) from exc

    if not isinstance(result, dict):
        raise ValueError("OpenRouter response must be a JSON object.")

    print("OpenRouter response successfully parsed.")
    print("OpenRouter model used:", api_data.get("model"))

    return result


def analyze_with_gemini(project_request: str) -> dict:
    prompt = (
        f"{SYSTEM_INSTRUCTIONS}\n\n"
        "Analyse this client request. Preserve exact evidence phrases and do not add facts.\n"
        "Return only a valid JSON object matching the required analysis structure.\n\n"
        f"CLIENT REQUEST:\n{project_request}"
    )

    # Primary provider: Gemini.
    if GEMINI_API_KEY:
        try:
            client = genai.Client(
                api_key=GEMINI_API_KEY,
                http_options=types.HttpOptions(
                    retry_options=types.HttpRetryOptions(
                        attempts=2,
                        initial_delay=1.0,
                        max_delay=3.0,
                        exp_base=2,
                        http_status_codes=[408, 500, 502, 503, 504],
                    ),
                    timeout=60000,
                ),
            )

            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=RESPONSE_SCHEMA,
                    temperature=0.2,
                    max_output_tokens=6000,
                ),
            )

            if not response.text or not response.text.strip():
                raise ValueError("Gemini returned an empty response.")

            result = _validate_analysis(
                json.loads(response.text), project_request
            )
            print(f"Analysis completed using Gemini ({GEMINI_MODEL}).")
            return result

        except Exception as exc:
            print(f"Gemini failed: {type(exc).__name__}: {exc}")
            print("Trying OpenRouter backup...")

    else:
        print("Gemini API key is not configured. Trying OpenRouter backup...")

    # Backup provider: OpenRouter.
    try:
        result = _validate_analysis(
            _ask_openrouter(prompt), project_request
        )
        print(f"Analysis completed using OpenRouter ({OPENROUTER_MODEL}).")
        return result

    except Exception as exc:
        print(f"OpenRouter failed: {type(exc).__name__}: {exc}")
        raise HTTPException(
            status_code=502,
            detail="Both Gemini and OpenRouter failed. Check the server terminal and API configuration."
        ) from exc


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "primary_provider": "Gemini",
        "gemini_configured": bool(GEMINI_API_KEY),
        "gemini_model": GEMINI_MODEL,
        "backup_provider": "OpenRouter",
        "openrouter_configured": bool(OPENROUTER_API_KEY),
        "openrouter_model": OPENROUTER_MODEL
    }


@app.post("/api/analyze")
def run(x: Request):
    return analyze_with_gemini(x.request)


@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")


app.mount(
    "/static",
    StaticFiles(directory=ROOT / "static"),
    name="static"
)
