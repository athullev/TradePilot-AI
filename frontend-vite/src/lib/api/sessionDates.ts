/**
 * Default analytical session date for the TPO request, computed in
 * America/New_York (DST handled by the browser's Intl time-zone data).
 * Mirrors backend/services/session_calendar.py:
 *
 *  - new_york_rth: today if New York time is at/after 09:30 on a weekday,
 *    otherwise the previous weekday (the latest RTH session that began).
 *  - analytical_day: the day containing "now" (18:00 New York roll); on a
 *    weekend, before the Sunday 18:00 open, the previous Friday.
 */
export type SessionSegment = 'new_york_rth' | 'analytical_day';

interface NyParts {
  year: number;
  month: number;
  day: number;
  weekday: number; // 0 = Sunday
  minutes: number; // minutes since midnight
}

const WEEKDAYS: Record<string, number> = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };

export function newYorkParts(nowMs: number): NyParts {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    weekday: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(new Date(nowMs));
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? '';
  return {
    year: Number(get('year')),
    month: Number(get('month')),
    day: Number(get('day')),
    weekday: WEEKDAYS[get('weekday')] ?? 0,
    minutes: Number(get('hour')) * 60 + Number(get('minute')),
  };
}

function shift(parts: NyParts, days: number): { y: number; m: number; d: number; w: number } {
  const date = new Date(Date.UTC(parts.year, parts.month - 1, parts.day + days));
  return { y: date.getUTCFullYear(), m: date.getUTCMonth() + 1, d: date.getUTCDate(), w: date.getUTCDay() };
}

function iso(value: { y: number; m: number; d: number }): string {
  return `${value.y}-${String(value.m).padStart(2, '0')}-${String(value.d).padStart(2, '0')}`;
}

function previousWeekday(parts: NyParts): string {
  let offset = -1;
  let candidate = shift(parts, offset);
  while (candidate.w === 0 || candidate.w === 6) {
    offset -= 1;
    candidate = shift(parts, offset);
  }
  return iso(candidate);
}

const RTH_OPEN = 9 * 60 + 30;
const DAY_ROLL = 18 * 60;

export function defaultSessionDate(segment: SessionSegment, nowMs: number): string {
  const ny = newYorkParts(nowMs);
  const weekend = ny.weekday === 0 || ny.weekday === 6;

  if (segment === 'new_york_rth') {
    if (weekend || ny.minutes < RTH_OPEN) return previousWeekday(ny);
    return iso(shift(ny, 0));
  }

  // analytical_day
  const beforeSundayOpen = ny.weekday === 6 || (ny.weekday === 0 && ny.minutes < DAY_ROLL);
  const fridayAfterRoll = ny.weekday === 5 && ny.minutes >= DAY_ROLL;
  if (fridayAfterRoll) return iso(shift(ny, 0));
  if (beforeSundayOpen) return previousWeekday(ny);
  if (ny.minutes >= DAY_ROLL) {
    const next = shift(ny, 1);
    return iso(next);
  }
  return iso(shift(ny, 0));
}
