import type { ApprovalLevel, ShipmentSummary, TransportMode, WarehouseSummary } from '../api/types';

export interface HubCoord {
  id: string;
  label: string;
  coords: [number, number]; // [lon, lat]
  backupHub: string;
  labelDx: number;
  labelDy: number;
  textAnchor: 'start' | 'end';
}

export const WAREHOUSE_COORDS: Record<string, HubCoord> = {
  'WH-001': {
    id: 'WH-001',
    label: 'Rotterdam',
    coords: [4.4777, 51.9244],
    backupHub: 'WH-002 Hamburg Port Distribution',
    labelDx: -14,
    labelDy: 12,
    textAnchor: 'end',
  },
  'WH-002': {
    id: 'WH-002',
    label: 'Hamburg',
    coords: [9.9937, 53.5511],
    backupHub: 'WH-001 Rotterdam EuroHub',
    labelDx: 14,
    labelDy: -10,
    textAnchor: 'start',
  },
  'WH-003': {
    id: 'WH-003',
    label: 'Los Angeles',
    coords: [-118.2437, 33.7701],
    backupHub: 'WH-004 Savannah Atlantic Hub',
    labelDx: -12,
    labelDy: 4,
    textAnchor: 'end',
  },
  'WH-004': {
    id: 'WH-004',
    label: 'Savannah',
    coords: [-81.0912, 32.0809],
    backupHub: 'WH-003 Los Angeles Gateway DC',
    labelDx: 12,
    labelDy: 10,
    textAnchor: 'start',
  },
  'WH-005': {
    id: 'WH-005',
    label: 'Singapore',
    coords: [103.8198, 1.3521],
    backupHub: 'WH-006 Tokyo Bay Fulfillment',
    labelDx: -12,
    labelDy: 14,
    textAnchor: 'end',
  },
  'WH-006': {
    id: 'WH-006',
    label: 'Tokyo',
    coords: [139.7454, 35.6586],
    backupHub: 'WH-005 Singapore Strait Logistics',
    labelDx: 12,
    labelDy: 2,
    textAnchor: 'start',
  },
};

export const WAREHOUSE_NAME_TO_ID: Record<string, string> = {
  'Rotterdam EuroHub': 'WH-001',
  'Hamburg Port Distribution': 'WH-002',
  'Los Angeles Gateway DC': 'WH-003',
  'Savannah Atlantic Hub': 'WH-004',
  'Singapore Strait Logistics': 'WH-005',
  'Tokyo Bay Fulfillment': 'WH-006',
};

export const COUNTRY_COORDS: Record<string, [number, number]> = {
  Taiwan: [121.5654, 25.033],
  China: [114.0579, 22.5431], // Shenzhen
  Sweden: [18.0686, 59.3293],
  Germany: [11.582, 48.1351], // Bavaria
  Vietnam: [106.6297, 10.8231],
  Japan: [135.5023, 34.6937], // Osaka
  India: [72.8777, 19.076], // Mumbai
  Mexico: [-100.3161, 25.6866], // Monterrey
  Netherlands: [4.4777, 51.9244],
  'South Korea': [129.0756, 35.1796], // Busan
  Poland: [18.6466, 54.352], // Gdansk
  Brazil: [-46.3336, -23.9608], // Santos
};

export function resolveWarehouseId(s: ShipmentSummary): string | null {
  if (s.warehouse_id && WAREHOUSE_COORDS[s.warehouse_id]) return s.warehouse_id;
  return WAREHOUSE_NAME_TO_ID[s.warehouse_name] ?? null;
}

export function resolveOriginCoords(s: ShipmentSummary): [number, number] | null {
  if (s.supplier_country && COUNTRY_COORDS[s.supplier_country]) {
    return COUNTRY_COORDS[s.supplier_country];
  }
  const name = s.supplier_name.toLowerCase();
  if (name.includes('shenzhen')) return COUNTRY_COORDS.China;
  if (name.includes('apex')) return COUNTRY_COORDS.Taiwan;
  if (name.includes('nordic')) return COUNTRY_COORDS.Sweden;
  if (name.includes('bavaria')) return COUNTRY_COORDS.Germany;
  if (name.includes('pacific rim')) return COUNTRY_COORDS.Vietnam;
  if (name.includes('osaka')) return COUNTRY_COORDS.Japan;
  if (name.includes('mumbai')) return COUNTRY_COORDS.India;
  if (name.includes('monterrey')) return COUNTRY_COORDS.Mexico;
  if (name.includes('rotterdam')) return COUNTRY_COORDS.Netherlands;
  if (name.includes('busan')) return COUNTRY_COORDS['South Korea'];
  if (name.includes('gdansk')) return COUNTRY_COORDS.Poland;
  if (name.includes('santos')) return COUNTRY_COORDS.Brazil;
  return null;
}

