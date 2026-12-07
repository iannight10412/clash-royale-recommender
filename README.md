# Clash Royale Card & Deck Planner

Card collection priority, rarity wild card recommendations, custom deck bottleneck analysis, Gold-to-max calculator, and Next Deck suggestions powered by the official Clash Royale API.

## Deploy on Streamlit Community Cloud

1. Go to [share.streamlit.io](https://share.streamlit.io) and connect this repository.
2. Set **Main file path** to `app_public.py`.
3. Open **Advanced settings -> Secrets** and add:
   ```toml
   CR_API_TOKEN = "your_clash_royale_api_token"
   ```
4. Click **Deploy**.

## Run Locally

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
# Local personal Streamlit version
.\.venv\Scripts\streamlit.exe run app.py
# Public multi-user Streamlit version
.\.venv\Scripts\streamlit.exe run app_public.py
# FastAPI web server version
.\.venv\Scripts\uvicorn.exe server:app --host 127.0.0.1 --port 8000
```

---
*This content is not affiliated with, endorsed, sponsored, or specifically approved by Supercell and Supercell is not responsible for it.*
