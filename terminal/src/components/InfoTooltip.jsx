import React, { useState } from 'react';
import { Info } from 'lucide-react';

/**
 * Lightweight hover/tap tooltip for explaining quant metrics and risk controls.
 */
export default function InfoTooltip({ text, align = 'center', side = 'top' }) {
  const [open, setOpen] = useState(false);

  const sideClass = side === 'bottom' ? 'top-full mt-2' : 'bottom-full mb-2';

  const alignClass =
    align === 'left'
      ? 'left-0'
      : align === 'right'
      ? 'right-0'
      : 'left-1/2 -translate-x-1/2';

  return (
    <span
      className="relative inline-flex items-center"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
        className="text-gray-500 hover:text-emerald-400 transition-colors cursor-pointer p-0.5"
        aria-label="More info"
      >
        <Info className="w-3.5 h-3.5" />
      </button>
      {open && (
        <span
          className={`absolute ${sideClass} ${alignClass} z-50 w-60 p-2.5 rounded-lg bg-[#0d1322] border border-[#2a3652] shadow-2xl text-[11px] font-normal normal-case tracking-normal text-gray-200 leading-relaxed pointer-events-none`}
        >
          {text}
        </span>
      )}
    </span>
  );
}
