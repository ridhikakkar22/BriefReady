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

# --- Guided clarification, preview approval, and starter project generation ---
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from fastapi import Response
from html import escape as html_escape

class ClarifyRequest(BaseModel):
    original_request: str = Field(min_length=15, max_length=12000)
    missing: list[dict] = Field(default_factory=list)
    unclear: list[dict] = Field(default_factory=list)
    answered: list[dict] = Field(default_factory=list)

class BuildRequest(BaseModel):
    project_name: str = Field(default="My Project", min_length=1, max_length=80)
    overview: str = Field(default="", max_length=3000)
    confirmed: list[str] = Field(default_factory=list, max_length=40)
    clarifications: list[dict] = Field(default_factory=list, max_length=40)
    deliverables: list[str] = Field(default_factory=list, max_length=40)
    approved: bool = False

NEXT_QUESTION_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "question": {"type": "STRING"},
        "reason": {"type": "STRING"},
        "complete": {"type": "BOOLEAN"}
    },
    "required": ["question", "reason", "complete"]
}

@app.post("/api/next-question")
def next_question(x: ClarifyRequest):
    unresolved = []
    for item in x.missing:
        if isinstance(item, dict):
            unresolved.append({
                "field": str(item.get("field", "")),
                "question": str(item.get("question", ""))
            })
    for item in x.unclear:
        if isinstance(item, dict):
            unresolved.append({
                "field": str(item.get("text", "Unclear requirement")),
                "question": str(item.get("why", "Please clarify this requirement."))
            })
    if not unresolved:
        return {"question": "", "reason": "No unresolved items were found in the analysis.", "complete": True}
    if not GEMINI_API_KEY:
        # Keep the guided workflow usable even if the AI provider is temporarily unavailable.
        asked_text = {str(value).strip().lower() for a in x.answered if isinstance(a, dict) for value in (a.get("field", ""), a.get("question", "")) if value}
        remaining = [u for u in unresolved if u["field"].strip().lower() not in asked_text and u["question"].strip().lower() not in asked_text]
        if not remaining:
            return {"question": "", "reason": "All identified questions have been asked. Any skipped items remain unresolved.", "complete": True}
        item = remaining[0]
        return {"question": item["question"] or f"Could you clarify {item['field']}?", "reason": f"This helps confirm {item['field']} before a preview is prepared.", "complete": False}

    prompt = (
        "You are BriefReady's careful requirements interviewer. Ask exactly ONE concise, high-impact "
        "question about an unresolved decision. Never repeat a question already asked, even if skipped. Do not ask something already answered. Do not infer an answer. "
        "If every unresolved item has been asked once, set complete=true and question to an empty string. Skipped items remain unresolved. "
        "Return only JSON matching the schema.\n"
        f"ORIGINAL REQUEST:\n{x.original_request}\n"
        f"UNRESOLVED ITEMS:\n{json.dumps(unresolved, ensure_ascii=False)}\n"
        f"ANSWERS ALREADY GIVEN:\n{json.dumps(x.answered, ensure_ascii=False)}"
    )
    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        raw = generate_with_fallback(client, prompt)
        result = json.loads(raw)
        if not isinstance(result, dict) or not isinstance(result.get("complete"), bool):
            raise ValueError("Invalid interviewer response")
        return {
            "question": str(result.get("question", "")),
            "reason": str(result.get("reason", "")),
            "complete": result["complete"]
        }
    except Exception:
        asked_text = {str(value).strip().lower() for a in x.answered if isinstance(a, dict) for value in (a.get("field", ""), a.get("question", "")) if value}
        remaining = [u for u in unresolved if u["field"].strip().lower() not in asked_text and u["question"].strip().lower() not in asked_text]
        if not remaining:
            return {"question": "", "reason": "All identified questions have been asked. Any skipped items remain unresolved.", "complete": True}
        item = remaining[0]
        return {"question": item["question"] or f"Could you clarify {item['field']}?", "reason": "AI follow-up is temporarily unavailable; this is a question from the original analysis.", "complete": False}

