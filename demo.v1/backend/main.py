from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .routers import characters, agent
from .config import settings

app = FastAPI(title="AR Avatar Summoner API", version="2.0.0")

allowed_origins = [origin.strip() for origin in settings.CORS_ORIGINS.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(characters.router)
app.include_router(agent.router)


@app.middleware("http")
async def add_json_charset(request, call_next):
    response = await call_next(request)
    if response.headers.get("content-type") == "application/json":
        response.headers["content-type"] = "application/json; charset=utf-8"
    return response


@app.get("/")
def root():
    return {"message": "AR Avatar Summoner API v2.0.0 (AI Agent拡張版) - 稼働中"}
