let mapsLoaderPromise = null;

export const GOOGLE_MAPS_API_KEY = (
  import.meta.env.VITE_GOOGLE_MAPS_API_KEY || ""
).trim();

const CALLBACK_NAME = "__greenRouteGoogleMapsInit";

export function loadGoogleMapsApi() {
  if (!GOOGLE_MAPS_API_KEY) {
    return Promise.reject(
      new Error(
        "VITE_GOOGLE_MAPS_API_KEY is not configured in frontend/.env. See README.md for setup steps."
      )
    );
  }

  if (window.google?.maps?.importLibrary) {
    return window.google.maps.importLibrary("maps").then(() => window.google.maps);
  }

  if (mapsLoaderPromise) {
    return mapsLoaderPromise;
  }

  mapsLoaderPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector("script[data-google-maps-loader]");
    if (existing) {
      existing.addEventListener("load", () => resolve(window.google.maps), {
        once: true,
      });
      existing.addEventListener(
        "error",
        () => reject(new Error("Failed to load Google Maps JavaScript API.")),
        { once: true }
      );
      return;
    }

    window[CALLBACK_NAME] = () => {
      delete window[CALLBACK_NAME];
      if (window.google?.maps?.importLibrary) {
        window.google.maps
          .importLibrary("maps")
          .then(() => resolve(window.google.maps))
          .catch(reject);
      } else if (window.google?.maps) {
        resolve(window.google.maps);
      } else {
        mapsLoaderPromise = null;
        reject(new Error("Google Maps JavaScript API initialized without maps object."));
      }
    };

    const script = document.createElement("script");
    const params = new URLSearchParams({
      key: GOOGLE_MAPS_API_KEY,
      v: "weekly",
      loading: "async",
      callback: CALLBACK_NAME,
    });
    script.src = `https://maps.googleapis.com/maps/api/js?${params.toString()}`;
    script.async = true;
    script.defer = true;
    script.dataset.googleMapsLoader = "true";
    script.onerror = () => {
      delete window[CALLBACK_NAME];
      mapsLoaderPromise = null;
      reject(
        new Error(
          "Failed to load Google Maps JavaScript API. Check your API key and HTTP referrer restrictions."
        )
      );
    };
    document.head.appendChild(script);
  });

  return mapsLoaderPromise;
}
