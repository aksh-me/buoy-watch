FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml ./
COPY buoywatch ./buoywatch
COPY web ./web
# -e keeps the program in this folder, next to web/, where it looks for the page.
RUN pip install --no-cache-dir -e .

# If someone breaks into the program, they don't get full control of the container.
RUN useradd --create-home app
USER app
