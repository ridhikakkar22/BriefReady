
import html
import io
import json
import os
import re
import zipfile
import urllib.request
import urllib.error
from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from google import genai
from pydantic import BaseModel, Field

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

router = APIRouter(prefix="/api", tags=["Round 3"])


# ---------- Request models ----------

class Answer(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1, max_length=3000)


class ClarifyRequest(BaseModel):
    analysis: dict
    answers: list[Answer] = Field(default_factory=list)


class PreviewRequest(BaseModel):
    original_request: str = Field(min_length=15, max_length=12000)
    analysis: dict
    answers: list[Answer] = Field(default_factory=list)


class PreviewSection(BaseModel):
    heading: str = Field(max_length=100)
    description: str = Field(max_length=500)


class ConceptPreview(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    tagline: str = Field(max_length=200)
    sections: list[PreviewSection] = Field(min_length=1, max_length=6)
    call_to_action: str = Field(max_length=100)


class BuildRequest(BaseModel):
    approved: bool = False
    preview: ConceptPreview
    original_request: str = Field(min_length=15, max_length=12000)
    answers: list[Answer] = Field(default_factory=list)


# ---------- AI helper: Gemini + OpenRouter fallback ----------

def ask_gemini(prompt: str) -> str:
    """
    Try Gemini first. If Gemini is unavailable or its quota is exhausted,
    automatically use OpenRouter as the backup provider.
    """
    openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    openrouter_model = os.getenv("OPENROUTER_MODEL", "openrouter/free").strip()

    # Primary provider: Gemini
    if GEMINI_API_KEY:
        try:
            client = genai.Client(api_key=GEMINI_API_KEY)
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt
            )

            if not response.text or not response.text.strip():
                raise ValueError("Empty Gemini response.")

            print(f"Round 3 completed using Gemini ({GEMINI_MODEL}).")
            return response.text

        except Exception as exc:
            print(f"Round 3 Gemini error: {type(exc).__name__}: {exc}")
            print("Trying OpenRouter backup...")

    else:
        print("Gemini API key is not configured. Trying OpenRouter backup...")

    # Backup provider: OpenRouter
    if not openrouter_api_key:
        raise HTTPException(
            status_code=503,
            detail="Gemini is unavailable and OPENROUTER_API_KEY is not configured."
        )

    payload = {
        "model": openrouter_model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are BriefReady, a careful product and website planning assistant. "
                    "Follow the user's instructions and return only the requested output. "
                    "When JSON is requested, return valid JSON without markdown fences."
                )
            },
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.2,
        "max_tokens": 6000
    }

    request = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://briefready.app",
            "X-Title": "BriefReady"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            api_result = json.loads(response.read().decode("utf-8"))

        choices = api_result.get("choices") or []
        if not choices:
            raise ValueError(
                f"OpenRouter returned no choices: {api_result.get('error', 'unknown error')}"
            )

        message = choices[0].get("message", {})
        content = message.get("content")

        if isinstance(content, list):
            content = "\n".join(
                item.get("text", "")
                for item in content
                if isinstance(item, dict)
            )

        if not isinstance(content, str) or not content.strip():
            raise ValueError("OpenRouter returned an empty response.")

        print(f"Round 3 completed using OpenRouter ({openrouter_model}).")
        return content

    except HTTPException:
        raise
    except Exception as exc:
        print(f"Round 3 OpenRouter error: {type(exc).__name__}: {exc}")
        raise HTTPException(
            status_code=502,
            detail="Both Gemini and OpenRouter failed during this step. Check the server terminal and API configuration."
        ) from exc


def parse_json_response(raw: str) -> dict:
    cleaned = raw.strip()

    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        result = json.loads(cleaned)
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object.")
        return result
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(
            status_code=502,
            detail="AI returned an invalid response. Please try again."
        ) from exc


# ---------- Improvement 1: Interactive clarification ----------

