FROM node:22-alpine
WORKDIR /app
COPY package.json .
RUN npm install && npm install -g serve@14
COPY . .
# The API address is fixed into the page when it is built.
ARG VITE_API_URL=http://localhost:8001
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build
CMD ["sh", "-c", "serve -s dist -l tcp://0.0.0.0:${PORT:-5173}"]
