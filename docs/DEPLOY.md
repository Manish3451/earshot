# Deploy

One Docker image; `render.yaml` describes it. Render supports WebSockets on web services.

1. Push to GitHub. render.com → **New → Blueprint** → this repo.
2. Set `LLM_API_KEY` (OpenRouter, with a credit limit on the key). Without it, the site runs on the simulated model and says so.
3. Open the site over **https**: browsers only allow the microphone on secure pages, and the app then connects with `wss://`.

The free tier sleeps after inactivity; the first WebSocket after a sleep waits for the server to wake up (the UI shows "reconnecting").

Local check: `docker build -t earshot . && docker run -p 8000:8000 --env-file .env earshot`.