@router.post("/clarify")
def clarify(request: ClarifyRequest):
    candidates = []

    for question in request.analysis.get("questions", []):
        if isinstance(question, str) and question.strip():
            candidates.append(question.strip())

    for item in request.analysis.get("missing", []):
        if isinstance(item, dict):
            question = item.get("question")
            if isinstance(question, str) and question.strip():
                candidates.append(question.strip())

    # Remove exact duplicates while preserving question order.
    unique_questions = []
    seen = set()

    for question in candidates:
        key = re.sub(r"\s+", " ", question.strip().lower())
        if key not in seen:
            seen.add(key)
            unique_questions.append(question)

    answers = [
        {"question": item.question, "answer": item.answer}
        for item in request.answers
    ]

    answered_indices = set()

    # Use AI to identify questions already covered by previous answers.
    # Skip this call when no answers have been provided yet.
    if answers and unique_questions:
        prompt = f"""
You are checking a product clarification conversation.

Identify which pending questions have ALREADY been sufficiently answered
by the client's previous answers.

PENDING QUESTIONS:
{json.dumps(
    [{"index": i, "question": q}
     for i, q in enumerate(unique_questions)],
    ensure_ascii=False
)}

PREVIOUS QUESTION-ANSWER PAIRS:
{json.dumps(answers, ensure_ascii=False)}

Rules:
- Detect semantic duplicates, even when wording is different.
- A question is answered if a previous answer clearly addresses the
  same requirement or decision.
- Do not mark a question answered based on a vague or unrelated answer.
- Do not assume missing details.
- Return only valid JSON.

Required format:
{{"answered_indices": [0, 2]}}
"""

        try:
            result = parse_json_response(ask_gemini(prompt))
            indices = result.get("answered_indices", [])

            if isinstance(indices, list):
                answered_indices = {
                    index for index in indices
                    if isinstance(index, int)
                    and not isinstance(index, bool)
                    and 0 <= index < len(unique_questions)
                }

        except Exception as exc:
            # If AI checking fails, continue with exact duplicate filtering.
            print(f"Semantic clarification check skipped: {type(exc).__name__}")

    remaining_questions = [
        question
        for index, question in enumerate(unique_questions)
        if index not in answered_indices
    ]

    if not remaining_questions:
        return {
            "complete": True,
            "question": None,
            "remaining": 0,
            "message": "All identified clarification questions have been answered."
        }

    return {
        "complete": False,
        "question": remaining_questions[0],
        "remaining": len(remaining_questions),
        "message": "Please answer this question before continuing."
    }


# ---------- Improvement 2: Visual concept preview ----------

@router.post("/preview")
def create_preview(request: PreviewRequest):
    answers_text = "\n".join(
        f"Q: {item.question}\nA: {item.answer}"
        for item in request.answers
    ) or "No clarification answers supplied."

    confirmed = request.analysis.get("confirmed", [])
    confirmed_text = json.dumps(confirmed, ensure_ascii=False)

    prompt = f"""
You are a product concept designer.

Create a lightweight visual website/app concept based only on the
client's request, the confirmed requirements and the answers.

CLIENT REQUEST:
{request.original_request}

CONFIRMED REQUIREMENTS:
{confirmed_text}

CLIENT CLARIFICATION ANSWERS:
{answers_text}

Return ONLY valid JSON with this structure:
{{
  "title": "Short product name",
  "tagline": "One-sentence concept description",
  "sections": [
    {{
      "heading": "Section heading",
      "description": "Short description of what this section displays"
    }}
  ],
  "call_to_action": "Button text"
}}

Rules:
- Include 2 to 5 relevant sections.
- Do not invent confirmed business features.
- Clearly treat this as a concept, not a finished product.
- Use concise, client-friendly language.
- Do not include HTML, CSS, JavaScript or markdown.
"""

    raw = ask_gemini(prompt)
    data = parse_json_response(raw)

    try:
        preview = ConceptPreview.model_validate(data)
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="The generated concept did not pass validation. Please try again."
        ) from exc

    return {
        "preview": preview.model_dump(),
        "notice": "Concept preview only. Review the scope and approve it before generating starter code."
    }


# ---------- Improvement 3: Approval-gated starter builder ----------

