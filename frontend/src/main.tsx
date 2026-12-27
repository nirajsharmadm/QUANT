import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import './index.css';

// Transparently attach PIN session token to all local /api/* calls when QUANT_ACCESS_PIN is enabled
const originalFetch = window.fetch.bind(window);
window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
  const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
  const token = sessionStorage.getItem('quant_token');
  if (token && url.startsWith('/api/')) {
    const headers = new Headers(init?.headers || {});
    headers.set('X-Quant-Token', token);
    return originalFetch(input, { ...init, headers });
  }
  return originalFetch(input, init);
};

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
