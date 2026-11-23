import { afterEach, describe, expect, it, vi } from 'vitest';
import { websocketUrl } from './config';

describe('websocketUrl', () => {
  afterEach(() => vi.unstubAllEnvs());

  it('stays on the page origin by default', () => {
    vi.stubEnv('VITE_WS_BASE_URL', '');
    expect(websocketUrl('/ws/notifications')).toBe('ws://localhost:3000/ws/notifications');
  });

  it('goes straight to the API where the web host cannot proxy WebSockets', () => {
    vi.stubEnv('VITE_WS_BASE_URL', 'wss://api.example.test/');
    expect(websocketUrl('/ws/notifications')).toBe('wss://api.example.test/ws/notifications');
  });
});
