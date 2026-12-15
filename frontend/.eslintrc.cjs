/* ESLint 8 config for `npm run lint`, using only the plugins already in
 * devDependencies. Mirrors the rules in .oxlintrc.json (rules-of-hooks as an
 * error, only-export-components as a warning) plus the recommended sets. */
module.exports = {
  root: true,
  env: { browser: true, es2022: true },
  parserOptions: { ecmaVersion: 'latest', sourceType: 'module', ecmaFeatures: { jsx: true } },
  settings: { react: { version: '18.3' } },
  plugins: ['react', 'react-hooks', 'react-refresh'],
  extends: [
    'eslint:recommended',
    'plugin:react/recommended',
    'plugin:react/jsx-runtime',
    'plugin:react-hooks/recommended',
  ],
  ignorePatterns: ['dist', 'node_modules', 'coverage'],
  rules: {
    'react-hooks/rules-of-hooks': 'error',
    // Files that export a component plus one small helper or constant. These
    // only affect hot reloading in development, never the production build.
    'react-refresh/only-export-components': ['warn', {
      allowConstantExport: true,
      allowExportNames: ['FOUNDER', 'formatInr', 'formatCurrency', 'formatPercent', 'useAuth', 'useHashScroll', 'exportRoadmapJson'],
    }],
    // Apostrophes and quotes in JSX text render correctly; escaping is cosmetic.
    'react/no-unescaped-entities': 'off',
    // The project does not use PropTypes; props are documented in JSDoc instead.
    'react/prop-types': 'off',
  },
  overrides: [
    // Node test runner files and build configs run in Node, not the browser.
    { files: ['tests/**/*.js', '*.config.js', '.eslintrc.cjs'], env: { node: true } },
    // react-three-fiber props (position, intensity, args…) are not DOM attributes.
    { files: ['src/components/landing/HeroScene.jsx'], rules: { 'react/no-unknown-property': 'off' } },
  ],
}
