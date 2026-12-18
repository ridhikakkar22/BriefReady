# BriefReady — VisionaryX

**Turn an informal project idea into a clearer brief, review a concept preview, and generate an approved starter website.**

BriefReady is an AI-assisted project-planning tool built for clients, students, freelancers, and early-stage founders who need to turn an unstructured request into a more organised starting point for development.

- **Live application:** https://briefready-0rlb.onrender.com/
- **Source code:** https://github.com/ridhikakkar22/BriefReady
- **API documentation (local):** http://127.0.0.1:8000/docs

---

## What BriefReady does

BriefReady guides a user through a staged workflow:

1. **Analyse a project request** — submit a natural-language description and receive a structured analysis.
2. **Review requirements** — distinguish confirmed requirements, unclear wording, missing information, and suggested deliverables.
3. **Clarify open questions** — answer follow-up questions so the project scope becomes more specific.
4. **Preview the concept** — generate a lightweight concept preview using the original request, analysis, and clarification answers.
5. **Approve before building** — the starter-generation endpoint requires explicit approval.
6. **Download a starter project** — generate a ZIP containing a basic website scaffold and its README.

> **Important:** AI-generated content is a draft. Users should review requirements, assumptions, sample content, and generated code before using it in a real project.

## Features

- Natural-language project request input.
- AI-powered requirement analysis.
- Structured results for confirmed, unclear, and missing requirements.
- Evidence phrases for confirmed and unclear items.
- Project-type-aware missing-information checks and suggested deliverables.
- Follow-up clarification questions with duplicate-question filtering.
- Clarification answers used in the subsequent preview and build workflow.
- Lightweight project concept preview with a title, tagline, sections, and call to action.
- Approval check before starter ZIP generation.
- Downloadable starter website ZIP containing HTML, CSS, JavaScript, and a generated README.
- Gemini as the primary AI provider and OpenRouter as a configured backup provider.
- Backend health endpoint that reports provider configuration without exposing API keys.

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python, FastAPI |
| Request validation | Pydantic |
| Primary AI provider | Google Gemini (google-genai) |
| Backup AI provider | OpenRouter API |
| Environment configuration | python-dotenv |
| Application server | Uvicorn |
| Deployment | Render |

## How the application works

1. The browser sends the user's project request to the FastAPI backend.
2. The backend validates the request and calls Gemini for analysis. If Gemini is unavailable or returns an error, the backend attempts the configured OpenRouter backup.
3. The clarification stage checks the analysis questions and the user's answers to identify questions that remain unanswered.
4. The preview stage uses the project request, confirmed requirements, and clarification answers to produce a structured concept preview.
5. The build endpoint checks that the request includes approval. If approval is missing, it rejects the build request.
6. After approval, the backend creates the starter website files and returns them as a ZIP download.

API credentials are read from environment variables on the backend. They must never be placed in browser-side JavaScript or committed to the repository.

## Repository structure

~~~text
BriefReady/
├── app.py              # FastAPI application, analysis endpoint and provider handling
├── round3.py           # Clarification, preview and approval-gated build workflow
├── requirements.txt    # Python dependencies
├── .env.example        # Environment variable template
├── .gitignore          # Excludes local secrets and generated files
└── static/
    ├── index.html      # Application interface
    ├── styles.css      # Interface styling
    └── app.js          # Frontend interactions and API calls
~~~

If the repository layout changes, update this tree to match the committed files.

## Run BriefReady locally

### Prerequisites

- Python 3.10 or newer
- Git
- A Google Gemini API key
- Optional: an OpenRouter API key for the backup provider

### 1. Clone the repository

~~~bash
git clone https://github.com/ridhikakkar22/BriefReady.git
cd BriefReady
~~~

If you need the Round 3 development branch specifically:

~~~bash
git checkout round3-visionaryx
~~~

### 2. Create and activate a virtual environment

**Windows PowerShell**

