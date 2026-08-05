/**
 * Copy-to-clipboard referral link with the raw code shown alongside.
 *
 * Sharing is the whole point of a referral system, so this is deliberately the
 * most prominent interaction on the dashboard.
 */

import { useState } from 'react';

export function ReferralLinkBox({ link, code }: { link: string; code: string }) {
  const [copied, setCopied] = useState<'link' | 'code' | null>(null);

  async function copy(value: string, kind: 'link' | 'code') {
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      // Clipboard API needs a secure context; fall back to a legacy selection.
      const input = document.createElement('textarea');
      input.value = value;
      document.body.appendChild(input);
      input.select();
      document.execCommand('copy');
      document.body.removeChild(input);
    }
    setCopied(kind);
    setTimeout(() => setCopied(null), 1800);
  }

  return (
    <div className="stack" style={{ gap: 12 }}>
      <div className="link-box">
        <div className="link-box__value" title={link}>
          {link}
        </div>
        <button type="button" className="btn" onClick={() => copy(link, 'link')}>
          {copied === 'link' ? 'Copied' : 'Copy link'}
        </button>
      </div>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div className="row" style={{ gap: 8 }}>
          <span className="muted" style={{ fontSize: 13 }}>
            Invite code
          </span>
          <span className="code-chip">{code}</span>
        </div>
        <button
          type="button"
          className="btn btn--ghost btn--sm"
          onClick={() => copy(code, 'code')}
        >
          {copied === 'code' ? 'Copied' : 'Copy code'}
        </button>
      </div>
    </div>
  );
}
