FROM node:20-slim

WORKDIR /app

# Install dependencies first — separate layer for Docker cache
COPY package.json package-lock.json ./
RUN npm install

# Copy React source files (src/, public/, vite.config.js, etc.)
COPY . .

EXPOSE 3000

# Vite dev server — --host 0.0.0.0 makes it reachable from outside the container
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
