/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    './pages/**/*.{js,ts,jsx,tsx,mdx}',
    './components/**/*.{js,ts,jsx,tsx,mdx}',
    './app/**/*.{js,ts,jsx,tsx,mdx}',
  ],
  theme: {
    extend: {
      colors: {
        'sentinel-blue': '#1e40af',
        'sentinel-gold': '#fbbf24',
        'sentinel-green': '#10b981',
        'sentinel-red': '#ef4444',
      },
    },
  },
  plugins: [],
}