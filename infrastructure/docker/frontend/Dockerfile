FROM node:20-alpine AS build

WORKDIR /app

COPY frontend/client/package*.json ./

RUN npm ci

COPY frontend/client/ ./

RUN npm run build


FROM nginx:1.27-alpine

COPY infrastructure/docker/frontend/nginx.conf /etc/nginx/conf.d/default.conf

COPY --from=build /app/dist /usr/share/nginx/html

RUN mkdir -p /var/cache/nginx \
    && chown -R 101:101 /var/cache/nginx \
    && sed -i 's@/var/run/nginx.pid@/tmp/nginx.pid@' /etc/nginx/nginx.conf

USER 101:101

EXPOSE 8080

CMD ["nginx", "-g", "daemon off;"]
