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
        // Violet / electric-blue brand.
        brand: {
          50:  '#f5f3ff',
          100: '#ede9fe',
          200: '#ddd6fe',
          300: '#c4b5fd',
          400: '#a78bfa',
          500: '#8b5cf6',   // Primary violet
          600: '#7c3aed',
          700: '#6d28d9',
          800: '#5b21b6',
          900: '#4c1d95',
          950: '#2e1065',
        },
        accent: {
          400: '#60a5fa',   // Electric blue
          500: '#3b82f6',
          600: '#d946ef',   // Magenta
        },
        surface: {
          900: '#0b0b10',   // Page background
          800: '#14141c',   // Card background
          700: '#1b1b26',   // Elevated card
          600: '#23232f',   // Hover state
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
        'card':      '0 4px 24px 0 rgba(0, 0, 0, 0.35)',
        'card-lg':   '0 8px 48px 0 rgba(0, 0, 0, 0.45)',
        'glow':      '0 0 24px rgba(124, 58, 237, 0.35)',
        'glow-sm':   '0 0 12px rgba(124, 58, 237, 0.25)',
        'glow-accent': '0 0 24px rgba(217, 70, 239, 0.25)',
      },

      // ── Gradients ─────────────────────────────────────────
      backgroundImage: {
        'gradient-brand':   'linear-gradient(120deg, #7c3aed 0%, #3b82f6 100%)',
        'gradient-dark':    'linear-gradient(180deg, #0f1117 0%, #161b27 100%)',
        'gradient-card':    'linear-gradient(135deg, rgba(30, 37, 53, 0.8) 0%, rgba(22, 27, 39, 0.8) 100%)',
        'gradient-glow':    'radial-gradient(ellipse at top, rgba(124, 58, 237, 0.12) 0%, transparent 60%)',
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
          '0%, 100%': { boxShadow: '0 0 12px rgba(124, 58, 237, 0.25)' },
          '50%':      { boxShadow: '0 0 28px rgba(61, 90, 241, 0.50)' },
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
