/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        'rock-dark': '#1b1916',
        'rock-panel': '#25221e',
        'rock-card': '#2f2b25',
        'rock-hover': '#3a352d',
        'rock-code': '#161412',
        'rock-border': '#463f35',
        parchment: '#f2eadf',
        'parchment-muted': '#b5a998',
        'gold-bright': '#f3c878',
        'gold-warm': '#d99f4e',
        patina: '#4d8f8b',
        'patina-bright': '#68b5b0',
        verified: '#56ad96',
        'warn-gold': '#e8b45a',
        'info-blue': '#5b9bd5',
        'warm-orange': '#d67c49',
        'danger-red': '#d9534f',
        'steel-blue': '#6fa3b8',
        archived: '#786e60',
      },
      fontFamily: {
        serif: ['Georgia', 'Cambria', '"Times New Roman"', 'Times', 'serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
    },
  },
  plugins: [],
};
