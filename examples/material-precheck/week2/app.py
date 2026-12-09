"""Standalone reproduction of the material precheck lab."""

import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse

HERE = Path(__file__).resolve().parent
# The historical launcher imports this file as `app`; load the shared module
# without importing the application package under that same module name.
sys.path.insert(0, str(HERE.parents[2] / 'backend' / 'app'))
try:
    from precheck import Input, LabError, active_rules, lookup, make_router, precheck, validate_draft
finally:
    sys.path.pop(0)


def make_app(runner=precheck, deadline=45):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware('http')
    async def local_only(request, call_next):
        host = request.headers.get('host', '').split(':', 1)[0]
        origin = request.headers.get('origin')
        if host not in ('127.0.0.1', 'localhost') or (origin and origin != f'http://{request.headers["host"]}'):
            return JSONResponse({'message': '仅允许本地同源访问。'}, status_code=403)
        if request.method == 'POST' and request.headers.get('content-type', '').split(';')[0] != 'application/json':
            return JSONResponse({'message': '需要 JSON 请求。'}, status_code=415)
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.get('/')
    async def index():
        return FileResponse(HERE / 'index.html')

    app.include_router(make_router(runner, deadline))
    return app


app = make_app()
