/** Instella design tokens — colours resolve to CSS variables so light and dark themes share one system. */
const v = (name) => `rgb(var(--${name}) / <alpha-value>)`;
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        paper: v('paper'), surface: v('surface'), sunken: v('sunken'), line: v('line'), 'line-strong': v('line-strong'),
        ink: v('ink'), muted: v('muted'), faint: v('faint'),
        forest: v('forest'), 'forest-soft': v('forest-soft'), olive: v('olive'), bronze: v('bronze'),
        'bronze-soft': v('bronze-soft'), danger: v('danger'), 'danger-soft': v('danger-soft'),
        ok: v('ok'), 'ok-soft': v('ok-soft'), caution: v('caution'), 'caution-soft': v('caution-soft'),
        'on-forest': v('on-forest'), info: v('info'), 'info-soft': v('info-soft'), violet: v('violet'), 'violet-soft': v('violet-soft'),
      },
      fontFamily: {
        sans: ['"Instrument Sans"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        serif: ['Newsreader', 'ui-serif', 'Georgia', 'serif'],
      },
      fontSize: {
        '2xs': ['0.6875rem', { lineHeight: '1rem' }],
      },
      borderRadius: { DEFAULT: '8px', md: '8px', lg: '12px', xl: '16px' },
      boxShadow: {
        pop: '0 1px 2px rgb(var(--shadow) / 0.06), 0 8px 24px -6px rgb(var(--shadow) / 0.14)',
        hair: '0 1px 0 rgb(var(--shadow) / 0.04)',
        card: '0 1px 2px rgb(var(--shadow) / 0.04), 0 1px 3px rgb(var(--shadow) / 0.05)',
        lift: '0 2px 4px rgb(var(--shadow) / 0.05), 0 10px 24px -8px rgb(var(--shadow) / 0.14)',
      },
      maxWidth: { content: '76rem', prose: '42rem' },
    },
  },
  plugins: [],
};
