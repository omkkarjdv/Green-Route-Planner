import { useState } from "react";
import axios from "axios";
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  Tooltip,
  Legend,
} from "chart.js";
import { Bar } from "react-chartjs-2";

import LocationSearch from "./components/LocationSearch";
import GoogleMapView from "./components/GoogleMapView";
import GoogleMapPicker from "./components/GoogleMapPicker";
import {
  formatMetric,
  getPollutionColor,
  getPollutionEmoji,
  getScoreDescription,
} from "./utils/airQuality";
import "./App.css";

ChartJS.register(CategoryScale, LinearScale, BarElement, Tooltip, Legend);

const API_BASE = (
  import.meta.env.VITE_API_BASE || "http://127.0.0.1:5000"
).replace(/\/$/, "");

function App() {
  const [source, setSource] = useState("");
  const [destination, setDestination] = useState("");
  const [sourceSelection, setSourceSelection] = useState(null);
  const [destinationSelection, setDestinationSelection] = useState(null);
  const [picking, setPicking] = useState(null);
  const [routeData, setRouteData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [showHeatmap, setShowHeatmap] = useState(false);

  function selectLocation(field, item) {
    if (field === "source") {
      setSource(item.label);
      setSourceSelection(item);
    } else {
      setDestination(item.label);
      setDestinationSelection(item);
    }
    setRouteData(null);
    setError("");
  }

  const findRoute = async () => {
    if (!sourceSelection || !destinationSelection || picking) {
      setError(
        "Please confirm both locations using suggestions, coordinates, or map pins."
      );
      return;
    }

    setLoading(true);
    setError("");
    setRouteData(null);

    try {
      const response = await axios.post(`${API_BASE}/api/find-route`, {
        source,
        destination,
        source_coordinates: sourceSelection.coordinates,
        destination_coordinates: destinationSelection.coordinates,
      });
      setRouteData(response.data);
    } catch (err) {
      setError(
        err.response?.data?.error ||
          "Unable to find route. Check that the backend is running and API keys are configured."
      );
    } finally {
      setLoading(false);
    }
  };

  const aqiStandard = routeData?.aqi_standard || "ind_cpcb";
  const aqiLabel = routeData?.aqi_standard_label || "AQI";
  const isSingleRoute = routeData?.scoring_mode === "absolute_single_route";

  const chartData = routeData
    ? {
        labels: routeData.routes.map((route) => `Route ${route.route_id}`),
        datasets: [
          {
            label: aqiLabel,
            data: routeData.routes.map((route) => route.average_aqi),
            backgroundColor: routeData.routes.map((route) =>
              getPollutionColor(route.average_aqi, aqiStandard)
            ),
            borderWidth: 1,
          },
          {
            label: "Green Route Score (lower is better)",
            data: routeData.routes.map((route) => route.green_route_score),
            backgroundColor: "#607d8b",
            borderWidth: 1,
          },
        ],
      }
    : null;

  const chartOptions = {
    responsive: true,
    plugins: {
      legend: { display: true },
      tooltip: {
        callbacks: {
          label: (context) => `${context.dataset.label}: ${context.raw ?? "N/A"}`,
        },
      },
    },
    scales: {
      y: {
        beginAtZero: true,
        title: { display: true, text: "Value" },
      },
    },
  };

  const pickerInitialCoordinates =
    (picking === "source" ? sourceSelection : destinationSelection)
      ?.coordinates ||
    sourceSelection?.coordinates ||
    destinationSelection?.coordinates ||
    null;

  return (
    <div className="app">
      <header className="header">
        <h1>🌱 Green Route Planner</h1>
        <p>Air Quality-Aware Route Planning powered by Google Maps Platform</p>
      </header>

      <div className="search-box">
        <LocationSearch
          label="Source"
          value={source}
          selected={sourceSelection}
          apiBase={API_BASE}
          disabled={loading}
          onChange={(v) => {
            setSource(v);
            setSourceSelection(null);
            setRouteData(null);
          }}
          onSelect={(item) => selectLocation("source", item)}
          onPick={() => setPicking("source")}
        />

        <LocationSearch
          label="Destination"
          value={destination}
          selected={destinationSelection}
          apiBase={API_BASE}
          disabled={loading}
          onChange={(v) => {
            setDestination(v);
            setDestinationSelection(null);
            setRouteData(null);
          }}
          onSelect={(item) => selectLocation("destination", item)}
          onPick={() => setPicking("destination")}
        />

        <button
          type="button"
          className="btn-primary find-route-btn"
          onClick={findRoute}
          disabled={
            loading || Boolean(picking) || !sourceSelection || !destinationSelection
          }
        >
          {loading ? "Finding Routes..." : "Find Route"}
        </button>
      </div>

      {picking && (
        <GoogleMapPicker
          key={picking}
          field={picking}
          initialCoordinates={pickerInitialCoordinates}
          onConfirm={(coords) => {
            selectLocation(picking, {
              label: `Map pin (${coords[1].toFixed(6)}, ${coords[0].toFixed(6)})`,
              coordinates: coords,
              provider: "Map Pin",
            });
            setPicking(null);
          }}
          onCancel={() => setPicking(null)}
        />
      )}

      {error && <div className="error">{error}</div>}

      {routeData?.air_quality_warning && (
        <div className="warning-banner" role="alert">
          ⚠️ {routeData.air_quality_warning}
        </div>
      )}

      {routeData && routeData.routes?.length > 0 && (
        <>
          {routeData.recommended_route_id != null && (
            <div className="recommended">
              <div className="recommended-icon">🌱</div>
              <div>
                <h2>
                  {isSingleRoute
                    ? "Route Air Quality Summary"
                    : "Recommended Green Route"}
                </h2>
                <p>
                  {isSingleRoute ? (
                    <>
                      Google Routes returned a single driving route. Score is
                      based solely on absolute air quality ({aqiLabel}).
                    </>
                  ) : (
                    <>
                      <strong>Route {routeData.recommended_route_id}</strong>{" "}
                      has the best overall Green Route Score.
                    </>
                  )}
                </p>
                <p className="recommendation-reason">
                  {isSingleRoute ? (
                    <>
                      Scale: <strong>{aqiLabel}</strong>
                      {routeData.aqi_higher_is_better
                        ? " (higher = cleaner)"
                        : " (lower = cleaner)"}
                      .
                    </>
                  ) : (
                    <>
                      Balances <strong>50% air quality</strong>,{" "}
                      <strong>30% travel time</strong> (traffic-aware) and{" "}
                      <strong>20% distance</strong>.
                    </>
                  )}
                </p>
              </div>
            </div>
          )}

          <section className="routes-section">
            <h2>
              Available Routes ({routeData.route_count})
            </h2>
            <div className="route-grid">
              {routeData.routes.map((route) => {
                const isRecommended =
                  route.route_id === routeData.recommended_route_id &&
                  !isSingleRoute;

                return (
                  <div
                    className={`route-card ${
                      isRecommended ? "recommended-card" : ""
                    }`}
                    key={route.route_id}
                  >
                    <div className="route-card-header">
                      <div>
                        <h3>🚗 Route {route.route_id}</h3>
                        {route.description && (
                          <small className="route-subtitle">
                            via {route.description}
                          </small>
                        )}
                      </div>
                      {isRecommended && (
                        <span className="recommended-badge">⭐ Recommended</span>
                      )}
                    </div>

                    <div className="route-details">
                      <p>
                        <strong>Distance:</strong>{" "}
                        {formatMetric(route.distance_km, "km")}
                      </p>
                      <p>
                        <strong>Travel Time (traffic):</strong>{" "}
                        {formatMetric(route.duration_minutes, "min")}
                      </p>
                      <p>
                        <strong>{aqiLabel}:</strong>{" "}
                        {formatMetric(route.average_aqi)}
                      </p>
                      <p>
                        <strong>PM2.5:</strong>{" "}
                        {formatMetric(route.average_pm2_5, "µg/m³")}
                      </p>
                      <p>
                        <strong>PM10:</strong>{" "}
                        {formatMetric(route.average_pm10, "µg/m³")}
                      </p>
                      {route.dominant_pollutant && (
                        <p>
                          <strong>Dominant Pollutant:</strong>{" "}
                          {route.dominant_pollutant.toUpperCase()}
                        </p>
                      )}

                      <div className="pollution-level">
                        <span>{getPollutionEmoji(route.pollution_category)}</span>
                        <strong>{route.pollution_category}</strong>
                      </div>

                      <div className="green-score-box">
                        <div className="green-score-title">
                          🌱 Green Route Score
                        </div>
                        <div className="green-score">
                          {formatMetric(route.green_route_score)}
                        </div>
                        <div className="score-description">
                          {getScoreDescription(
                            route.green_route_score,
                            routeData.scoring_mode
                          )}
                        </div>
                        <div className="score-components">
                          <div>
                            <span>Air Quality</span>
                            <strong>{formatMetric(route.aqi_component)}</strong>
                          </div>
                          <div>
                            <span>Travel Time</span>
                            <strong>{formatMetric(route.time_component)}</strong>
                          </div>
                          <div>
                            <span>Distance</span>
                            <strong>
                              {formatMetric(route.distance_component)}
                            </strong>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          <section className="scoring-info">
            <h2>🧮 How Green Route Score Works</h2>
            <p>
              {isSingleRoute
                ? "Because only one route was returned, the score reflects absolute air quality burden (0 = cleanest, 100 = most polluted)."
                : "Each route is evaluated using three normalized factors (lower Green Route Score = better route):"}
            </p>
            <div className="weight-grid">
              <div>
                <span>🌫️</span>
                <strong>Air Quality ({aqiLabel})</strong>
                <b>50%</b>
              </div>
              <div>
                <span>⏱️</span>
                <strong>Travel Time (traffic)</strong>
                <b>30%</b>
              </div>
              <div>
                <span>📏</span>
                <strong>Distance</strong>
                <b>20%</b>
              </div>
            </div>
            <p className="score-note">
              <strong>
                Air Quality lookups used: {routeData.unique_aq_queries} unique
                points
                {routeData.failed_aq_queries > 0
                  ? ` (${routeData.failed_aq_queries} failed)`
                  : ""}
              </strong>
            </p>
          </section>

          <section className="chart-section">
            <h2>📊 Route Comparison</h2>
            <p className="chart-description">
              Compare {aqiLabel} and overall Green Route Score.
            </p>
            <div className="chart-container">
              <Bar data={chartData} options={chartOptions} />
            </div>
          </section>

          <section className="map-section">
            <div className="map-header-row">
              <div>
                <h2>🗺️ Route Map</h2>
                <p className="map-description">
                  Route colors represent air quality. The thick dark-green route
                  is the recommended Green Route.
                </p>
              </div>
              <label className="heatmap-toggle">
                <input
                  type="checkbox"
                  checked={showHeatmap}
                  onChange={(e) => setShowHeatmap(e.target.checked)}
                />
                Show Air Quality Heatmap
              </label>
            </div>

            <div className="map-container">
              <GoogleMapView
                routeData={routeData}
                apiBase={API_BASE}
                showHeatmap={showHeatmap}
              />
            </div>

            <div className="map-legend">
              <div className="map-legend-title">🗺️ Map Legend</div>
              <div className="map-legend-item">
                <span className="legend-line recommended-line" />
                <span>Recommended Green Route</span>
              </div>
              <div className="map-legend-item">
                <span className="legend-dot green-dot" />
                <span>Good / Satisfactory</span>
              </div>
              <div className="map-legend-item">
                <span className="legend-dot yellow-dot" />
                <span>Moderate</span>
              </div>
              <div className="map-legend-item">
                <span className="legend-dot orange-dot" />
                <span>Poor</span>
              </div>
              <div className="map-legend-item">
                <span className="legend-dot red-dot" />
                <span>Very Poor / Severe</span>
              </div>
            </div>
          </section>

          <footer className="data-source">
            Routing: {routeData.routing_source} · Air quality:{" "}
            {routeData.air_quality_source} ({aqiLabel}) · Search: Google Places
            API
          </footer>
        </>
      )}
    </div>
  );
}

export default App;
