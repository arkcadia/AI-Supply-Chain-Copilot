import { useCallback, useState } from 'react';

export interface WorkspaceLayout {
  overviewInspectorPct: number;
  overviewMapHeightPx: number;
  eventsInspectorPct: number;
  eventsMapHeightPx: number;
  drawerWidthPx: number;
}

export const DEFAULT_LAYOUT: WorkspaceLayout = {
  overviewInspectorPct: 36,
  overviewMapHeightPx: 268,
  eventsInspectorPct: 36,
  eventsMapHeightPx: 320,
  drawerWidthPx: 540,
};

export const LAYOUT_LIMITS = {
  inspectorPct: { min: 20, max: 58 },
  overviewMapHeightPx: { min: 170, max: 560 },
  eventsMapHeightPx: { min: 180, max: 580 },
  drawerWidthPx: { min: 360, max: 860 },
} as const;

const STORAGE_KEY = 'sc-copilot-layout-v1';

function clamp(val: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, val));
}

function sanitizeLayout(raw: Partial<WorkspaceLayout>): WorkspaceLayout {
  return {
    overviewInspectorPct: clamp(
      Number(raw.overviewInspectorPct ?? DEFAULT_LAYOUT.overviewInspectorPct),
      LAYOUT_LIMITS.inspectorPct.min,
      LAYOUT_LIMITS.inspectorPct.max
    ),
    overviewMapHeightPx: clamp(
      Number(raw.overviewMapHeightPx ?? DEFAULT_LAYOUT.overviewMapHeightPx),
      LAYOUT_LIMITS.overviewMapHeightPx.min,
      LAYOUT_LIMITS.overviewMapHeightPx.max
    ),
    eventsInspectorPct: clamp(
      Number(raw.eventsInspectorPct ?? DEFAULT_LAYOUT.eventsInspectorPct),
      LAYOUT_LIMITS.inspectorPct.min,
      LAYOUT_LIMITS.inspectorPct.max
    ),
    eventsMapHeightPx: clamp(
      Number(raw.eventsMapHeightPx ?? DEFAULT_LAYOUT.eventsMapHeightPx),
      LAYOUT_LIMITS.eventsMapHeightPx.min,
      LAYOUT_LIMITS.eventsMapHeightPx.max
    ),
    drawerWidthPx: clamp(
      Number(raw.drawerWidthPx ?? DEFAULT_LAYOUT.drawerWidthPx),
      LAYOUT_LIMITS.drawerWidthPx.min,
      LAYOUT_LIMITS.drawerWidthPx.max
    ),
  };
}

function loadSavedLayout(): WorkspaceLayout {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_LAYOUT;
    const parsed = JSON.parse(raw) as Partial<WorkspaceLayout>;
    return sanitizeLayout(parsed);
  } catch {
    return DEFAULT_LAYOUT;
  }
}

export function usePersistentLayout() {
  const [layout, setLayout] = useState<WorkspaceLayout>(loadSavedLayout);

  const updateLayout = useCallback(
    (
      patchOrUpdater:
        | Partial<WorkspaceLayout>
        | ((prev: WorkspaceLayout) => Partial<WorkspaceLayout>)
    ) => {
      setLayout((prev) => {
        const patch =
          typeof patchOrUpdater === 'function' ? patchOrUpdater(prev) : patchOrUpdater;
        const next = sanitizeLayout({ ...prev, ...patch });
        try {
          window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
        } catch {
          // Ignore storage quota / privacy mode errors
        }
        return next;
      });
    },
    []
  );

  const resetLayout = useCallback(() => {
    setLayout(DEFAULT_LAYOUT);
    try {
      window.localStorage.removeItem(STORAGE_KEY);
    } catch {
      // Ignore storage errors
    }
  }, []);

  const isCustomized =
    Math.abs(layout.overviewInspectorPct - DEFAULT_LAYOUT.overviewInspectorPct) > 0.5 ||
    Math.abs(layout.overviewMapHeightPx - DEFAULT_LAYOUT.overviewMapHeightPx) > 2 ||
    Math.abs(layout.eventsInspectorPct - DEFAULT_LAYOUT.eventsInspectorPct) > 0.5 ||
    Math.abs(layout.eventsMapHeightPx - DEFAULT_LAYOUT.eventsMapHeightPx) > 2 ||
    Math.abs(layout.drawerWidthPx - DEFAULT_LAYOUT.drawerWidthPx) > 2;

  return { layout, updateLayout, resetLayout, isCustomized };
}
