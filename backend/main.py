from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from dotenv import load_dotenv
import os
from routers.smart_order import router as smart_order_router
from routers.voice_call import router as voice_call_router

load_dotenv()

app = FastAPI(title="Voice-to-Order API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(smart_order_router)
app.include_router(voice_call_router)

frontend_path = os.path.join(os.path.dirname(__file__), "..", "frontend", "smart")
app.mount("/app", StaticFiles(directory=frontend_path, html=True), name="frontend")


@app.get("/")
def root():
    return RedirectResponse(url="/app/index.html")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/config")
def config():
    return {"google_maps_key": os.getenv("GOOGLE_PLACES_API_KEY", "")}
