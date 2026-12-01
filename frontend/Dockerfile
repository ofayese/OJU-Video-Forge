FROM node:26.1.0-alpine3.23 AS dependencies
# Provenance: pass --build-arg OCI_REVISION=<commit> so the image records the
# source it was actually built from; the default keeps argument-free builds working.
# Declared on the shared base so every target (dev, build, test, production)
# carries the revision, not only the nginx stage.
ARG OCI_REVISION=unknown
ARG OCI_VERSION=0.1.0
LABEL org.opencontainers.image.revision="$OCI_REVISION" \
      org.opencontainers.image.source="https://github.com/OJU-Video-Forge/OJU-Video-Forge" \
      org.opencontainers.image.version="$OCI_VERSION"
WORKDIR /opt/forge
COPY package.json package-lock.json ./
RUN npm ci

FROM dependencies AS dev
COPY . .
EXPOSE 8080
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]

FROM dependencies AS build
COPY . .
RUN npm run build

FROM build AS test
RUN node --version && npm --version && npm run typecheck && npm test && npm run build && npm audit

FROM nginx:1.30.2-alpine AS production
# Provenance: the production target starts from nginx, not from the node base, so
# the label must be repeated here or the shipped image carries no revision.
ARG OCI_REVISION=unknown
ARG OCI_VERSION=0.1.0
LABEL org.opencontainers.image.revision="$OCI_REVISION" \
      org.opencontainers.image.source="https://github.com/OJU-Video-Forge/OJU-Video-Forge" \
      org.opencontainers.image.version="$OCI_VERSION"
COPY nginx.conf /etc/nginx/nginx.conf
COPY --from=build /opt/forge/dist /usr/share/nginx/html
USER nginx
EXPOSE 8080
ENTRYPOINT ["nginx"]
CMD ["-g", "daemon off;"]
