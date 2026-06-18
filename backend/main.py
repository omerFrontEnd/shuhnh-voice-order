from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from dotenv import load_dotenv
import os
from routers.order import router as order_router
from routers.smart_order import router as smart_order_router

load_dotenv()

app = FastAPI(title="Voice-to-Order API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(order_router)
app.include_router(smart_order_router)

# خدمة الـ frontend كـ static files
frontend_path = os.path.join(os.path.dirname(__file__), "..", "frontend")
app.mount("/frontend", StaticFiles(directory=frontend_path, html=True), name="frontend")


@app.get("/")
def root():
    return RedirectResponse(url="/frontend/index.html")

@app.get("/smart")
def smart():
    return RedirectResponse(url="/frontend/smart/index.html")

@app.get("/health")
def health():
    return {"status": "ok"}
