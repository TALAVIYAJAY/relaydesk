FROM node:20-alpine AS widget-builder
WORKDIR /widget
COPY widget/package.json ./
RUN npm install
COPY widget/ ./
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx/nginx.conf /etc/nginx/nginx.conf
COPY --from=widget-builder /widget/dist/widget.js /usr/share/nginx/html/widget/widget.js
COPY demo-site/index.html /usr/share/nginx/html/demo/index.html
