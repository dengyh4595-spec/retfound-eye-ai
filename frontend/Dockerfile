# 前端镜像：Node 构建静态资源 → Nginx 托管并反代 /api 到后端
# 构建上下文需为项目根目录：docker build -f frontend/Dockerfile -t tongzhi-web .
FROM node:22-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM nginx:1.27-alpine
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
