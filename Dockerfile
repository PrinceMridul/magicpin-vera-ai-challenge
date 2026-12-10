# Vera bot — container for Hugging Face Spaces (or any Docker host).
# Single worker on purpose: all context/conversation state is in memory.
FROM python:3.11-slim

RUN useradd -m -u 1000 user
WORKDIR /home/user/app

RUN pip install --no-cache-dir "fastapi==0.111.0" "uvicorn==0.30.1" "pydantic>=2,<3"

COPY --chown=user *.py ./

USER user
ENV PYTHONUNBUFFERED=1 \
    VERA_TEAM_NAME="Prince Mridul" \
    VERA_TEAM_MEMBERS="Prince Mridul"

EXPOSE 7860
CMD ["uvicorn", "bot:app", "--host", "0.0.0.0", "--port", "7860", "--workers", "1"]