@app.post("/api/build")
def build_starter(x: BuildRequest):
    if not x.approved:
        raise HTTPException(status_code=403, detail="Approve the project scope before generating a starter project.")
    safe_name = "".join(ch.lower() if ch.isalnum() else "-" for ch in x.project_name).strip("-") or "my-project"
    safe_name = safe_name[:48]
    overview = html_escape(x.overview or "Project overview to be confirmed.")
    sections = []
    for index, item in enumerate(x.deliverables[:12], start=1):
        title = html_escape(item[:100])
        sections.append(f'<section id="deliverable-{index}"><h2>{title}</h2><p><!-- Add approved content for this deliverable. --></p></section>')
    for index, item in enumerate(x.confirmed[:12], start=1):
        sections.append(f'<section id="requirement-{index}"><h2>Confirmed requirement {index}</h2><p>{html_escape(item[:500])}</p></section>')
    for index, item in enumerate(x.clarifications[:20], start=1):
        if isinstance(item, dict):
            q = html_escape(str(item.get("question", ""))[:300])
            a = html_escape(str(item.get("answer", ""))[:500])
            sections.append(f'<section><h2>Client clarification {index}</h2><p><strong>{q}</strong></p><p>{a}</p></section>')
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html_escape(x.project_name)}</title><link rel="stylesheet" href="styles.css"></head>
<body><header><a class="brand">{html_escape(x.project_name)}</a><nav><a href="#overview">Overview</a><a href="#work">Scope</a></nav></header>
<main><section class="hero" id="overview"><p class="eyebrow">APPROVED PROJECT STARTER</p><h1>{html_escape(x.project_name)}</h1><p>{overview}</p></section>
<div id="work"><h2>Approved scope</h2>{''.join(sections) or '<p>Add approved project sections here.</p>'}</div>
<footer>Starter generated by BriefReady · Review and complete before production use.</footer></main></body></html>"""
    css = """*{box-sizing:border-box}body{margin:0;background:#f5f7fb;color:#17243a;font:16px/1.6 Arial,sans-serif}header{display:flex;justify-content:space-between;align-items:center;padding:18px max(6vw,20px);background:white;border-bottom:1px solid #e2e8f0}nav{display:flex;gap:20px}a{color:#315be8;text-decoration:none}.brand{font-weight:700;color:#17243a}main{max-width:960px;margin:48px auto;padding:0 22px}.hero,section{background:white;border:1px solid #e2e8f0;border-radius:16px;padding:28px;margin:16px 0}.eyebrow{color:#315be8;font-size:12px;font-weight:700;letter-spacing:1.5px}h1{font-size:clamp(36px,6vw,58px);line-height:1.1;margin:8px 0 14px}h2{font-size:21px}footer{text-align:center;color:#718096;font-size:13px;padding:30px}@media(max-width:600px){header{align-items:flex-start;gap:10px;flex-direction:column}main{margin:25px auto}}"""
    readme = f"""# {x.project_name}

Starter project generated by BriefReady after scope approval.

## Included
- Responsive HTML landing page
- Basic CSS styling
- Approved project overview, requirements, deliverables and clarifications as starter sections

## Next steps
1. Review every generated section against the approved brief.
2. Add the actual application logic, data handling and integrations.
3. Test accessibility, security and responsive behaviour.
4. Do not treat this starter as a production-ready application.

## Scope notes
This starter includes only the information approved in the BriefReady workflow. Any unanswered or out-of-scope decisions must be clarified separately.
"""
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr(f"{safe_name}/index.html", page)
        archive.writestr(f"{safe_name}/styles.css", css)
        archive.writestr(f"{safe_name}/README.md", readme)
    buffer.seek(0)
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}-starter.zip"'}
    )
