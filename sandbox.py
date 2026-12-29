"""Disposable REVA demonstration server. Never connects to an external database."""
import os
import secrets
import shutil
import sqlite3
import tempfile
from pathlib import Path

import uvicorn
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

root = Path(__file__).resolve().parent
work = tempfile.TemporaryDirectory()
db = Path(work.name) / 'demo.db'
shutil.copyfile(root / 'sample.db', db)
os.environ.update(DATABASE_URL=f'sqlite:///{db}', SECRET_KEY=secrets.token_hex(48),
                  ENVIRONMENT='development', EMAIL_PROVIDER='log', LLM_PROVIDER='none',
                  INSTELLA_DEMO_LOGIN='false', AUTO_CREATE_SCHEMA='false',
                  LEGAL_ACCEPTANCE_ENFORCED='false', CORS_ORIGINS='https://instella.cv')
with sqlite3.connect(db) as con:
    if con.execute('select count(*) from users where not is_synthetic').fetchone()[0]:
        raise RuntimeError('Expected synthetic users only')
    con.execute("update university_domains set domain='reva.in' where domain='reva.example'")
    con.execute("""update users set email=case when university_id is null
                then lower(replace(full_name,' ','.')) || '@reva.in'
                else replace(email,'@reva.example','@reva.in') end,
                hashed_password=? where university_id is null or university_id in
                (select id from universities where slug='reva' and is_synthetic)""",
                (os.environ.pop('SANDBOX_HASH'),))

from app.main import app

allowed = {'/api/v1/auth/' + action for action in ('login','refresh','logout')}
allowed.add('/api/v1/assistant/ask')


@app.middleware('http')
async def read_only(request, call_next):
    if request.method not in ('GET','HEAD','OPTIONS') and not (
            request.method == 'POST' and request.url.path in allowed):
        return JSONResponse({'detail':'This demo is read-only.'}, status_code=403)
    if request.url.path.startswith(('/docs','/redoc','/api/v1/openapi')):
        return JSONResponse({}, status_code=404)
    response = await call_next(request)
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Cache-Control'] = 'no-store'
    return response


web = root / 'frontend' / 'dist'
app.mount('/assets', StaticFiles(directory=web / 'assets'), name='assets')


@app.get('/{path:path}', include_in_schema=False)
def spa(path: str):
    if path.startswith('api/'):
        return JSONResponse({}, status_code=404)
    if path in {'theme-init.js','favicon.svg','apple-touch-icon.png','og-image.png','og-instella.svg'}:
        return FileResponse(web / path)
    return FileResponse(web / 'index.html')


if __name__ == '__main__':
    uvicorn.run(app, host='0.0.0.0' if os.getenv('RENDER') else '127.0.0.1',
                port=int(os.getenv('PORT','5190')))
