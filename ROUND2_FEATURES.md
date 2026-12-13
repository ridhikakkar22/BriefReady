# BriefReady — Round 2 Features

## Existing requirement-analysis workflow
- [x] Gemini API integration through the FastAPI backend
- [x] Confirmed requirements with original-phrase evidence
- [x] Unclear / vague wording with explanation and evidence
- [x] Project-type-aware missing-information analysis
- [x] Deliverables checklist
- [x] Client clarification questions
- [x] Editable project brief
- [x] Copy final brief and client questions
- [x] API key configured through environment variables
- [x] `.env` excluded from Git with `.gitignore`

## New guided workflow — implementation added, validation pending
- [x] One-at-a-time follow-up question endpoint with fallback to identified questions
- [x] Browser-session answer log and skipped-question handling
- [x] Lightweight visual concept preview from the current brief
- [x] Preview change-request loop
- [x] Explicit approval step before requesting a starter ZIP
- [x] Downloadable HTML/CSS starter scaffold with approved requirements and answers

## Validation still required
- [ ] Run the FastAPI app locally and test every endpoint
- [ ] Test with Gemini available and unavailable
- [ ] Test mobile layout and iframe preview
- [ ] Test the approval gate and starter ZIP contents
- [ ] Review generated starter output for escaping and usability
- [ ] Deploy only after successful local verification

## Scope notes
The preview is a lightweight concept, not a production application. The starter ZIP is an HTML/CSS scaffold, not complete application code. Clarification answers and approval are held in the browser session only; no database-backed approval record or authenticated client sign-off exists yet.

Gemini output is constrained to a JSON schema where applicable. All extracted requirements and generated content require human review.
