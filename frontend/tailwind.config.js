/** Warna `components/ui/` = nama di src/index.css yang merujuk token `--kn-*`. `bg-primary/90` dicampur dengan bening oleh peramban. */
const warna = (nama) => ({ opacityVariable, opacityValue }) => (opacityVariable || opacityValue === undefined
  ? `var(${nama})` : `color-mix(in srgb, var(${nama}) calc(${opacityValue} * 100%), transparent)`);

/** @type {import('tailwindcss').Config} */
module.exports = {
    darkMode: ["class"],
    content: [
    "./src/**/*.{js,jsx,ts,tsx}",
    "./public/index.html"
  ],
  theme: {
    extend: {
      // FIX-4 — Standar UI Gudang v1 (docs/KN_37_STANDAR_UI_GUDANG.md, K-B4-02/03). Kode baru memakai kelas ini
      // (`text-fs-14`, `text-kn-text-2`, `bg-kn-action`…) — bukan `text-[11px]`/`text-[#8E8E93]` (ratchet G-UI-01/02).
      fontSize: {
        'fs-12': ['12px', '16px'],
        'fs-13': ['13px', '18px'],
        'fs-14': ['14px', '20px'],
        'fs-16': ['16px', '24px'],
        'fs-20': ['20px', '28px'],
        'fs-24': ['24px', '32px'],
        'fs-kiosk-40': ['40px', '48px'],
        'fs-kiosk-64': ['64px', '72px'],
      },
      minHeight: { touch: '48px', 'touch-primary': '56px' },
      minWidth: { touch: '48px' },
      borderRadius: {
        lg: 'var(--radius)',
        md: 'calc(var(--radius) - 2px)',
        sm: 'calc(var(--radius) - 4px)'
      },
      colors: {
        kn: {
          text: 'var(--kn-text)', 'text-2': 'var(--kn-text-2)', neutral: 'var(--kn-neutral)',
          'neutral-soft': 'var(--kn-neutral-soft)', action: 'var(--kn-action)', 'action-soft': 'var(--kn-action-soft)',
          'success-text': 'var(--kn-success-text)', 'success-solid': 'var(--kn-success-solid)',
          'success-soft': 'var(--kn-success-soft)', 'warning-text': 'var(--kn-warning-text)',
          'warning-soft': 'var(--kn-warning-soft)', 'danger-text': 'var(--kn-danger-text)', danger: 'var(--kn-danger)',
          'danger-soft': 'var(--kn-danger-soft)', 'special-text': 'var(--kn-special-text)',
          'special-soft': 'var(--kn-special-soft)', 'field-border': 'var(--kn-field-border)', divider: 'var(--kn-divider)',
        },
        background: warna('--background'),
        foreground: warna('--foreground'),
        card: {
          DEFAULT: warna('--card'),
          foreground: warna('--card-foreground')
        },
        popover: {
          DEFAULT: warna('--popover'),
          foreground: warna('--popover-foreground')
        },
        primary: {
          DEFAULT: warna('--primary'),
          foreground: warna('--primary-foreground')
        },
        secondary: {
          DEFAULT: warna('--secondary'),
          foreground: warna('--secondary-foreground')
        },
        muted: {
          DEFAULT: warna('--muted'),
          foreground: warna('--muted-foreground')
        },
        accent: {
          DEFAULT: warna('--accent'),
          foreground: warna('--accent-foreground')
        },
        destructive: {
          DEFAULT: warna('--destructive'),
          foreground: warna('--destructive-foreground')
        },
        border: warna('--border'),
        input: warna('--input'),
        ring: warna('--ring'),
        chart: {
          '1': warna('--chart-1'),
          '2': warna('--chart-2'),
          '3': warna('--chart-3'),
          '4': warna('--chart-4'),
          '5': warna('--chart-5')
        }
      },
      keyframes: {
        'accordion-down': {
          from: {
            height: '0'
          },
          to: {
            height: 'var(--radix-accordion-content-height)'
          }
        },
        'accordion-up': {
          from: {
            height: 'var(--radix-accordion-content-height)'
          },
          to: {
            height: '0'
          }
        }
      },
      animation: {
        'accordion-down': 'accordion-down 0.2s ease-out',
        'accordion-up': 'accordion-up 0.2s ease-out'
      }
    }
  },
  plugins: [require("tailwindcss-animate")],
};