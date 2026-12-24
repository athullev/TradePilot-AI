import type { ReactNode } from 'react';

interface SectionHeaderProps {
  title: string;
  subtitle?: string;
  meta?: string;
  action?: ReactNode;
}

export function SectionHeader({ title, subtitle, meta, action }: SectionHeaderProps) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        {meta && (
          <p className="mb-1.5 text-xs font-medium tracking-wide text-[#C9A65C]">
            {meta}
          </p>
        )}
        <h1 className="text-2xl font-semibold tracking-tight text-[#F1EFEA] sm:text-[28px] [text-wrap:balance]">
          {title}
        </h1>
        {subtitle && (
          <p className="mt-1 text-sm text-[#9A958B]">{subtitle}</p>
        )}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

interface SegmentedOption<T extends string> {
  value: T;
  label: string;
}

interface SegmentedControlProps<T extends string> {
  options: SegmentedOption<T>[];
  value: T;
  onChange: (value: T) => void;
  ariaLabel: string;
}

export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
}: SegmentedControlProps<T>) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className="inline-flex items-center gap-0.5 rounded-lg border border-[#262522] bg-[#121210] p-1"
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(opt.value)}
            className={`whitespace-nowrap shrink-0 rounded-md px-3 py-1.5 text-xs font-medium transition-colors duration-150 cursor-pointer ${
              active
                ? 'bg-[#252420] text-[#F1EFEA]'
                : 'text-[#8F8A80] hover:text-[#D9D4C9]'
            }`}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

interface SparklineProps {
  data: number[];
  positive: boolean;
  height?: number;
}

export function MiniSparkline({ data, positive, height = 34 }: SparklineProps) {
  if (data.length < 2) return null;
  const min = Math.min(...data);
  const max = Math.max(...data);
  const range = Math.max(max - min, 0.0001);
  const width = 104;
  const pad = 3;

  const points = data
    .map((val, i) => {
      const x = (i / (data.length - 1)) * width;
      const y = height - pad - ((val - min) / range) * (height - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');

  const stroke = positive ? '#4ADEA8' : '#F27979';

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className="overflow-visible shrink-0"
      aria-hidden="true"
    >
      <polyline
        fill="none"
        stroke={stroke}
        strokeWidth="1.6"
        strokeLinejoin="round"
        strokeLinecap="round"
        points={points}
      />
    </svg>
  );
}

export function MockDataBanner({ text }: { text?: string }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-[#22211E] bg-[#11110F] px-4 py-2 text-xs text-[#9A958B] sm:px-6">
      <span>
        {text ?? 'Simulated prototype data · Mock NASDAQ & US30 telemetry for UI review only'}
      </span>
      <span className="hidden whitespace-nowrap shrink-0 font-mono text-[11px] text-[#7D786E] sm:inline">
        FastAPI adapter ready
      </span>
    </div>
  );
}
