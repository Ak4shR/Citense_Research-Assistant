# Deploying Citense for free

Citense runs as a Streamlit web app. The recommended free host is **Streamlit Community Cloud**: it deploys
straight from the GitHub repository and redeploys on every push.

## Streamlit Community Cloud (recommended)

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with your GitHub account.
2. **Create app → Deploy a public app from GitHub**, then choose:
   - Repository: `Ak4shR/citense`, branch `main`
   - Main file path: `app/Home.py`
   - **Advanced settings → Python version: 3.11**
3. In **Advanced settings → Secrets**, paste (see `.streamlit/secrets.toml.example`):

   ```toml
   CITENSE_LLM_ACCOUNT_ID = "your-cloudflare-account-id"
   CITENSE_LLM_API_KEY = "your-cloudflare-workers-ai-token"
   CITENSE_AUTOLOAD_DEMO = "1"   # start with the sample library
   CITENSE_DEMO_MODE = "1"       # hide delete / clear actions from visitors
   ```

4. Click **Deploy**. The first start downloads the search and fact-checking models (about a minute); later
   starts are quick.

Notes:
- `requirements.txt` installs CPU-only PyTorch, which keeps the app well within the free memory limit.
- Storage on free hosts is temporary: papers uploaded by visitors disappear when the app restarts, and the
  demo library is loaded again automatically.
- Everyone who opens the public app shares one library and one AI quota (Cloudflare's free allowance is
  10,000 neurons per day). For private use, run Citense locally.
- Without the two `CITENSE_LLM_*` secrets the app still works in quote mode.

## Any Docker host

```bash
docker build -t citense .
docker run -p 8501:8501 \
  -e CITENSE_LLM_ACCOUNT_ID=... -e CITENSE_LLM_API_KEY=... \
  -e CITENSE_AUTOLOAD_DEMO=1 -e CITENSE_DEMO_MODE=1 citense
```

The image pre-downloads all models, so the container starts in seconds. It needs about 2 GB of RAM.

## Environment variables

| Variable | Purpose |
|---|---|
| `CITENSE_LLM_ACCOUNT_ID`, `CITENSE_LLM_API_KEY` | Cloudflare Workers AI credentials (Llama 3.3 70B) |
| `CITENSE_AUTOLOAD_DEMO` | `1` = load the sample library when the library is empty |
| `CITENSE_DEMO_MODE` | `1` = hide destructive actions (delete paper, rebuild index, clear history) |
| `CITENSE_WORKSPACE` | Where the database, indexes and reports are stored |
