
FROM node:20-alpine

WORKDIR /app

# Copy package files
COPY package.json ./
RUN npm install --silent

# Copy app files
COPY . .

# Expose port
EXPOSE 3000

# Start the app in development mode (use "npm start" for production)
CMD ["npm", "run", "dev"]
