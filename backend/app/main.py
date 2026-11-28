from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.router import router

app = FastAPI()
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
