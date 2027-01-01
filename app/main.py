from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.configure.config import settings
from app.api.customers import router as customers_router
from app.api.overview import router as overview_router
from app.configure.logger import configure_logging, log_request
from app.lifespan_event import manager


configure_logging()
app = FastAPI(title=settings.app_name, lifespan=manager, version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)

app.middleware("http")(log_request)
app.include_router(customers_router, prefix="/api")
app.include_router(overview_router, prefix="/api/v1")


@app.get("/health", tags=["health"])
async def health():
    return {"status": "ok"}


# from mangum import Mangum
# handler = Mangum(app, lifespan="on")
