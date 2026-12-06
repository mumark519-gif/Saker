# Nightly database backup for Railway (or any cron runner).
# Dumps each database, encrypts it, and emails it through Resend's API.
FROM postgres:18-alpine
RUN apk add --no-cache python3 openssl
COPY backup.py /backup.py
CMD ["python3", "/backup.py"]