export function formatApprovalLevel(level: ApprovalLevel): {
  label: string;
  tone: 'ok' | 'warn' | 'risk' | 'muted';
} {
  switch (level) {
    case 'auto_approved':
      return { label: 'Auto-Approved (Ops Lead)', tone: 'ok' };
    case 'regional_ops_manager':
      return { label: 'Regional Ops Manager', tone: 'warn' };
    case 'vp_supply_chain':
      return { label: 'VP Supply Chain', tone: 'risk' };
    case 'not_recommended':
      return { label: 'Not Recommended', tone: 'muted' };
  }
}

export function riskFromCongestion(s: ShipmentSummary): 'high' | 'medium' | 'low' {
  if (typeof s.delay_probability === 'number') {
    if (s.delay_probability >= 0.65) return 'high';
    if (s.delay_probability >= 0.35) return 'medium';
    return 'low';
  }
  if (s.port_congestion_index >= 0.72 || (s.is_delayed && s.port_congestion_index >= 0.55)) {
    return 'high';
  }
  if (s.port_congestion_index >= 0.45 || s.weather_risk_index >= 0.6) {
    return 'medium';
  }
  return 'low';
}

const EU_COUNTRIES = new Set(['Sweden', 'Germany', 'Netherlands', 'Poland']);
const LAND_RAIL_CORRIDORS: ReadonlySet<string> = new Set([
  // Intra-Europe overland & rail
  'EU->EU-West',
  'EU->EU-North',
  // Trans-Eurasian rail (China -> Europe)
  'China->EU-West',
  'China->EU-North',
  // North America overland (Mexico -> US)
  'Mexico->US-West',
  'Mexico->US-East',
  // Intra-APAC mainland (China/Vietnam -> Singapore)
  'China->APAC-South',
  'Vietnam->APAC-South',
]);

/**
 * Determine physically feasible transport modes for an origin -> destination hub lane.
 * Transoceanic lanes (e.g. Brazil -> Los Angeles, Taiwan -> Rotterdam) restrict overland Rail/Road.
 */
export function getFeasibleModes(
  supplierCountry: string | undefined,
  warehouseRegion: string | undefined,
  currentMode?: TransportMode
): TransportMode[] {
  const feasible = new Set<TransportMode>(['Sea', 'Air']);
  if (currentMode) feasible.add(currentMode);

  if (supplierCountry && warehouseRegion) {
    const groupKey = EU_COUNTRIES.has(supplierCountry)
      ? `EU->${warehouseRegion}`
      : `${supplierCountry}->${warehouseRegion}`;
    if (LAND_RAIL_CORRIDORS.has(groupKey)) {
      feasible.add('Rail');
      if (EU_COUNTRIES.has(supplierCountry) || supplierCountry === 'Mexico') {
        feasible.add('Road');
      }
    }
  }
  return ['Sea', 'Air', 'Rail', 'Road'].filter((m): m is TransportMode =>
    feasible.has(m as TransportMode)
  );
}

/**
 * Select a safe, non-congested (< 85% utilization) divert target warehouse dynamically
 * so hubs never recommend diverting inbound freight into OVERFLOW or ALERT warehouses.
 */
export function selectSafeDivertTarget(
  hub: WarehouseSummary,
  allWarehouses: WarehouseSummary[]
): { target: WarehouseSummary | null; isSameMacro: boolean } {
  const macro = hub.region.split('-')[0];
  const nominalCandidates = allWarehouses
    .filter((w) => w.warehouse_id !== hub.warehouse_id && w.capacity_utilization_pct < 85)
    .sort((a, b) => a.capacity_utilization_pct - b.capacity_utilization_pct);

  const sameMacro = nominalCandidates.find((w) => w.region.split('-')[0] === macro);
  if (sameMacro) return { target: sameMacro, isSameMacro: true };
  if (nominalCandidates.length > 0) {
    return { target: nominalCandidates[0], isSameMacro: false };
  }
  return { target: null, isSameMacro: false };
}
