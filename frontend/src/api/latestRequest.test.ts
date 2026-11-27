import { describe, it, expect } from 'vitest';
import { latestRequest } from './latestRequest';
describe('latest resource response', () => {
  it('rejects late earlier responses', () => {
    const gate=latestRequest(); const old=gate.begin(); const next=gate.begin();
    expect(gate.current(old)).toBe(false); expect(gate.current(next)).toBe(true);
  });
  it('rejects responses after deletion or unmount', () => {
    const gate=latestRequest(); const ticket=gate.begin(); gate.invalidate();
    expect(gate.current(ticket)).toBe(false);
  });
});
