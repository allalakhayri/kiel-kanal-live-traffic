FROM node:20-alpine

WORKDIR /app

COPY package.json package-lock.json* ./
RUN npm ci --omit=dev || npm install --omit=dev

COPY recorder.mjs ./

RUN mkdir -p /recordings && chown -R node:node /app /recordings
USER node

ENV OUTPUT_DIR=/recordings
CMD ["node", "recorder.mjs"]
