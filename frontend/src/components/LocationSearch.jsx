import { useEffect, useRef, useState } from "react";
import axios from "axios";

function createSessionToken() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function LocationSearch({
  label,
  value,
  selected,
  apiBase,
  disabled,
  onChange,
  onSelect,
  onPick,
}) {
  const [results, setResults] = useState([]);
  const [status, setStatus] = useState("");
  const [resolving, setResolving] = useState(false);
  const sessionTokenRef = useRef(createSessionToken());
  const query = value.trim();

  useEffect(() => {
    if (selected || disabled || query.length < 3) return undefined;

    const controller = new AbortController();
    let active = true;

    const timer = setTimeout(async () => {
      if (!active) return;
      setStatus("Searching locations...");
      try {
        const { data } = await axios.get(`${apiBase}/api/locations`, {
          params: {
            q: query,
            session_token: sessionTokenRef.current,
          },
          signal: controller.signal,
          timeout: 15000,
        });
        if (!active) return;
        const items = data.results || [];
        setResults(items);
        setStatus(
          items.length
            ? "Select the correct location below."
            : "No matches. Try a nearby landmark or choose on map."
        );
      } catch (err) {
        if (!active || axios.isCancel(err)) return;
        setResults([]);
        setStatus(
          err.response?.data?.error ||
            "Search unavailable. Enter coordinates or choose on map."
        );
      }
    }, 400);

    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [apiBase, query, selected, disabled]);

  async function handleSelectSuggestion(item) {
    if (item.coordinates) {
      onSelect(item);
      setResults([]);
      setStatus("");
      sessionTokenRef.current = createSessionToken();
      return;
    }

    setResolving(true);
    setStatus("Loading location coordinates...");
    try {
      const { data } = await axios.get(
        `${apiBase}/api/places/${encodeURIComponent(item.place_id)}`,
        {
          params: { session_token: sessionTokenRef.current },
          timeout: 15000,
        }
      );
      setResults([]);
      setStatus("");
      sessionTokenRef.current = createSessionToken();
      onSelect({
        label: item.label || data.label,
        coordinates: data.coordinates,
        provider: data.provider || "Google Places",
      });
    } catch (err) {
      setStatus(
        err.response?.data?.error ||
          "Could not load coordinates for this place. Try another match."
      );
    } finally {
      setResolving(false);
    }
  }

  function handleInputChange(nextValue) {
    setResults([]);
    setStatus("");
    if (!nextValue.trim()) {
      sessionTokenRef.current = createSessionToken();
    }
    onChange(nextValue);
  }

  function handleUseCoordinates() {
    const parts = value.split(",").map((v) => v.trim());
    const [lat, lng] = parts.map(Number);
    if (
      parts.length !== 2 ||
      parts.some((v) => !v) ||
      !Number.isFinite(lat) ||
      !Number.isFinite(lng) ||
      Math.abs(lat) > 90 ||
      Math.abs(lng) > 180
    ) {
      setStatus(
        "Enter coordinates as latitude, longitude (e.g. 19.9975, 73.7898)."
      );
      return;
    }
    setResults([]);
    setStatus("");
    onSelect({
      label: `${lat.toFixed(6)}, ${lng.toFixed(6)}`,
      coordinates: [lng, lat],
      provider: "Coordinates",
    });
  }

  const busy = disabled || resolving;

  return (
    <div className="input-group">
      <label htmlFor={`location-${label}`}>{label}</label>
      <input
        id={`location-${label}`}
        type="text"
        value={value}
        disabled={busy}
        autoComplete="off"
        placeholder={`Search ${label.toLowerCase()} or enter lat, lng`}
        onChange={(e) => handleInputChange(e.target.value)}
      />

      {selected ? (
        <small className="status-confirmed">
          ✓ Confirmed: {selected.coordinates[1].toFixed(5)},{" "}
          {selected.coordinates[0].toFixed(5)}
        </small>
      ) : (
        <small role="status" className="status-text">
          {status || "Type at least 3 characters, then select a match."}
        </small>
      )}

      {!selected && results.length > 0 && (
        <div className="suggestions-list">
          {results.map((item) => (
            <button
              type="button"
              key={item.place_id || item.label}
              disabled={busy}
              className="suggestion-item"
              onClick={() => handleSelectSuggestion(item)}
            >
              <span>{item.main_text || item.label}</span>
              {item.secondary_text && (
                <small>{item.secondary_text}</small>
              )}
            </button>
          ))}
          <div className="places-attribution">Powered by Google</div>
        </div>
      )}

      <div className="location-actions">
        <button
          type="button"
          className="btn-secondary btn-small"
          disabled={busy}
          onClick={onPick}
        >
          Choose on map
        </button>
        <button
          type="button"
          className="btn-secondary btn-small"
          disabled={busy}
          onClick={handleUseCoordinates}
        >
          Use coordinates
        </button>
      </div>
    </div>
  );
}

export default LocationSearch;