@router.post("/build")
def build_starter(request: BuildRequest):
    if request.approved is not True:
        raise HTTPException(
            status_code=403,
            detail="Approval is required before starter code can be generated."
        )

    preview = request.preview

    title = html.escape(preview.title)
    tagline = html.escape(preview.tagline)
    cta = html.escape(preview.call_to_action)

    # Detect the type of project using the original request and answers.
    project_text = (
        request.original_request + " " + str(request.answers)
    ).lower()

    is_bakery = any(
        word in project_text
        for word in [
            "bakery", "baker", "cake", "pastry",
            "sweet crumbs", "baked goods"
        ]
    )

    if is_bakery:
        products = [
            ("Strawberry Dream Cake", "A soft vanilla sponge with fresh strawberry cream.", "₹850"),
            ("Chocolate Truffle", "Rich chocolate layers finished with silky ganache.", "₹950"),
            ("Classic Butter Croissant", "A golden, flaky, buttery bakery favourite.", "₹120"),
            ("Blueberry Cheesecake", "Creamy cheesecake with a blueberry topping.", "₹320"),
            ("Red Velvet Cupcakes", "Soft red velvet cupcakes with cream cheese frosting.", "₹180"),
            ("Custom Celebration Cake", "A personalised cake made for your special moments.", "Price on request")
        ]

        product_cards = ""

        product_images = [
            ("https://images.unsplash.com/photo-1578985545062-69928b1d9587", "Strawberry cream cake"),
            ("https://images.unsplash.com/photo-1578985545062-69928b1d9587", "Chocolate truffle cake"),
            ("https://images.unsplash.com/photo-1555507036-ab1f4038808a", "Fresh croissants"),
            ("https://images.unsplash.com/photo-1533134242443-d4fd215305ad", "Blueberry cheesecake"),
            ("https://images.unsplash.com/photo-1486427944299-d1955d23e34d", "Red velvet cupcakes"),
            ("https://images.unsplash.com/photo-1464349095431-e9a21285b5f3", "Custom celebration cake")
        ]

        for index, (name, description, price) in enumerate(products):
            image_url, image_alt = product_images[index]

            product_cards += f"""
            <article class="product-card">
                <div class="product-image">
                    <img src="{image_url}?auto=format&fit=crop&w=900&q=80"
                         alt="{image_alt}" loading="lazy">
                </div>
                <div class="product-info">
                    <h3>{html.escape(name)}</h3>
                    <p>{html.escape(description)}</p>
                    <strong>{html.escape(price)}</strong>
                </div>
            </article>
            """

        enquiry_options = [
            "General Enquiry",
            "Product & Menu Enquiry",
            "Custom Cake Enquiry",
            "Birthday & Celebration Cakes",
            "Wedding & Event Cakes",
            "Bulk & Corporate Orders",
            "Pricing & Availability",
            "Feedback or Suggestions",
            "Other"
        ]

        options_html = "".join(
            f'<option value="{html.escape(option)}">{html.escape(option)}</option>'
            for option in enquiry_options
        )

        page = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="description" content="{tagline}">
    <meta name="theme-color" content="#f8eee9">
    <title>{title}</title>
    <link rel="stylesheet" href="styles.css">
</head>
<body>

<header class="site-header">
    <nav class="navbar">
        <a class="brand" href="#home">Sweet Crumbs<span>.</span></a>
        <div class="nav-links">
            <a href="#products">Our Bakes</a>
            <a href="#about">Our Story</a>
            <a href="#contact">Contact</a>
        </div>
        <a class="nav-cta" href="#contact">Let's Talk ↗</a>
    </nav>
</header>

