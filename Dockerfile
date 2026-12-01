FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt
COPY backend ./backend
COPY frontend ./frontend
# o COPY mantém as permissões do computador; o usuário do app precisa conseguir ler o código
RUN chmod -R a+rX requirements.txt constraints.txt backend frontend
RUN useradd --uid 10001 --no-create-home app && mkdir /data && chown app /data
USER app
ENV FINANCAS_DB=/data/financas.db PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/backend
VOLUME /data
EXPOSE 8000
HEALTHCHECK CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
