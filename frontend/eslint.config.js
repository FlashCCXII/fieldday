import js from '@eslint/js'
import globals from 'globals'
import react from 'eslint-plugin-react'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import { defineConfig, globalIgnores } from 'eslint/config'

export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{js,jsx}'],
    extends: [
      js.configs.recommended,
      reactHooks.configs['recommended-latest'],
      reactRefresh.configs.vite,
    ],
    plugins: { react },
    languageOptions: {
      ecmaVersion: 2020,
      globals: globals.browser,
      parserOptions: {
        ecmaVersion: 'latest',
        ecmaFeatures: { jsx: true },
        sourceType: 'module',
      },
    },
    settings: { react: { version: 'detect' } },
    rules: {
      // Without this, components referenced only inside JSX (e.g. a destructured
      // `icon: Icon` rendered as <Icon />) are reported as unused variables.
      'react/jsx-uses-vars': 'error',
      'react/jsx-uses-react': 'error',
      // This build compiles JSX to React.createElement (no automatic runtime),
      // so a file with JSX and no `import React` builds fine and then crashes
      // with "React is not defined" when it renders - AvailabilityNotice did,
      // only for players on the injury report (Sept 2026).
      'react/react-in-jsx-scope': 'error',
      'no-unused-vars': ['error', { varsIgnorePattern: '^[A-Z_]', argsIgnorePattern: '^_' }],
    },
  },
  {
    // Context modules intentionally export both a provider component and its
    // consumer hook. Splitting them purely to satisfy Fast Refresh would add
    // indirection without benefit.
    files: ['src/contexts/**/*.jsx'],
    rules: { 'react-refresh/only-export-components': 'off' },
  },
])
