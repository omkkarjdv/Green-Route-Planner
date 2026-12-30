export function getPollutionColor(aqi, standard = "ind_cpcb") {
  if (aqi === null || aqi === undefined) {
    return "#808080";
  }

  if (standard === "uaqi") {
    // Google Universal AQI (0-100, higher is better)
    if (aqi >= 80) return "#2e7d32";
    if (aqi >= 60) return "#66bb6a";
    if (aqi >= 40) return "#f9a825";
    if (aqi >= 20) return "#ef6c00";
    return "#e53935";
  }

  // India CPCB NAQI (0-500+, lower is better)
  if (aqi <= 50) return "#2e7d32";
  if (aqi <= 100) return "#66bb6a";
  if (aqi <= 200) return "#f9a825";
  if (aqi <= 300) return "#ef6c00";
  if (aqi <= 400) return "#e53935";
  return "#8e0000";
}

export function getPollutionEmoji(category) {
  switch (category) {
    case "Excellent":
    case "Good":
    case "Satisfactory":
      return "🟢";
    case "Moderate":
      return "🟡";
    case "Poor":
    case "Low":
      return "🟠";
    case "Very Poor":
    case "Severe":
      return "🔴";
    default:
      return "⚪";
  }
}

export function getScoreDescription(score, scoringMode = "relative") {
  if (score === null || score === undefined) {
    return "Score unavailable";
  }

  const suffix =
    scoringMode === "absolute_single_route" ? " (air quality only)" : "";

  if (score <= 20) return `Excellent overall route${suffix}`;
  if (score <= 40) return `Very good overall route${suffix}`;
  if (score <= 60) return `Good overall route${suffix}`;
  if (score <= 80) return `Average overall route${suffix}`;
  return `Less suitable overall route${suffix}`;
}

export function formatMetric(value, unit = "") {
  if (value === null || value === undefined) {
    return "N/A";
  }
  return unit ? `${value} ${unit}` : `${value}`;
}
