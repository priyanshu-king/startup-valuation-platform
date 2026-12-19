/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  // Enable opacity-based border colors (e.g. border-white/8)

  theme: {
    extend: {
      // ── Custom Spacing ─────────────────────────────────────
      spacing: {
        '4.5': '1.125rem',   // 18px — used for icon sizes (w-4.5, h-4.5)
      },
      // ── Brand Color Palette ────────────────────────────────
      colors: {
        // Royal / electric blue brand (Equinox aesthetic).
        brand: {
          50:  '#eff6ff',
          100: '#dbeafe',
          200: '#bfdbfe',
          300: '#93c5fd',
          400: '#60a5fa',
          500: '#2563eb',   // Electric royal blue
          600: '#1d5cff',
          700: '#1449d8',
          800: '#1e3a8a',
          900: '#102154',
          950: '#07102c',
        },
        accent: {
          400: '#38bdf8',   // Cyan sky
          500: '#0ea5e9',
          600: '#22d3ee',   // Bright cyan
        },
        surface: {
          900: '#02040a',   // Deep midnight canvas
          800: '#070d20',   // Dark navy card
          700: '#0c1530',   // Elevated navy panel
          600: '#142147',   // Hover / hairline surface
        },
      },

      // ── Typography ────────────────────────────────────────
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'Fira Code', 'monospace'],
        display: ['Inter', 'system-ui', 'sans-serif'],
      },

      // ── Custom Shadows ────────────────────────────────────
      boxShadow: {
        'card':      '0 8px 30px 0 rgba(0, 0, 0, 0.55), inset 0 1px 0 rgba(255, 255, 255, 0.06)',
        'card-lg':   '0 18px 56px 0 rgba(0, 0, 0, 0.68), inset 0 1px 0 rgba(255, 255, 255, 0.08)',
        'glow':      '0 10px 30px -6px rgba(29, 92, 255, 0.55)',
        'glow-sm':   '0 6px 20px -6px rgba(29, 92, 255, 0.45)',
        'glow-accent': '0 0 26px rgba(56, 189, 248, 0.30)',
      },

      // ── Gradients ─────────────────────────────────────────
      backgroundImage: {
        'gradient-brand':   'linear-gradient(180deg, #2e72ff 0%, #1449d8 100%)',
        'gradient-dark':    'linear-gradient(180deg, #02040a 0%, #070d20 100%)',
        'gradient-card':    'linear-gradient(160deg, rgba(10, 20, 48, 0.85) 0%, rgba(5, 10, 26, 0.85) 100%)',
        'gradient-glow':    'radial-gradient(ellipse at top, rgba(29, 92, 255, 0.22) 0%, transparent 62%)',
      },

      // ── Animation ─────────────────────────────────────────
      animation: {
        'fade-in':      'fadeIn 0.4s ease-out',
        'slide-up':     'slideUp 0.4s ease-out',
        'slide-down':   'slideDown 0.3s ease-out',
        'scale-in':     'scaleIn 0.3s ease-out',
        'pulse-slow':   'pulse 3s cubic-bezier(0.4, 0, 0.6, 1) infinite',
        'glow-pulse':   'glowPulse 2s ease-in-out infinite',
      },
      keyframes: {
        fadeIn: {
          '0%':   { opacity: '0' },
          '100%': { opacity: '1' },
        },
        slideUp: {
          '0%':   { opacity: '0', transform: 'translateY(16px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        slideDown: {
          '0%':   { opacity: '0', transform: 'translateY(-16px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        scaleIn: {
          '0%':   { opacity: '0', transform: 'scale(0.95)' },
          '100%': { opacity: '1', transform: 'scale(1)' },
        },
        glowPulse: {
          '0%, 100%': { boxShadow: '0 0 12px rgba(29, 92, 255, 0.28)' },
          '50%':      { boxShadow: '0 0 28px rgba(56, 189, 248, 0.45)' },
        },
      },

      // ── Border Radius ─────────────────────────────────────
      borderRadius: {
        '2xl': '1rem',
        '3xl': '1.5rem',
        '4xl': '2rem',
      },
    },
  },
  plugins: [],
}
