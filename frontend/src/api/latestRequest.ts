// Only the latest requested resource may update its preview.
export function latestRequest() {
  let version = 0;
  return {
    begin: () => ++version,
    current: (ticket: number) => ticket === version,
    invalidate: () => { version++; },
  };
}
