FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml ./
COPY buoywatch ./buoywatch
RUN pip install --no-cache-dir .

# If someone breaks into the program, they don't get full control of the container.
RUN useradd --create-home app
USER app
