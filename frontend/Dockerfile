# Copyright (c) 2026 Smart-Clip. All Rights Reserved.
FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:22-alpine AS build
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
ARG BACKEND_URL=http://backend:43100
ENV BACKEND_URL=$BACKEND_URL
RUN npm run build

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production
ENV BACKEND_URL=http://backend:43100
COPY --from=build /app ./
EXPOSE 43130
CMD ["npm", "start"]
