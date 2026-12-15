# Playwright's official image includes Node.js and browser system dependencies.
# Keep this version aligned with the "playwright" npm dependency.
FROM mcr.microsoft.com/playwright:v1.66.0-noble

ENV NODE_ENV=development \
    CI=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    npm_config_audit=false \
    npm_config_fund=false

WORKDIR /workspace/oxford_appearance_audio_v2

# Install dependencies separately to improve Docker layer caching.
COPY package.json package-lock.json ./
RUN npm ci --include=dev --no-audit --no-fund

# Source is bind-mounted by Compose during development/test; COPY also makes
# the image usable without a bind mount.
COPY . .

# Prepare directories used by bind mounts and switch to the non-root Playwright user.
RUN mkdir -p coverage dist \
    && chown -R pwuser:pwuser /workspace/oxford_appearance_audio_v2
USER pwuser

CMD ["npm", "run", "test"]