~~~powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
~~~

**macOS / Linux**

~~~bash
python3 -m venv .venv
source .venv/bin/activate
~~~

### 3. Install dependencies

~~~bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
~~~

### 4. Configure environment variables

Create a local .env file by copying the example:

**Windows PowerShell**

~~~powershell
Copy-Item .env.example .env
~~~

**macOS / Linux**

~~~bash
cp .env.example .env
~~~

Open .env and add your own API keys:

~~~env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.8-flash

# Optional backup provider
OPENROUTER_API_KEY=your_openrouter_api_key
OPENROUTER_MODEL=openrouter/free
~~~

- Get a Gemini API key from [Google AI Studio](https://aistudio.google.com/).
- Get an OpenRouter API key from [OpenRouter](https://openrouter.ai/).
- The OpenRouter variables are optional, but the backup provider cannot be used unless its key is configured.
- Model availability and provider quotas can change. Use a model available to your own provider account.
- **Never commit your real .env file or share API keys.** The repository should contain only placeholder values in .env.example.

### 5. Start the application

From the project root, run:

~~~bash
python -m uvicorn app:app --reload
~~~

Open the application:

- **BriefReady:** http://127.0.0.1:8000
- **Interactive API docs:** http://127.0.0.1:8000/docs
- **Health check:** http://127.0.0.1:8000/api/health

Stop the local server with Ctrl + C.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | / | Serves the BriefReady interface |
| GET | /api/health | Reports application and AI-provider configuration status |
| POST | /api/analyze | Analyses a natural-language project request |
| POST | /api/clarify | Returns the next unanswered clarification question or completion status |
| POST | /api/preview | Generates a structured project concept preview |
| POST | /api/build | Generates a starter ZIP only when approved: true is supplied |
| GET | /docs | FastAPI Swagger UI |

All API request bodies are validated by Pydantic. The exact request and response schemas can be inspected at /docs while the local server is running.

## Testing performed

The main workflow was manually tested using a sample finance-management project brief:

- AI analysis completed.
- Clarification questions were generated and answered.
- A project concept preview was generated.
- The approval stage was completed.
- Starter project generation completed.
- The ZIP file downloaded and was extracted; the expected starter files were present.

The API workflow was also exercised during development. Testing described here is manual; this repository does not currently claim a comprehensive automated unit or integration test suite. Provider fallback is configured in the application, but configuration alone should not be treated as proof that every provider-failure scenario has been tested in production.

## Known limitations

- AI-generated requirements and code need human review; outputs are not guaranteed to be complete or production-ready.
- The preview is a lightweight concept/structure preview, not a fully navigable production prototype.
- The generated website is a starter scaffold. Its sample content, business details, prices, and other placeholders must be reviewed and replaced.
- The generated demo contact form performs browser-side validation only; it does not send or store enquiries.
- The starter project does not include a connected production database, authentication, or live enquiry-delivery service.
- Persistent user accounts, saved project history, collaboration, and version history are not currently part of the implemented workflow.
- AI features depend on external provider availability, model access, and rate limits.

## Roadmap

1. Improve requirement validation, including contradiction detection and clearer separation of confirmed facts from assumptions.
2. Expand the concept preview into a richer, navigable page-level prototype.
3. Add stronger generated-code checks, dependency validation, and automated build tests.
4. Explore secure accounts, saved briefs, project history, and the ability to resume previous projects.
5. Add deployment guidance and safer configuration checks for generated starter projects.
6. Conduct broader usability testing with different project types and user groups.

## Team

**Team:** VisionaryX  
**Team leader:** Ridhi Kakkar  
**Team members:** Saanvi Jindal, Sampurn Gaur

---

Built for the **TryHackingMe Hackathon — CodeEncoders India 2026**.

BriefReady helps turn an initial idea into a clearer, reviewable starting point for a project. It does not replace client confirmation, professional review, or production testing.
