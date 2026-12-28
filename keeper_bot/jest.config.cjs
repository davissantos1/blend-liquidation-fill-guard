/* ESM-only deps pulled in by @stellar/stellar-sdk are transpiled to CommonJS for Jest. */
const esmOnly = ['@noble/.+', '@exodus/.+', 'uint8array-extras'];
const esmPattern = `node_modules[/\\\\](?:${esmOnly.join('|')})[/\\\\].+\\.js$`;
const scopes = esmOnly.map((d) => d.replace(/\/.*$/, '')).join('|');

module.exports = {
  testEnvironment: 'node',
  testMatch: ['<rootDir>/test/**/*.test.ts'],
  transform: {
    [esmPattern]: '<rootDir>/test/esm-to-cjs-transformer.cjs',
    '\\.ts$': ['ts-jest', { tsconfig: '<rootDir>/tsconfig.json' }],
  },
  transformIgnorePatterns: [`/node_modules/(?!(?:${scopes})/)`],
};
