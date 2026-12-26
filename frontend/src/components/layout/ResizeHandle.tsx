import { useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';

interface ResizeHandleProps {
  /** 'vertical' renders a vertical bar dragged left/right; 'horizontal' renders a bar dragged up/down. */
  orientation: 'vertical' | 'horizontal';
  label: string;
  onDelta: (deltaPx: number) => void;
  onReset?: () => void;
  className?: string;
}

export function ResizeHandle({
  orientation,
  label,
  onDelta,
  onReset,
  className = '',
}: ResizeHandleProps) {
  const [dragging, setDragging] = useState(false);
  const lastPos = useRef<number | null>(null);
  const isVertical = orientation === 'vertical';

  function handlePointerDown(e: PointerEvent<HTMLDivElement>) {
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragging(true);
    lastPos.current = isVertical ? e.clientX : e.clientY;
  }

  function handlePointerMove(e: PointerEvent<HTMLDivElement>) {
    if (!dragging || lastPos.current === null) return;
    const current = isVertical ? e.clientX : e.clientY;
    const delta = current - lastPos.current;
    if (delta !== 0) {
      lastPos.current = current;
      onDelta(delta);
    }
  }

  function handlePointerUp() {
    setDragging(false);
    lastPos.current = null;
  }

  function handleKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const step = e.shiftKey ? 48 : 20;
    if (isVertical) {
      if (e.key === 'ArrowLeft') {
        e.preventDefault();
        onDelta(-step);
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        onDelta(step);
      }
    } else {
      if (e.key === 'ArrowUp') {
        e.preventDefault();
        onDelta(-step);
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        onDelta(step);
      }
    }
    if ((e.key === 'Home' || e.key === '0') && onReset) {
      e.preventDefault();
      onReset();
    }
  }

  return (
    <div
      role="separator"
      tabIndex={0}
      aria-orientation={orientation}
      aria-label={label}
      title={`${label} (drag to resize · double-click to reset)`}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
      onDoubleClick={onReset}
      onKeyDown={handleKeyDown}
      className={`group relative select-none touch-none flex items-center justify-center shrink-0 focus:outline-none focus-visible:ring-1 focus-visible:ring-brand ${
        isVertical
          ? 'w-[6px] cursor-col-resize bg-sidebar hover:bg-brand/15 border-x border-line'
          : 'h-[6px] cursor-row-resize bg-sidebar hover:bg-brand/15 border-y border-line'
      } ${dragging ? 'bg-brand/25' : ''} ${className}`}
    >
      <span
        aria-hidden="true"
        className={`rounded-full transition-colors ${
          isVertical ? 'w-[2px] h-8' : 'h-[2px] w-10'
        } ${
          dragging
            ? 'bg-brand'
            : 'bg-line group-hover:bg-brand/80'
        }`}
      />
    </div>
  );
}
