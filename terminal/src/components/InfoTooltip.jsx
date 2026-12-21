import React, { useState, useRef, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { Info } from 'lucide-react';

/**
 * Portal-rendered hover/click tooltip.
 * Hovering shows it (with slight leave grace); clicking pins it open until Escape or outside click.
 */
export default function InfoTooltip({ text, align = 'center', side = 'top' }) {
  const [hoverOpen, setHoverOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [coords, setCoords] = useState(null);
  const triggerRef = useRef(null);
  const closeTimerRef = useRef(null);

  const open = hoverOpen || pinned;

  const updatePosition = () => {
    if (!triggerRef.current) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const width = Math.min(240, window.innerWidth - 24);
    const margin = 12;

    const resolvedSide = side === 'bottom' || rect.top < 110 ? 'bottom' : 'top';
    const top = resolvedSide === 'bottom' ? rect.bottom + 8 : rect.top - 8;

    let left =
      align === 'left'
        ? rect.left
        : align === 'right'
        ? rect.right - width
        : rect.left + rect.width / 2 - width / 2;

    left = Math.max(margin, Math.min(window.innerWidth - width - margin, left));
    setCoords({ top, left, resolvedSide, width });
  };

  useEffect(() => {
    return () => {
      if (closeTimerRef.current) clearTimeout(closeTimerRef.current);
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    updatePosition();
    const handleScrollOrResize = () => updatePosition();
    const handleDocClick = (e) => {
      if (pinned && triggerRef.current && !triggerRef.current.contains(e.target)) {
        setPinned(false);
        setHoverOpen(false);
      }
    };
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        setPinned(false);
        setHoverOpen(false);
      }
    };
    window.addEventListener('scroll', handleScrollOrResize, true);
    window.addEventListener('resize', handleScrollOrResize);
    document.addEventListener('mousedown', handleDocClick);
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('scroll', handleScrollOrResize, true);
      window.removeEventListener('resize', handleScrollOrResize);
      document.removeEventListener('mousedown', handleDocClick);
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [open, pinned, align, side]);

  const handleMouseEnter = () => {
    if (closeTimerRef.current) clearTimeout(closeTimerRef.current);
    updatePosition();
    setHoverOpen(true);
  };

  const handleMouseLeave = () => {
    if (pinned) return;
    closeTimerRef.current = setTimeout(() => setHoverOpen(false), 120);
  };

  return (
    <span
      ref={triggerRef}
      className="relative inline-flex items-center"
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
    >
      <button
        type="button"
        onMouseDown={(e) => e.stopPropagation()}
        onClick={(e) => {
          e.stopPropagation();
          updatePosition();
          setPinned((v) => !v);
        }}
        className={`transition-colors cursor-help p-0.5 ${
          pinned ? 'text-blue-400' : 'text-gray-500 hover:text-blue-400'
        }`}
        aria-label="More info"
      >
        <Info className="w-3.5 h-3.5" />
      </button>
      {open &&
        coords &&
        createPortal(
          <div
            style={{
              position: 'fixed',
              top: coords.top,
              left: coords.left,
              width: coords.width,
              transform: coords.resolvedSide === 'top' ? 'translateY(-100%)' : 'none',
            }}
            className="p91-tooltip z-[9999] p-2.5 rounded-lg text-[11px] font-normal normal-case tracking-normal leading-relaxed pointer-events-none"
          >
            {text}
          </div>,
          document.body
        )}
    </span>
  );
}