<main>
    <section class="hero" id="home">
        <div class="hero-content">
            <span class="eyebrow">BAKED WITH LOVE · MADE WITH CARE</span>
            <h1>A little sweetness<br>in every moment.</h1>
            <p>Discover thoughtfully crafted bakes, beautiful celebration cakes
            and little treats made to make your day special.</p>
            <a class="button" href="#products">Explore our bakes</a>
            <a class="text-link" href="#contact">Enquire about a custom cake ↗</a>
        </div>
        <div class="hero-art">
            <div class="cake-illustration">✿</div>
            <span>Freshly baked, just for you.</span>
        </div>
    </section>

    <section class="section" id="products">
        <div class="section-heading">
            <span class="eyebrow">A TASTE OF SWEETNESS</span>
            <h2>Our favourite bakes</h2>
            <p>A little something for every craving and celebration.</p>
        </div>
        <div class="product-grid">
            {product_cards}
        </div>
        <p class="small-note">Sample products and prices for demonstration.
        Final menu and prices to be confirmed.</p>
    </section>

    <section class="custom-section">
        <div>
            <span class="eyebrow">MADE FOR YOUR MOMENTS</span>
            <h2>Dream it. We'll bake it.</h2>
            <p>From intimate birthdays to grand celebrations, tell us about
            your special occasion and let's create something lovely.</p>
            <a class="button" href="#contact">Plan your custom cake</a>
        </div>
        <div class="custom-art">
            <span>♡</span>
            <p>Made with love<br>and a little magic.</p>
        </div>
    </section>

    <section class="section about-section" id="about">
        <div class="about-art">Baked<br>with love ♡</div>
        <div class="about-copy">
            <span class="eyebrow">OUR LITTLE STORY</span>
            <h2>Good things take time. Great bakes take love.</h2>
            <p>Welcome to Sweet Crumbs, where every bake is an opportunity
            to make an ordinary day feel a little more special.</p>
            <p>Our story, team and bakery details will be updated with
            authentic brand information before launch.</p>
        </div>
    </section>

    <section class="section testimonials">
        <div class="section-heading">
            <span class="eyebrow">KIND WORDS</span>
            <h2>A little love from our customers</h2>
        </div>
        <div class="testimonial-grid">
            <article class="quote-card">
                <span>★★★★★</span>
                <p>"Beautifully presented and absolutely delicious!"</p>
                <strong>Customer testimonial placeholder</strong>
            </article>
            <article class="quote-card">
                <span>★★★★★</span>
                <p>"The perfect cake made our celebration extra special."</p>
                <strong>Customer testimonial placeholder</strong>
            </article>
            <article class="quote-card">
                <span>★★★★★</span>
                <p>"A lovely experience from enquiry to celebration."</p>
                <strong>Customer testimonial placeholder</strong>
            </article>
        </div>
        <p class="small-note">Illustrative testimonials only. Replace with
        genuine customer reviews before publication.</p>
    </section>

    <section class="contact-section" id="contact">
        <div class="contact-copy">
            <span class="eyebrow">LET'S CONNECT</span>
            <h2>Something sweet starts here.</h2>
            <p>Have a question or planning a celebration?
            We'd love to hear from you.</p>

            <div class="business-details">
                <p><strong>Email</strong><br>hello@sweetcrumbs.example</p>
                <p><strong>Service area</strong><br>Delhi NCR
                (placeholder; confirm before launch)</p>
                <p><strong>Opening hours</strong><br>
                Mon–Sat: 10 AM–8 PM<br>Sunday: 11 AM–6 PM (tentative)</p>
                <p><strong>Address</strong><br>To be confirmed, Delhi, India</p>
            </div>
        </div>

        <form id="contactForm" class="contact-form">
            <label for="name">Your name *</label>
            <input id="name" name="name" type="text"
                placeholder="Enter your name" required>

            <label for="email">Email address *</label>
            <input id="email" name="email" type="email"
                placeholder="you@example.com" required>

            <label for="phone">Phone number (optional)</label>
            <input id="phone" name="phone" type="tel"
                placeholder="+91">

            <label for="enquiryType">Enquiry type *</label>
            <select id="enquiryType" name="enquiryType" required>
                <option value="">Choose an enquiry type</option>
                {options_html}
            </select>

            <fieldset id="cakeFields" hidden>
                <legend>Custom cake details</legend>

                <label for="eventDate">Event date</label>
                <input id="eventDate" name="eventDate" type="date">

                <label for="flavour">Preferred flavour</label>
                <input id="flavour" name="flavour" type="text"
                    placeholder="e.g. Chocolate, vanilla">

                <label for="cakeSize">Cake size</label>
                <input id="cakeSize" name="cakeSize" type="text"
                    placeholder="e.g. 1 kg, 2 kg">

                <label for="guests">Number of guests</label>
                <input id="guests" name="guests" type="number" min="1"
                    placeholder="Approximate guest count">

                <label for="design">Design preferences</label>
                <textarea id="design" name="design"
                    placeholder="Tell us about your dream cake"></textarea>
            </fieldset>

            <label for="message">Your message *</label>
            <textarea id="message" name="message"
                placeholder="Tell us how we can help..." required></textarea>

            <button class="button" type="submit">Submit enquiry ↗</button>
            <p id="formStatus" class="form-status" role="status"
                aria-live="polite"></p>
        </form>
    </section>

    <p class="disclaimer">
        Demonstration website generated by BriefReady.
        Products, prices, contact information, opening hours and testimonials
        are placeholders. The form does not send or store enquiries.
        Connect a secure backend before collecting real customer information.
    </p>
