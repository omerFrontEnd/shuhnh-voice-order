from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from dotenv import load_dotenv
import os
from routers.smart_order import router as smart_order_router
from routers.voice_call import router as voice_call_router

load_dotenv()

# root_path يجعل FastAPI واعياً بأنه يُخدَم خلف nginx تحت البادئة /voice
# (يضبط docs والمسارات الداخلية). nginx يمرّر /voice/... → هذا التطبيق.
app = FastAPI(title="Voice-to-Order API", version="2.0.0", root_path=os.getenv("ROOT_PATH", ""))

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(smart_order_router)
app.include_router(voice_call_router)

frontend_path = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend", "smart"))
app.mount("/app", StaticFiles(directory=frontend_path, html=True), name="frontend")


@app.get("/")
def root(request: Request):
    # redirect نسبي للبادئة (يعمل تحت /voice خلف nginx وأيضاً محلياً)
    return RedirectResponse(url=f"{request.scope.get('root_path', '')}/app/index.html")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/config")
def config():
    return {"google_maps_key": os.getenv("GOOGLE_PLACES_API_KEY", "")}
