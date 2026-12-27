# Configure Gemini for Instella

The backend already has a Gemini `generateContent` adapter. No frontend key, new SDK or model download is
needed. It is optional: the application continues with local/extractive answers when it is not configured.

## Local Mac app

1. Create a key in [Google AI Studio](https://aistudio.google.com/apikey). Do not paste it into chat or source code.
2. Open your private `backend/.env` (not `.env.example`). The empty Gemini fields have been added without
   overwriting existing settings. Edit the existing `LLM_PROVIDER` line and Gemini fields, without duplicating keys:

   ```dotenv
   LLM_PROVIDER=gemini
   GEMINI_API_KEY=PASTE_YOUR_KEY_HERE
   GEMINI_MODEL=PASTE_YOUR_TEXT_MODEL_ID_HERE
   GEMINI_ALLOW_EGRESS=true
   GEMINI_GENERAL_CHAT_ENABLED=false
   GEMINI_APPROVED_DOCUMENTS=[]
   GEMINI_TIMEOUT_SECONDS=8
   ```

   Replace the model placeholder with an available **text** model's exact API identifier from your AI Studio
   project / Google's [model catalogue](https://aistudio.google.com/docs/models). The current adapter uses the
   Gemini Developer API's `generateContent` endpoint and structured JSON output; do not select a Live/audio-only
   model. Model availability and quota depend on your project. No paid call is made by the setup itself.
3. Approve the exact public document versions you permit to leave the app. Each approval is a string
   `university_id:document_id:document_version`, for example:

   ```dotenv
   # Example only: replace all three components with a real, reviewed public source's values.
   GEMINI_APPROVED_DOCUMENTS=["1:42:EXACT_DOCUMENT_VERSION"]
   ```

   The document ID and `document_version` appear in authorized assistant citations (offline answers also include
   them); the university ID is in the signed-in account's `university.id` from `/api/v1/auth/me`. Do not substitute
   the chunk's `index_version` for the document version. Only reviewed `PUBLIC` sources qualify; every retrieved
   passage must pass authorization and approval. New/replaced versions require a new explicit approval.
4. Start `./start.command`, or stop it with Control+C and start it again after editing. Sign in as a university
   account, upload/select a public policy document through the existing Documents workflow, then ask a question
   grounded in it. `/api/v1/ai/status` reports configuration without showing the key. An empty approval list or
   an unrelated/restricted question keeps the offline/local path; merely pasting a key does not remove that gate.

The separate `GEMINI_GENERAL_CHAT_ENABLED=true` switch permits eligible general questions, filtered
prior user prompts and vocabulary-only intent selection when provider credentials and egress are enabled.
This switch works with an empty approval list. Keep it off for document-only deployments.
Do not paste personal information into free-form chat. Filters cannot identify every possible identifier.

For document answers, only the question and bounded approved excerpts are eligible for Google generation. Private student live-data
answers remain local. Resume text is not sent through this integration. Existing prompt/citation validation,
revocation and fallback rules remain in force. Provider failures do not expose keys in logs or responses.

## Docker

Use the private root `.env` with development Compose, or `.env.production` with production Compose, and set the
same Gemini fields there. Compose already forwards them to the backend. Recreate the backend after editing:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --no-deps backend
```

Private files remain Git-ignored. Never add `GEMINI_API_KEY` to a frontend `.env`, a `VITE_*` variable, screenshots,
README examples with real values, or a commit. Real provider behaviour cannot be verified until you configure
an available model/key and approve document egress; tests use a mocked transport and synthetic documents.
