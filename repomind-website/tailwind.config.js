/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Segoe UI', 'SF Pro Text', '-apple-system', 'BlinkMacSystemFont', 'sans-serif'],
        display: ['Segoe UI', 'SF Pro Display', '-apple-system', 'sans-serif'],
        mono: ['Cascadia Code', 'Consolas', 'ui-monospace', 'monospace'],
      },
      colors: {
        obsidian: '#06070a',
        surface: '#0d1017',
        panel: '#121622',
      },
    },
  },
  plugins: [],
};
