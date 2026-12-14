import React from 'react';
import { cn } from '../../lib/utils';

const VARIANT_CLASSES = {
  default: 'bg-[#121724] text-gray-200 border-[#20293d]',
  secondary: 'bg-[#131a29] text-gray-300 border-[#20293d]',
  outline: 'bg-transparent text-gray-300 border-[#232d42]',
  success: 'badge-strong-buy',
  info: 'badge-momentum-buy',
  warning: 'badge-neutral',
  destructive: 'badge-avoid',
};

export function Badge({ className, variant = 'default', ...props }) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-bold tracking-wide uppercase whitespace-nowrap transition-colors',
        VARIANT_CLASSES[variant] || VARIANT_CLASSES.default,
        className
      )}
      {...props}
    />
  );
}
