# BriefReady — VisionaryX

BriefReady converts informal client requests into a structured, editable project brief using the Gemini API.

## Features
- Gemini-powered requirements analysis
- Confirmed requirements with exact evidence phrases
- Vague / unclear wording with explanations
- Project-type-aware missing-information checks
- Actionable deliverables checklist
- Non-duplicated client clarification questions
- Editable brief and copy-to-clipboard workflow
- Gemini key kept on the FastAPI backend (never in browser code)

## Local setup (Windows PowerShell)

1. Open PowerShell in the folder containing `app.py`.
2. Create and activate a virtual environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

4. Create your local environment file:

   ```powershell
   Copy-Item .env.example .env
   ```

5. Open `.env` in Notepad and replace the placeholder with your Gemini API key. Do not share the key, paste it into chat, put it in `static/app.js`, or commit `.env` to GitHub.

6. Start the server:

   ```powershell
   uvicorn app:app --reload
   ```

7. Open `http://127.0.0.1:8000`.

BriefReady loads `.env` automatically when the backend starts.

## API key and free-tier notes
- Gemini API keys are managed in Google AI Studio: https://aistudio.google.com/
- The default model is `gemini-3.8-flash`. If it is unavailable to your API key, set `GEMINI_MODEL` in `.env` to a model currently available in your AI Studio project.
- Free-tier availability, request limits, and data-use terms vary by model and can change. Check Google's current pricing and rate limits before a demo.
- The free tier is not unlimited. Avoid sending private client data or confidential information unless you have permission and have reviewed the provider's data terms.
- An adult account holder or authorised supervisor should handle API account setup and any billing decisions. Do not enable paid billing for this free-tier project.

## Troubleshooting
- `Gemini API is not configured`: check that `.env` is in the same folder as `app.py`, the variable is spelled `GEMINI_API_KEY`, and restart the server.
- `429` / quota message in server logs: free-tier request limits may have been reached; wait for the quota window to reset or check AI Studio usage.
- `404` / model not found: set `GEMINI_MODEL` to a model currently available to your API key.
- `502` in the browser: check the terminal where Uvicorn is running for the provider error.
- Check backend configuration at `http://127.0.0.1:8000/api/health` (this endpoint never returns the key).

## Important
AI output is a first draft, not a signed-off specification. Review the evidence and confirm unclear or missing details with the client.