</main>

<footer>
    <a class="brand footer-brand" href="#home">Sweet Crumbs<span>.</span></a>
    <p>Made with love, one crumb at a time.</p>
    <p>© Sweet Crumbs · Demo website</p>
</footer>

<script src="script.js"></script>
</body>
</html>
"""

    else:
        sections_html = ""

        for index, section in enumerate(preview.sections, start=1):
            heading = html.escape(section.heading)
            description = html.escape(section.description)

            sections_html += f"""
            <article class="generic-card">
                <span class="number">0{index}</span>
                <h2>{heading}</h2>
                <p>{description}</p>
            </article>
            """

        page = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="description" content="{tagline}">
    <title>{title}</title>
    <link rel="stylesheet" href="styles.css">
</head>
<body>
    <header class="generic-hero">
        <nav><a href="#home">{title}</a>
        <a href="#contact">Get in touch ↗</a></nav>
        <div id="home" class="generic-hero-content">
            <span>YOUR APPROVED PROJECT CONCEPT</span>
            <h1>{title}</h1>
            <p>{tagline}</p>
            <a class="button" href="#contact">{cta} ↗</a>
        </div>
    </header>
    <main class="generic-main">
        <section class="generic-intro">
            <span>EXPLORE THE CONCEPT</span>
            <h2>Thoughtfully designed.<br>Built around your vision.</h2>
        </section>
        <section class="generic-grid">{sections_html}</section>
        <section id="contact" class="generic-contact">
            <h2>Let's connect</h2>
            <p>Use this demo form to explore the contact experience.</p>
            <form id="contactForm">
                <label for="name">Your name *</label>
                <input id="name" name="name" required>
                <label for="email">Email address *</label>
                <input id="email" name="email" type="email" required>
                <label for="message">Your message *</label>
                <textarea id="message" name="message" required></textarea>
                <button class="button" type="submit">Submit enquiry</button>
                <p id="formStatus" role="status" aria-live="polite"></p>
            </form>
        </section>
    </main>
    <footer>{title} · Starter scaffold generated by BriefReady</footer>
    <script src="script.js"></script>
</body>
</html>
"""

    css = """
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
    margin: 0;
    font-family: Arial, sans-serif;
    background: #fbf8f5;
    color: #493b35;
    line-height: 1.7;
}
a { color: inherit; }
.site-header {
    background: #fffaf7;
    border-bottom: 1px solid #eee4dc;
    position: sticky;
    top: 0;
    z-index: 5;
}
.navbar {
    max-width: 1180px;
    margin: auto;
    padding: 18px 25px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 20px;
}
.brand {
    font-family: Georgia, serif;
    font-size: 25px;
    font-weight: bold;
    text-decoration: none;
}
.brand span { color: #c58d88; }
.nav-links { display: flex; gap: 25px; }
.nav-links a, .nav-cta {
    text-decoration: none;
    font-size: 13px;
}
.nav-cta {
    border: 1px solid #a47a6d;
    padding: 9px 17px;
    border-radius: 25px;
}
.hero {
    min-height: 540px;
    padding: 75px max(7%, calc((100% - 1150px) / 2));
    display: grid;
    grid-template-columns: 1.2fr .8fr;
    align-items: center;
    gap: 35px;
    background: linear-gradient(120deg, #f5e3df, #f8eee7 65%, #e8eadf);
}
.eyebrow {
    color: #997266;
    font-size: 11px;
    font-weight: bold;
    letter-spacing: 2px;
}
.hero h1, h2 {
    font-family: Georgia, serif;
    line-height: 1.2;
}
.hero h1 { font-size: clamp(42px, 6vw, 70px); margin: 20px 0; }
.hero-content p { max-width: 550px; color: #76645b; }
.button {
    display: inline-block;
    border: 0;
    border-radius: 30px;
    padding: 13px 23px;
    background: #88685b;
    color: white;
    font: inherit;
    text-decoration: none;
    cursor: pointer;
}
.button:hover { background: #694d42; }
.text-link { display: block; margin-top: 17px; font-size: 13px; }
.hero-art {
    min-height: 300px;
    border-radius: 48% 48% 20px 20px;
    background: #e8d2c5;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-direction: column;
    color: #785a50;
    font-family: Georgia, serif;
}
.cake-illustration { font-size: 110px; }
.section { max-width: 1150px; margin: auto; padding: 85px 25px; }
.section-heading { text-align: center; margin-bottom: 38px; }
.section-heading h2, .about-copy h2, .custom-section h2,
.contact-copy h2 { font-size: clamp(30px, 4vw, 45px); }
.section-heading p, .about-copy p, .custom-section p,
.contact-copy p { color: #796c64; }
.product-grid {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 24px;
}
.product-card {
    overflow: hidden;
    background: white;
    border: 1px solid #eee4dc;
    border-radius: 16px;
}
.product-image {
    height: 230px;
    overflow: hidden;
    background: #f1e7df;
    border-radius: 14px 14px 0 0;
}
.product-image img {
    width: 100%;
    height: 100%;
    display: block;
    object-fit: cover;
    transition: transform 0.4s ease;
}
.product-card:hover .product-image img {
    transform: scale(1.06);
}
.product-info { padding: 20px; }
.product-info h3 { font-family: Georgia, serif; font-size: 21px; }
.product-info p { color: #796c64; font-size: 14px; }
.product-info strong { color: #896454; }
.small-note { color: #8d7c72; font-size: 12px; text-align: center; }
.custom-section {
    padding: 70px max(7%, calc((100% - 1150px) / 2));
    background: #eee8df;
    display: grid;
    grid-template-columns: 1fr 1fr;
    align-items: center;
    gap: 35px;
}
.custom-art {
    min-height: 230px;
    border-radius: 18px;
    background: #e5d1c6;
    display: grid;
    place-content: center;
    text-align: center;
    font-family: Georgia, serif;
    font-size: 24px;
    color: #78584c;
}
.custom-art span { font-size: 60px; }
.about-section {
    display: grid;
    grid-template-columns: .8fr 1.2fr;
    gap: 55px;
    align-items: center;
}
.about-art {
    min-height: 290px;
    border-radius: 48% 48% 20px 20px;
    background: #e3e8dc;
    display: grid;
    place-content: center;
    text-align: center;
    font: 34px Georgia, serif;
    color: #66745d;
}
.testimonials { background: #f6eee8; max-width: none; }
.testimonials .section-heading, .testimonial-grid, .testimonials .small-note {
    max-width: 1100px;
    margin-left: auto;
    margin-right: auto;
}
.testimonial-grid {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 20px;
}
.quote-card {
    background: #fffaf7;
    border-radius: 15px;
    padding: 25px;
}
.quote-card span { color: #b18468; }
.quote-card p { font-family: Georgia, serif; font-size: 19px; }
.quote-card strong { font-size: 12px; color: #8b7569; }
.contact-section {
    max-width: 1150px;
    margin: 75px auto;
    padding: 45px 25px;
    display: grid;
    grid-template-columns: .9fr 1.1fr;
    gap: 55px;
}
.business-details { margin-top: 28px; font-size: 14px; }
.contact-form {
    display: flex;
    flex-direction: column;
    gap: 12px;
}
.contact-form label { font-size: 13px; font-weight: bold; }
input, textarea, select {
    width: 100%;
    padding: 13px;
    border: 1px solid #ded1c6;
    border-radius: 9px;
    background: #fffdfa;
    font: inherit;
}
textarea { min-height: 100px; resize: vertical; }
fieldset {
    border: 1px solid #d9c6ba;
    border-radius: 12px;
    padding: 18px;
    display: flex;
    flex-direction: column;
    gap: 12px;
}
fieldset[hidden] { display: none; }
legend { font-family: Georgia, serif; padding: 0 8px; }
.form-status { color: #58704f; font-size: 13px; }
.disclaimer {
    padding: 25px;
    color: #897c73;
    font-size: 12px;
    text-align: center;
}
footer {
    background: #493b35;
    color: #f8eee8;
    padding: 30px;
    text-align: center;
    font-size: 13px;
}
.generic-hero {
    padding: 25px;
    background: linear-gradient(135deg, #f3dfd7, #f8eee6, #e8eee2);
}
.generic-hero nav {
    display: flex;
    justify-content: space-between;
    max-width: 1100px;
    margin: auto;
}
.generic-hero nav a { text-decoration: none; }
.generic-hero-content { text-align: center; padding: 80px 15px; }
.generic-hero-content h1 { font: 55px Georgia, serif; }
.generic-main { max-width: 1100px; margin: auto; padding: 60px 25px; }
.generic-intro { text-align: center; }
.generic-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 20px; }
.generic-card, .generic-contact {
    background: white; border: 1px solid #eee4dc;
    border-radius: 15px; padding: 25px;
}
.generic-contact { margin-top: 50px; }
.generic-contact form { display: grid; gap: 12px; }
@media(max-width: 750px) {
    .navbar { flex-wrap: wrap; }
    .nav-links { order: 3; width: 100%; justify-content: center; }
    .hero, .custom-section, .about-section, .contact-section {
        grid-template-columns: 1fr;
    }
    .product-grid, .testimonial-grid { grid-template-columns: repeat(2, 1fr); }
    .hero { padding: 55px 25px; }
}
@media(max-width: 500px) {
    .product-grid, .testimonial-grid, .generic-grid { grid-template-columns: 1fr; }
    .hero h1 { font-size: 43px; }
    .section { padding: 55px 18px; }
}
"""

    js = """
const form = document.getElementById("contactForm");
const status = document.getElementById("formStatus");
const enquiryType = document.getElementById("enquiryType");
const cakeFields = document.getElementById("cakeFields");

if (enquiryType && cakeFields) {
    enquiryType.addEventListener("change", function () {
        const cakeOptions = [
            "Custom Cake Enquiry",
            "Birthday & Celebration Cakes",
            "Wedding & Event Cakes"
        ];

        cakeFields.hidden = !cakeOptions.includes(enquiryType.value);
    });
}

if (form && status) {
    form.addEventListener("submit", function(event) {
        event.preventDefault();

        if (!form.reportValidity()) return;

        status.textContent =
            "Demo only: your details passed validation, but no message was sent or stored. Connect a secure backend to receive enquiries.";

        form.reset();

        if (cakeFields) {
            cakeFields.hidden = true;
        }
    });
}
"""

    readme = f"""# {preview.title} — BriefReady Starter

## Overview
{preview.tagline}

This project was generated from an approved BriefReady concept.

## Files
- index.html — website structure and content
- styles.css — responsive visual styling
- script.js — interactive form behaviour and validation

## Run locally
1. Extract the ZIP.
2. Open index.html in a browser.
3. Edit the HTML and CSS to customise the website.

## Demo form
The form performs browser-side validation only.
It does not send emails or store submitted information.
Connect a secure backend and configure email delivery before
using it to collect real enquiries.

## Before production
- Replace sample content, prices, contact details and testimonials.
- Add real images and confirm image permissions.
- Configure secure form handling and data protection.
- Verify business details and local SEO information.
- Test accessibility, responsiveness and security.
- Configure hosting, HTTPS and deployment.

Generated by BriefReady — VisionaryX.
"""

    memory_file = io.BytesIO()

    with zipfile.ZipFile(memory_file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.html", page)
        archive.writestr("styles.css", css)
        archive.writestr("script.js", js)
        archive.writestr("README.md", readme)

    memory_file.seek(0)

    return StreamingResponse(
        memory_file,
        media_type="application/zip",
        headers={
            "Content-Disposition":
                'attachment; filename="briefready-starter.zip"'
        }
    )
