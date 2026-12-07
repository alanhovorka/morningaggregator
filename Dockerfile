# Switch to official Playwright Python image (includes Chromium)
FROM mcr.microsoft.com/playwright/python:v1.62.0-jammy

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the project files
COPY . .

# NOTE: The browser binaries are pre-installed in this image base.