/**
 * Canonical en-US number, currency, and unit formatters so European/French
 * browser locales never mix spaces/commas ("1 212,5 kg") with US decimals ("99.6%").
 */

const INT_FMT = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });
const DEC1_FMT = new Intl.NumberFormat('en-US', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const DEC2_FMT = new Intl.NumberFormat('en-US', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const USD_INT_FMT = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 0,
});
const USD_DEC_FMT = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function formatInt(value: number): string {
  return INT_FMT.format(Math.round(value));
}

export function formatDecimal(value: number, digits: 1 | 2 = 1): string {
  return digits === 2 ? DEC2_FMT.format(value) : DEC1_FMT.format(value);
}

export function formatUsd(value: number, cents = false): string {
  return cents ? USD_DEC_FMT.format(value) : USD_INT_FMT.format(Math.round(value));
}

export function formatSignedUsd(value: number, cents = false): string {
  const abs = Math.abs(value);
  const formatted = cents ? USD_DEC_FMT.format(abs) : USD_INT_FMT.format(Math.round(abs));
  return value >= 0 ? `+${formatted}` : `-${formatted}`;
}

export function formatKg(value: number): string {
  return `${INT_FMT.format(Math.round(value))} kg`;
}

export function formatKm(value: number): string {
  return `${INT_FMT.format(Math.round(value))} km`;
}
