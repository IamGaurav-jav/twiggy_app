/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
      },
      colors: {
        brand: {
          50: '#fff4ed',
          400: '#ff8a4c',
          500: '#ff6b2b',
          600: '#e85519',
        },
      },
    },
  },
  plugins: [],
};
