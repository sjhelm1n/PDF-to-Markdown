FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY index.html tsconfig.json vite.config.ts ./
COPY src ./src
RUN npm run build
FROM nginx:stable-alpine
COPY --from=build /app/dist /usr/share/nginx/html
ENV PDF2MD_MAX_UPLOAD_REQUEST_BYTES=105906176 PDF2MD_MAX_EDIT_REQUEST_BYTES=25165824
COPY nginx.conf /etc/nginx/pdf2md.conf.template
USER nginx
EXPOSE 8080
ENTRYPOINT []
CMD ["sh", "-ec", "envsubst '${PDF2MD_MAX_UPLOAD_REQUEST_BYTES} ${PDF2MD_MAX_EDIT_REQUEST_BYTES}' < /etc/nginx/pdf2md.conf.template > /tmp/pdf2md.conf; exec nginx -c /tmp/pdf2md.conf -g 'daemon off;'"]
