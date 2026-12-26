/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
        display: ['"Space Grotesk"', 'Inter', 'system-ui', 'sans-serif'],
      },
      colors: {
        pitch: {
          950: '#050b12',
          900: '#0a1320',
          800: '#111e30',
          700: '#1b2c44',
        },
        signal: {
          live: '#10b981',
          four: '#3b82f6',
          six: '#f59e0b',
          wicket: '#ef4444',
        },
      },
    },
  },
  plugins: [],
};
