import { geoGraticule, geoNaturalEarth1, geoPath } from 'd3-geo';
import { feature } from 'topojson-client';
import type { GeometryCollection, Topology } from 'topojson-specification';
import worldData from 'world-atlas/countries-110m.json';

export const MAP_WIDTH = 820;
export const MAP_HEIGHT = 320;

export interface MapTransform {
  scale: number;
  x: number;
  y: number;
}

export const DEFAULT_MAP_TRANSFORM: MapTransform = { scale: 1, x: 0, y: 0 };

export const STATIC_WORLD_GEO = (() => {
  const topo = worldData as unknown as Topology<{
    countries: GeometryCollection;
  }>;
  const fc = feature(topo, topo.objects.countries);
  const projection = geoNaturalEarth1().fitExtent(
    [
      [20, 14],
      [MAP_WIDTH - 20, MAP_HEIGHT - 14],
    ],
    fc
  );
  const pathGen = geoPath(projection);
  const graticuleD = pathGen(geoGraticule().step([30, 30])()) ?? '';
  const countryPaths = fc.features
    .map((feat, idx) => ({
      key: String(feat.id ?? idx),
      d: pathGen(feat) ?? '',
    }))
    .filter((item) => item.d.length > 0);
  return { projection, graticuleD, countryPaths };
})();

export function haversineKm(
  lat1: number,
  lon1: number,
  lat2: number,
  lon2: number
): number {
  const R = 6371;
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0, 1 - a)));
  return R * c;
}
