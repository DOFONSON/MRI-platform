FROM node:24-bookworm-slim AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.28-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY security.conf /etc/nginx/security.conf
COPY routes.conf /etc/nginx/routes.conf
COPY api-proxy.conf /etc/nginx/api-proxy.conf
COPY --from=build /web/dist /usr/share/nginx/html

