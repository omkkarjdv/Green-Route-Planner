import { useEffect, useRef, useState } from "react";
import { loadGoogleMapsApi } from "../utils/googleMapsLoader";
import { formatMetric, getPollutionColor } from "../utils/airQuality";

function buildRoutePopupNode(route, isRecommended, aqiStandardLabel) {
  const container = document.createElement("div");
  container.style.minWidth = "200px";
  container.style.fontFamily = "system-ui, Arial, sans-serif";
  container.style.color = "#1f2937";
  container.style.fontSize = "13px";
  container.style.lineHeight = "1.5";

  const title = document.createElement("strong");
  title.textContent = `🚗 Route ${route.route_id}${route.description ? ` · ${route.description}` : ""}`;
  container.appendChild(title);

  if (isRecommended) {
    const badge = document.createElement("div");
    badge.textContent = "⭐ RECOMMENDED GREEN ROUTE";
    badge.style.color = "#1b5e20";
    badge.style.fontWeight = "700";
    badge.style.margin = "4px 0 6px";
    container.appendChild(badge);
  }

  const rows = [
    ["Distance", formatMetric(route.distance_km, "km")],
    ["Travel Time", formatMetric(route.duration_minutes, "min")],
    [aqiStandardLabel || "AQI", formatMetric(route.average_aqi)],
    ["Pollution", route.pollution_category || "Unknown"],
    ["Green Score", formatMetric(route.green_route_score)],
  ];

  const list = document.createElement("div");
  list.style.marginTop = "6px";
  rows.forEach(([label, val]) => {
    const row = document.createElement("div");
    const key = document.createElement("strong");
    key.textContent = `${label}: `;
    row.appendChild(key);
    row.appendChild(document.createTextNode(val));
    list.appendChild(row);
  });
  container.appendChild(list);

  return container;
}

function buildMarkerPopupNode(titleText, bodyText) {
  const container = document.createElement("div");
  container.style.fontFamily = "system-ui, Arial, sans-serif";
  container.style.color = "#1f2937";
  container.style.fontSize = "13px";
  const title = document.createElement("strong");
  title.textContent = titleText;
  const body = document.createElement("div");
  body.textContent = bodyText;
  container.appendChild(title);
  container.appendChild(body);
  return container;
}

function GoogleMapView({ routeData, apiBase, showHeatmap }) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const overlaysRef = useRef([]);
  const infoWindowRef = useRef(null);
  const heatmapLayerRef = useRef(null);
  const [mapsReady, setMapsReady] = useState(false);
  const [mapError, setMapError] = useState("");

  useEffect(() => {
    let active = true;
    loadGoogleMapsApi()
      .then((maps) => {
        if (!active || !containerRef.current) return;
        const center = routeData?.source_coordinates
          ? {
              lat: routeData.source_coordinates[1],
              lng: routeData.source_coordinates[0],
            }
          : { lat: 19.9975, lng: 73.7898 };

        mapRef.current = new maps.Map(containerRef.current, {
          center,
          zoom: 11,
          mapTypeControl: true,
          streetViewControl: false,
          fullscreenControl: true,
        });
        infoWindowRef.current = new maps.InfoWindow();
        setMapsReady(true);
      })
      .catch((err) => {
        if (active) setMapError(err.message || "Unable to load Google Maps.");
      });

    return () => {
      active = false;
      overlaysRef.current.forEach((overlay) => overlay.setMap(null));
      overlaysRef.current = [];
      infoWindowRef.current?.close();
    };
    // Initialize the Google Map instance once on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!mapsReady || !mapRef.current || !routeData?.routes?.length) return;
    const maps = window.google.maps;
    const map = mapRef.current;

    overlaysRef.current.forEach((overlay) => overlay.setMap(null));
    overlaysRef.current = [];
    infoWindowRef.current?.close();

    const bounds = new maps.LatLngBounds();

    const orderedRoutes = [
      ...routeData.routes.filter(
        (r) => r.route_id !== routeData.recommended_route_id
      ),
      ...routeData.routes.filter(
        (r) => r.route_id === routeData.recommended_route_id
      ),
    ];

    orderedRoutes.forEach((route) => {
      const path = (route.geometry?.coordinates || []).map(([lng, lat]) => {
        const pt = { lat, lng };
        bounds.extend(pt);
        return pt;
      });
      if (!path.length) return;

      const isRecommended = route.route_id === routeData.recommended_route_id;
      const polyline = new maps.Polyline({
        path,
        map,
        strokeColor: isRecommended
          ? "#1b5e20"
          : getPollutionColor(route.average_aqi, routeData.aqi_standard),
        strokeWeight: isRecommended ? 9 : 5,
        strokeOpacity: isRecommended ? 0.98 : 0.72,
        zIndex: isRecommended ? 10 : 5,
      });

      polyline.addListener("click", (event) => {
        infoWindowRef.current.setContent(
          buildRoutePopupNode(route, isRecommended, routeData.aqi_standard_label)
        );
        infoWindowRef.current.setPosition(event.latLng);
        infoWindowRef.current.open(map);
      });

      overlaysRef.current.push(polyline);
    });

    const markers = [
      {
        coords: routeData.source_coordinates,
        color: "#1d4ed8",
        title: "Source",
        label: routeData.source,
      },
      {
        coords: routeData.destination_coordinates,
        color: "#dc2626",
        title: "Destination",
        label: routeData.destination,
      },
    ];

    markers.forEach(({ coords, color, title, label }) => {
      if (!coords) return;
      const position = { lat: coords[1], lng: coords[0] };
      bounds.extend(position);
      const marker = new maps.Marker({
        position,
        map,
        title,
        icon: {
          path: maps.SymbolPath.CIRCLE,
          scale: 9,
          fillColor: color,
          fillOpacity: 1,
          strokeColor: "#ffffff",
          strokeWeight: 2,
        },
        zIndex: 20,
      });
      marker.addListener("click", () => {
        infoWindowRef.current.setContent(buildMarkerPopupNode(title, label));
        infoWindowRef.current.open(map, marker);
      });
      overlaysRef.current.push(marker);
    });

    if (!bounds.isEmpty()) {
      map.fitBounds(bounds, { top: 48, right: 48, bottom: 48, left: 48 });
    }
  }, [mapsReady, routeData]);

  useEffect(() => {
    if (!mapsReady || !mapRef.current) return;
    const map = mapRef.current;
    const maps = window.google.maps;

    if (showHeatmap) {
      if (!heatmapLayerRef.current) {
        heatmapLayerRef.current = new maps.ImageMapType({
          getTileUrl: (coord, zoom) => {
            if (zoom < 0 || zoom > 16) return null;
            return `${apiBase}/api/air-quality-tiles/UAQI_RED_GREEN/${zoom}/${coord.x}/${coord.y}`;
          },
          tileSize: new maps.Size(256, 256),
          maxZoom: 16,
          minZoom: 0,
          opacity: 0.45,
          name: "Air Quality Heatmap",
        });
      }
      map.overlayMapTypes.clear();
      map.overlayMapTypes.push(heatmapLayerRef.current);
    } else {
      map.overlayMapTypes.clear();
    }
  }, [mapsReady, showHeatmap, apiBase]);

  if (mapError) {
    return (
      <div className="map-fallback-error">
        <strong>Google Maps could not be loaded.</strong>
        <p>{mapError}</p>
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      style={{ height: "600px", width: "100%" }}
      aria-label="Route map"
    />
  );
}

export default GoogleMapView;
