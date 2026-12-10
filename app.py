import json
import os
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from dotenv import load_dotenv

from google import genai
from google.genai import types

ROOT = Path(__file__).parent
load_dotenv(ROOT / '.env')
app = FastAPI(title="BriefReady", version="2.0.0")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_FALLBACK_MODEL = os.getenv(
    "GEMINI_FALLBACK_MODEL",
    ""
).strip()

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

def generate_with_fallback(client, prompt):
    models = [GEMINI_MODEL]

    if GEMINI_FALLBACK_MODEL and GEMINI_FALLBACK_MODEL != GEMINI_MODEL:
        models.append(GEMINI_FALLBACK_MODEL)

    last_error = None

    for model in models:
        for attempt in range(2):
            try:
                print(f"Trying Gemini model: {model}")

                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=RESPONSE_SCHEMA,
                        temperature=0.2,
                        max_output_tokens=6000,
                    ),
                )

                if not response.text:
                    raise ValueError("Empty Gemini response.")

                print(f"Gemini success: {model}")
                return response.text

            except Exception as exc:
                last_error = exc
                print(
                    f"Model {model}, attempt {attempt + 1} failed: "
                    f"{type(exc).__name__}"
                )

                if attempt == 0:
                    time.sleep(2)

        print(f"Switching to fallback model: {model}")

    raise last_error

def analyze_with_gemini(project_request: str) -> dict:
    if not GEMINI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Gemini API is not configured. Add GEMINI_API_KEY to your .env file and restart BriefReady."
        )

    client = genai.Client(api_key=GEMINI_API_KEY)
    prompt = (
        f"{SYSTEM_INSTRUCTIONS}\n\n"
        "Analyse this client request. Preserve exact evidence phrases and do not add facts.\n\n"
        f"CLIENT REQUEST:\n{project_request}"
    )

   
    try:
        raw_text = generate_with_fallback(client, prompt)
        result = json.loads(raw_text)

    except HTTPException:
        raise

    except Exception as exc:
        print(f"Gemini analysis error: {type(exc).__name__}: {exc}")

        raise HTTPException(
            status_code=502,
            detail="AI analysis is temporarily unavailable. Please try again shortly."
        ) from exc


    # Defensive checks and stable UI fields.
    required_lists = ("confirmed", "unclear", "missing", "deliverables", "questions", "brief")
    if not isinstance(result, dict) or any(not isinstance(result.get(k), list) for k in required_lists):
        raise HTTPException(status_code=502, detail="Gemini returned an unexpected response format. Please try again.")
    result["original_request"] = project_request.strip()
    result.setdefault("notice", "AI-generated first draft. Verify every requirement with the client before approval.")
    return result

@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "ai_provider": "Gemini",
        "configured": bool(GEMINI_API_KEY),
        "model": GEMINI_MODEL,
        "fallback_model": GEMINI_FALLBACK_MODEL or None
    }
@app.post("/api/analyze")
def run(x: Request):
    return analyze_with_gemini(x.request)

@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")

app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
