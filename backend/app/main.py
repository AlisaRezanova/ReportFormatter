from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager

from app.api.router import router
from app.mcp_server import mcp, mcp_app


@asynccontextmanager
async def lifespan(app):
    async with mcp.session_manager.run():
        yield


app = FastAPI(lifespan=lifespan)
app.include_router(router)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError):
    errors = [
        {key: error[key] for key in ('loc', 'msg', 'type')}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={'detail': errors})


@app.get("/health")
def health():
    return {"status": "ok"}


# Last route: the MCP app owns /mcp, ordinary API and health routes take precedence.
app.mount('/', mcp_app)
