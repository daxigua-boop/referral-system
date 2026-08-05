/** Display formatting helpers, kept apart from components for fast-refresh. */

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatCredits(amount: number): string {
  return `${amount > 0 ? '+' : ''}${amount.toLocaleString()}`;
}
