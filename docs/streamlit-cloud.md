# Streamlit Community Cloud deployment

The app entry point is `app.py` at the repository root. Deploy the `implementation` branch of `DazKha/HaiBanhMate` and select Python 3.13 in Community Cloud's Advanced settings. The dependency manifest pins the versions that were installed and recorded for this project.

## Secrets

Add these values under the app's Community Cloud **Settings > Secrets**. Keep `.streamlit/secrets.toml` local and untracked.

```toml
DEEPSEEK_API_KEY = "your DeepSeek API key"
DEEPSEEK_MODEL = "deepseek-flash"
MARKETPLACE_DB = "/tmp/vucar-agent.sqlite3"
```

The runtime reads the key from `st.secrets` on Community Cloud and from `.env` during local development. The key is used only for DeepSeek model requests; it is not written into the database or event log.

## State and scope

The Cloud demo stores LangGraph checkpoints and application records in one SQLite database at the configured path. `/tmp` is writable, but the database is local to the running app container and can be cleared when the app is rebuilt or restarted. Conversation persistence is available while that container and database remain available; this is not durable production storage. Use a managed database before relying on the app for real marketplace records. The app has no participant authentication, and its buyer/seller selector is a local-demo simulation.

Listings, imported transcripts, bridges, bookings, handoffs and feedback are demo data/actions. The app does not send marketplace messages, disclose phone numbers or contact staff. Community Cloud runs in the United States; do not load real personal or transaction data into this prototype.
