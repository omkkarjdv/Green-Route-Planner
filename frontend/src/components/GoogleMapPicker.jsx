import { useEffect, useRef, useState } from "react";
import { loadGoogleMapsApi } from "../utils/googleMapsLoader";

function GoogleMapPicker({ field, initialCoordinates, onConfirm, onCancel }) {
  const containerRef = useRef(null);
  const markerRef = useRef(null);
  const [draftPin, setDraftPin] = useState(null);
  const [mapError, setMapError] = useState("");

  useEffect(() => {
    let active = true;
    let map;
    let clickListener;

    loadGoogleMapsApi()
      .then((maps) => {
        if (!active || !containerRef.current) return;
        const center = initialCoordinates
          ? { lat: initialCoordinates[1], lng: initialCoordinates[0] }
          : { lat: 19.9975, lng: 73.7898 };

        map = new maps.Map(containerRef.current, {
          center,
          zoom: 12,
          streetViewControl: false,
          mapTypeControl: true,
        });

        clickListener = map.addListener("click", (event) => {
          const lat = event.latLng.lat();
          const lng = event.latLng.lng();
          setDraftPin([lng, lat]);

          if (markerRef.current) {
            markerRef.current.setPosition({ lat, lng });
          } else {
            markerRef.current = new maps.Marker({
              position: { lat, lng },
              map,
              icon: {
                path: maps.SymbolPath.CIRCLE,
                scale: 9,
                fillColor: "#166534",
                fillOpacity: 0.9,
                strokeColor: "#ffffff",
                strokeWeight: 2,
              },
            });
          }
        });
      })
      .catch((err) => {
        if (active) setMapError(err.message || "Unable to load Google Maps.");
      });

    return () => {
      active = false;
      clickListener?.remove();
      markerRef.current?.setMap(null);
      markerRef.current = null;
    };
  }, [initialCoordinates]);

  return (
    <section className="map-section picker-section">
      <h2>Choose {field} on map</h2>
      <p className="map-description">
        Zoom to the exact location and click on an accessible road. Confirm the pin below.
      </p>

      {mapError ? (
        <div className="map-fallback-error">
          <strong>Google Maps could not be loaded.</strong>
          <p>{mapError}</p>
        </div>
      ) : (
        <div className="map-container picker-map-container">
          <div ref={containerRef} style={{ height: "420px", width: "100%" }} />
        </div>
      )}

      <p className="picker-coords">
        {draftPin
          ? `Selected: ${draftPin[1].toFixed(6)}, ${draftPin[0].toFixed(6)}`
          : "Click the map to place your pin."}
      </p>

      <div className="picker-actions">
        <button
          type="button"
          className="btn-primary"
          disabled={!draftPin}
          onClick={() => onConfirm(draftPin)}
        >
          Confirm location
        </button>
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </section>
  );
}

export default GoogleMapPicker;
