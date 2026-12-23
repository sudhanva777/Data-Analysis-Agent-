@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
docker info >nul 2>&1
if errorlevel 1 (
  echo Start Docker Desktop with Linux containers and try again.
  exit /b 1
)
docker image inspect qa-da-agent:local >nul 2>&1
if errorlevel 1 (
  docker build --target runtime -t qa-da-agent:local . || exit /b 1
)
if not exist ".env.docker-local" (
  docker volume inspect qa-da-local_postgres >nul 2>&1
  if not errorlevel 1 (
    echo Restore .env.docker-local from your backup to access the existing local database.
    exit /b 1
  )
  ".venv\Scripts\python.exe" -c "import secrets; f=open('.env.docker-local','x',encoding='ascii'); f.writelines('QA_LOCAL_'+k+'='+secrets.token_hex(32)+'\n' for k in ['ADMIN_PASSWORD','DB_PASSWORD','SIGNING_KEY']); f.close()" || exit /b 1
)
set "provider="
if exist ".env" set "provider=--env-file .env"
docker compose %provider% --env-file .env.docker-local -f compose.local.yaml up -d --wait --wait-timeout 120 || exit /b 1
echo Local app ready at http://localhost:8080/register
