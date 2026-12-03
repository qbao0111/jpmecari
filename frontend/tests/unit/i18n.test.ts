import { describe, expect, it } from 'vitest';
import { dictionaries } from '../../src/services/i18n';

describe('i18n', () => {
  it('English covers every Vietnamese key', () => {
    expect(Object.keys(dictionaries.en).sort()).toEqual(Object.keys(dictionaries.vi).sort());
  });
  it('Vietnamese is the default wording for monitoring controls', () => {
    expect(dictionaries.vi.start).toBe('Bắt đầu giám sát');
  });
});
