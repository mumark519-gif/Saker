# Saker Code web app and the shared Saker website.
# Build:  docker build -f apps/web/Dockerfile -t saker-code-web .
# Run:    docker run -p 8080:8080 -e SAKER_CODE_API_UPSTREAM=http://api:8000 saker-code-web
FROM node:20-slim AS build
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web ./
ARG VITE_SAKER_WORK_URL=https://work.saker.llc
ARG VITE_SAKER_WORK_API_URL=
ARG VITE_SAKER_LEGAL_NAME=Falcon
ARG VITE_SAKER_SUPPORT_EMAIL=support@saker.llc
ARG VITE_SAKER_PRIVACY_EMAIL=privacy@saker.llc
ARG VITE_SAKER_SECURITY_EMAIL=security@saker.llc
ARG VITE_SAKER_DESKTOP_RELEASES_URL=
ARG VITE_SAKER_DESKTOP=on
ARG VITE_SAKER_CODE_PROOFS=
ARG SAKER_SITE_URL=https://saker.llc
ENV VITE_SAKER_WORK_URL=${VITE_SAKER_WORK_URL} \
    VITE_SAKER_WORK_API_URL=${VITE_SAKER_WORK_API_URL} \
    VITE_SAKER_LEGAL_NAME=${VITE_SAKER_LEGAL_NAME} \
    VITE_SAKER_SUPPORT_EMAIL=${VITE_SAKER_SUPPORT_EMAIL} \
    VITE_SAKER_PRIVACY_EMAIL=${VITE_SAKER_PRIVACY_EMAIL} \
    VITE_SAKER_SECURITY_EMAIL=${VITE_SAKER_SECURITY_EMAIL} \
    VITE_SAKER_DESKTOP_RELEASES_URL=${VITE_SAKER_DESKTOP_RELEASES_URL} \
    VITE_SAKER_DESKTOP=${VITE_SAKER_DESKTOP} \
    VITE_SAKER_CODE_PROOFS=${VITE_SAKER_CODE_PROOFS}
RUN npm run build \
 && sed -i "s#https://saker.llc#${SAKER_SITE_URL}#g" dist/sitemap.xml dist/robots.txt dist/index.html

FROM nginxinc/nginx-unprivileged:1.27-alpine
ENV SAKER_CODE_API_UPSTREAM=http://api:8000 \
    NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
COPY apps/web/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
