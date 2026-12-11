FROM node:24-alpine AS sources

WORKDIR /workspace/apps/web

COPY apps/web/.npmrc ./.npmrc
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web/index.html apps/web/tsconfig.json apps/web/vite.config.ts ./
COPY apps/web/src ./src

FROM sources AS staging-build
RUN npm run build -- --mode staging \
    && mkdir -p dist/test \
    && cp dist/index.html dist/test/index.html

FROM scratch AS staging-static
COPY --from=staging-build /workspace/apps/web/dist/ /

FROM sources AS build
RUN npm run build

FROM nginx:1.28-alpine
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /workspace/apps/web/dist /usr/share/nginx/html
