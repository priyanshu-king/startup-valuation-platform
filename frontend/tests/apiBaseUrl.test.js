import test from 'node:test'
import assert from 'node:assert/strict'
import { resolveBaseUrl } from '../src/services/apiBaseUrl.js'

test('defaults to same-origin /api', () => {
  assert.equal(resolveBaseUrl(undefined, 'app.example.com'), '/api')
  assert.equal(resolveBaseUrl('  ', 'app.example.com'), '/api')
})

test('keeps an explicit production API URL and trims trailing slashes', () => {
  assert.equal(resolveBaseUrl('https://api.example.com/api/', 'app.example.com'), 'https://api.example.com/api')
})

test('ignores a localhost API URL on a deployed site', () => {
  const warn = console.warn
  console.warn = () => {}
  try {
    assert.equal(resolveBaseUrl('http://localhost:8000/api', 'app.example.com'), '/api')
    assert.equal(resolveBaseUrl('http://127.0.0.1:8000/api', 'startup.netlify.app'), '/api')
  } finally {
    console.warn = warn
  }
})

test('allows a localhost API URL during local development', () => {
  assert.equal(resolveBaseUrl('http://localhost:8000/api', 'localhost'), 'http://localhost:8000/api')
})
