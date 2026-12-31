from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.configure.config import settings
from app.api.customers import router as customers_router
from mangum import Mangum
from app.lifespan_event import manager


app = FastAPI(title=settings.app_name, lifespan=manager, version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(customers_router, prefix="/api")


@app.get("/health", tags=["health"])
async def health():
    return {"status": "ok"}


# handler = Mangum(app, lifespan="on")
