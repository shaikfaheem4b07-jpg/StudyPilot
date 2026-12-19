/**
 * Colors come from CSS variables in `src/index.css`, so the same classes work in
 * the dark and light themes. Each variable holds "R G B" channel values.
 */
const token = (name) => `rgb(var(--${name}) / <alpha-value>)`

/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: token('bg'),
        surface: token('surface'),
        card: token('card'),
        line: token('line'),
        hover: token('hover'),
        primary: token('primary'),
        accent: token('accent'),
        cyan: token('cyan'),
        ink: token('ink'),
        muted: token('muted'),
        err: token('err'),
        ok: token('ok'),
        warn: token('warn'),
      },
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
      },
      keyframes: {
        shimmer: {
          '0%': { backgroundPosition: '200% 0' },
          '100%': { backgroundPosition: '-200% 0' },
        },
      },
      animation: {
        shimmer: 'shimmer 1.6s linear infinite',
      },
    },
  },
  plugins: [],
}
