/**
 * RideCompare Frontend Controller (Milestone 4: Mathematical Fare Engine)
 * Handles responsive navigation, API health checks, debounced server-side location
 * autocomplete/details (Places API New / Nominatim), route calculation via
 * POST /api/routes (Routes API / OSRM), Google Maps JS API & Leaflet map rendering,
 * interactive alternative route selection, and backend fare comparison via POST /api/compare.
 */

(function () {
  "use strict";

  const sidebar = document.getElementById("app-sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const openBtn = document.getElementById("sidebar-open-btn");
  const closeBtn = document.getElementById("sidebar-close-btn");

  const healthBtn = document.getElementById("health-check-btn");
  const healthDot = document.getElementById("health-dot");
  const healthLabel = document.getElementById("health-label");

  const compareForm = document.getElementById("compare-form");
  const pickupInput = document.getElementById("pickup-input");
  const destinationInput = document.getElementById("destination-input");
  const swapBtn = document.getElementById("swap-locations-btn");
  const compareSubmitBtn = document.getElementById("compare-submit-btn");
  const compareSubmitLabel = document.getElementById("compare-submit-label");
  const formFeedback = document.getElementById("form-feedback");

  const demandRangeInput = document.getElementById("demand-multiplier-range");
  const demandNumberInput = document.getElementById("demand-multiplier-input");
  const demandBadge = document.getElementById("demand-multiplier-badge");

  const distanceValueEl = document.getElementById("route-distance-value");
  const durationValueEl = document.getElementById("route-duration-value");
  const alternativesBar = document.getElementById("route-alternatives-bar");
  const alternativesList = document.getElementById("route-alternatives-list");

  const fareFeedback = document.getElementById("fare-feedback");
  const fareResultsSubtitle = document.getElementById("fare-results-subtitle");
  const providerCardsGrid = document.getElementById("provider-cards-grid");
  const allCombinationsSection = document.getElementById("all-combinations-section");
  const allCombinationsTbody = document.getElementById("all-combinations-tbody");
  const combinationsMeta = document.getElementById("combinations-meta");

  const recCheapestCard = document.getElementById("rec-cheapest-card");
  const recCheapestBadge = document.getElementById("rec-cheapest-badge");
  const recCheapestTitle = document.getElementById("rec-cheapest-title");
  const recCheapestMeta = document.getElementById("rec-cheapest-meta");
  const recCheapestReason = document.getElementById("rec-cheapest-reason");

  const recFastestCard = document.getElementById("rec-fastest-card");
  const recFastestBadge = document.getElementById("rec-fastest-badge");
  const recFastestTitle = document.getElementById("rec-fastest-title");
  const recFastestMeta = document.getElementById("rec-fastest-meta");
  const recFastestReason = document.getElementById("rec-fastest-reason");

  const recBestCard = document.getElementById("rec-best-card");
  const recBestBadge = document.getElementById("rec-best-badge");
  const recBestTitle = document.getElementById("rec-best-title");
  const recBestMeta = document.getElementById("rec-best-meta");
  const recBestReason = document.getElementById("rec-best-reason");

  const simTrafficSelect = document.getElementById("sim-traffic-select");
  const simWeatherSelect = document.getElementById("sim-weather-select");
  const simDemandReadout = document.getElementById("sim-demand-readout");
  const simStatusBanner = document.getElementById("sim-status-banner");
  const simRunBtn = document.getElementById("sim-run-btn");
  const simRunLabel = document.getElementById("sim-run-label");
  const simResetBtn = document.getElementById("sim-reset-btn");

  const simResultsPanel = document.getElementById("simulator-results-panel");
  const simResultsSubtitle = document.getElementById("sim-results-subtitle");
  const simResultsBadge = document.getElementById("sim-results-badge");
  const simFeedback = document.getElementById("sim-feedback");
  const simResultsBody = document.getElementById("sim-results-body");
  const simBaselineDuration = document.getElementById("sim-baseline-duration");
  const simSimulatedDuration = document.getElementById("sim-simulated-duration");
  const simDurationMultipliersMeta = document.getElementById("sim-duration-multipliers-meta");
  const simAdditionalDelay = document.getElementById("sim-additional-delay");
  const simDelayPercent = document.getElementById("sim-delay-percent");
  const simImpactSummary = document.getElementById("sim-impact-summary");
  const simFareComparisonTbody = document.getElementById("sim-fare-comparison-tbody");
  const simRecCheapestBase = document.getElementById("sim-rec-cheapest-base");
  const simRecCheapestSim = document.getElementById("sim-rec-cheapest-sim");
  const simRecFastestBase = document.getElementById("sim-rec-fastest-base");
  const simRecFastestSim = document.getElementById("sim-rec-fastest-sim");
  const simRecBestBase = document.getElementById("sim-rec-best-base");
  const simRecBestSim = document.getElementById("sim-rec-best-sim");

  const mapEmptyOverlay = document.getElementById("map-empty-overlay");
  const mapLoadingOverlay = document.getElementById("map-loading-overlay");
  const mapErrorOverlay = document.getElementById("map-error-overlay");
  const mapErrorText = document.getElementById("map-error-text");

  // Milestone 8: Save Journey, History & Analytics DOM refs (null-guarded for page isolation)
  const saveJourneyBtn = document.getElementById("save-journey-btn");
  const saveJourneyLabel = document.getElementById("save-journey-label");
  const saveJourneyFeedback = document.getElementById("save-journey-feedback");

  const historyList = document.getElementById("history-list");
  const historyCountBadge = document.getElementById("history-count-badge");
  const historyRefreshBtn = document.getElementById("history-refresh-btn");
  const historySearchInput = document.getElementById("history-search-input");
  const historyVehicleFilter = document.getElementById("history-vehicle-filter");
  const historyFeedback = document.getElementById("history-feedback");
  const historyLoading = document.getElementById("history-loading");
  const historyEmptyState = document.getElementById("history-empty-state");
  const historyDetailPanel = document.getElementById("history-detail-panel");
  const historyDetailSubtitle = document.getElementById("history-detail-subtitle");
  const historyDetailCloseBtn = document.getElementById("history-detail-close-btn");
  const historyDetailBody = document.getElementById("history-detail-body");

  const analyticsPanel = document.getElementById("analytics-dashboard-panel");
  const analyticsRefreshBtn = document.getElementById("analytics-refresh-btn");
  const analyticsFeedback = document.getElementById("analytics-feedback");
  const analyticsLoading = document.getElementById("analytics-loading");
  const kpiTotalJourneys = document.getElementById("kpi-total-journeys");
  const kpiScenariosMeta = document.getElementById("kpi-scenarios-meta");
  const kpiAvgDistance = document.getElementById("kpi-avg-distance");
  const kpiAvgDuration = document.getElementById("kpi-avg-duration");
  const kpiAvgSavings = document.getElementById("kpi-avg-savings");
  const kpiTotalSavings = document.getElementById("kpi-total-savings");
  const kpiTopVehicle = document.getElementById("kpi-top-vehicle");
  const analyticsEmptyState = document.getElementById("analytics-empty-state");
  const analyticsChartsGrid = document.getElementById("analytics-charts-grid");
  const providerAveragesChartCanvas = document.getElementById("provider-averages-chart");
  const providerCategoryStatus = document.getElementById("provider-category-status");
  const vehicleDistributionChartCanvas = document.getElementById("vehicle-distribution-chart");
  const journeyTrendsChartCanvas = document.getElementById("journey-trends-chart");
  const trendsSingleDateNote = document.getElementById("trends-single-date-note");

  const demoGlobalBanner = document.getElementById("demo-mode-global-banner");
  const tripPlannerSubtitle = document.getElementById("trip-planner-subtitle");
  const tripModeBadge = document.getElementById("trip-mode-badge");
  const routeMapSubtitle = document.getElementById("route-map-subtitle");
  const modeLiveBtn = document.getElementById("mode-live-btn");
  const modeDemoBtn = document.getElementById("mode-demo-btn");
  const liveLocationGroup = document.getElementById("live-location-group");
  const demoCorridorPanel = document.getElementById("demo-corridor-panel");
  const demoJourneySelect = document.getElementById("demo-journey-select");
  const demoJourneyHint = document.getElementById("demo-journey-hint");
  const demoFallbackOffer = document.getElementById("demo-fallback-offer");
  const demoFallbackOfferText = document.getElementById("demo-fallback-offer-text");
  const demoFallbackSwitchBtn = document.getElementById("demo-fallback-switch-btn");
  const offlineRouteMapEl = document.getElementById("offline-route-map");

  const aiInsightsPanel = document.getElementById("ai-insights-panel");
  const aiInsightsBadge = document.getElementById("ai-insights-badge");
  const aiInsightsRefreshBtn = document.getElementById("ai-insights-refresh-btn");
  const aiInsightsBtnLabel = document.getElementById("ai-insights-btn-label");
  const aiInsightsStatus = document.getElementById("ai-insights-status");
  const aiInsightsLoading = document.getElementById("ai-insights-loading");
  const aiInsightsPlaceholder = document.getElementById("ai-insights-placeholder");
  const aiInsightsBody = document.getElementById("ai-insights-body");
  const aiInsightSummary = document.getElementById("ai-insight-summary");
  const aiInsightCheapest = document.getElementById("ai-insight-cheapest");
  const aiInsightFastest = document.getElementById("ai-insight-fastest");
  const aiInsightBest = document.getElementById("ai-insight-best");
  const aiInsightSimulation = document.getElementById("ai-insight-simulation");
  const aiInsightTakeaway = document.getElementById("ai-insight-takeaway");
  const aiInsightDisclaimer = document.getElementById("ai-insight-disclaimer");

  const aiConfig = window.RIDECOMPARE_AI_CONFIG || {
    configured: false,
  };

  const mapConfig = window.RIDECOMPARE_MAP_CONFIG || {
    provider: "leaflet",
    demoModeAvailable: false,
    demoModeDefaultActive: false,
  };

  const AUTOCOMPLETE_DEBOUNCE_MS = 380;
  const MIN_AUTOCOMPLETE_CHARS = 3;

  const state = {
    activeMode:
      mapConfig.demoModeAvailable && mapConfig.demoModeDefaultActive ? "demo" : "live",
    demoJourneys: [],
    pickup: null,
    destination: null,
    autocompleteErrors: {
      pickup: null,
      destination: null,
    },
    routes: [],
    activeRouteIndex: 0,
    demandMultiplier: 1.0,
    lastComparison: null,
    lastRecommendation: null,
    aiInsightSeq: 0,
    aiChatHistory: [],
    saveSubmissionToken: null,
    savedFingerprint: null,
    isSavingJourney: false,
    simulation: {
      hasResult: false,
      isStale: false,
      lastResult: null,
    },
    charts: {},
    mapProvider: mapConfig.provider || "leaflet",
    map: null,
    routeLayerGroup: null,
    gmaps: null,
    googlePolylines: [],
    googleMarkers: [],
    googleInfoWindow: null,
    googleAuthFailed: false,
  };

  window.gm_authFailure = function () {
    state.googleAuthFailed = true;
    showMapError(
      "Google Maps JavaScript API authentication failed. Verify browser key configuration."
    );
  };

  /* -------------------------------------------------------
     Sidebar Navigation
  ------------------------------------------------------- */
  function setSidebarOpen(isOpen) {
    if (!sidebar || !backdrop) return;
    sidebar.classList.toggle("open", isOpen);
    backdrop.classList.toggle("visible", isOpen);
    if (openBtn) {
      openBtn.setAttribute("aria-expanded", String(isOpen));
    }
  }

  if (openBtn) openBtn.addEventListener("click", () => setSidebarOpen(true));
  if (closeBtn) closeBtn.addEventListener("click", () => setSidebarOpen(false));
  if (backdrop) backdrop.addEventListener("click", () => setSidebarOpen(false));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      setSidebarOpen(false);
    }
  });

  /* -------------------------------------------------------
     API Health Status
  ------------------------------------------------------- */
  async function checkApiHealth() {
    if (!healthDot || !healthLabel) return;
    healthDot.className = "status-dot status-checking";
    healthLabel.textContent = "Checking API...";

    try {
      const response = await fetch("/api/health", {
        headers: { Accept: "application/json" },
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      if (data.status === "ok") {
        healthDot.className = "status-dot status-online";
        healthLabel.textContent = `API Online (M${data.current_milestone})`;
      } else {
        throw new Error("Unexpected health payload");
      }
    } catch (error) {
      healthDot.className = "status-dot status-offline";
      healthLabel.textContent = "API Unreachable";
    }
  }

  if (healthBtn) healthBtn.addEventListener("click", checkApiHealth);
  checkApiHealth();

  /* -------------------------------------------------------
     Helpers for UI Feedback
  ------------------------------------------------------- */
  function showFormFeedback(message, type) {
    if (!formFeedback) return;
    formFeedback.textContent = message;
    formFeedback.className = `alert-box ${type === "error" ? "alert-error" : "alert-info"}`;
    formFeedback.hidden = false;
  }

  function hideFormFeedback() {
    if (formFeedback) formFeedback.hidden = true;
  }

  function setStatusHint(el, text, variant) {
    if (!el) return;
    el.textContent = text;
    el.className = "field-hint";
    if (variant === "selected") el.classList.add("hint-selected");
    if (variant === "error") el.classList.add("hint-error");
  }

  function getSelectedVehicleId() {
    const selectedVehicle = compareForm
      ? compareForm.querySelector('input[name="vehicle"]:checked')
      : null;
    return selectedVehicle && selectedVehicle.value ? selectedVehicle.value.toLowerCase() : "bike";
  }

  function getSelectedVehicleLabel() {
    return getSelectedVehicleId().toUpperCase();
  }

  function formatInr(value) {
    const num = Number(value);
    if (!Number.isFinite(num)) return "--";
    return `₹${num.toFixed(2)}`;
  }

  function parseNonNegativeTenths(minutes) {
    if (typeof minutes === "boolean" || minutes === null || minutes === undefined) return null;
    if (typeof minutes === "string" && !minutes.trim()) return null;
    const num = Number(minutes);
    if (!Number.isFinite(num) || num < 0) return null;

    const str = num <= 1e12 ? num.toFixed(6) : String(Math.round(num));
    const dotIdx = str.indexOf(".");
    if (dotIdx === -1) {
      return Number(str) * 10;
    }
    const whole = Number(str.slice(0, dotIdx));
    const frac = str.slice(dotIdx + 1);
    const firstDigit = Number(frac[0] || "0");
    const secondDigit = Number(frac[1] || "0");
    let tenths = whole * 10 + firstDigit;
    if (secondDigit >= 5) {
      tenths += 1;
    }
    return tenths;
  }

  function formatTenthsNumber(tenths) {
    if (tenths % 10 === 0) return String(tenths / 10);
    return (tenths / 10).toFixed(1);
  }

  function formatDuration(minutes, fallback = "--") {
    const tenths = parseNonNegativeTenths(minutes);
    if (tenths === null) return fallback;
    const hours = Math.floor(tenths / 600);
    const remTenths = tenths % 600;
    if (hours === 0) {
      return `${formatTenthsNumber(remTenths)} min`;
    }
    if (remTenths === 0) {
      return `${hours} hr`;
    }
    return `${hours} hr ${formatTenthsNumber(remTenths)} min`;
  }

  function formatDurationDelta(minutes, fallback = "--") {
    const tenths = parseNonNegativeTenths(minutes);
    if (tenths !== null) {
      return `+${formatDuration(minutes, fallback)}`;
    }
    if (typeof minutes === "boolean" || minutes === null || minutes === undefined) return fallback;
    if (typeof minutes === "string" && !minutes.trim()) return fallback;
    const num = Number(minutes);
    if (!Number.isFinite(num) || num >= 0) return fallback;
    return `-${formatDuration(-num, fallback)}`;
  }

  if (typeof window !== "undefined") {
    window.RideCompareFormatters = { formatDuration, formatDurationDelta };
  }

  function readValidatedDemandMultiplier() {
    const raw = demandNumberInput ? demandNumberInput.value : state.demandMultiplier;
    const parsed = Number(raw);
    if (!Number.isFinite(parsed) || parsed < 1.0 || parsed > 2.0) {
      return null;
    }
    return Math.round(parsed * 100) / 100;
  }

  function syncDemandMultiplierUi(value) {
    const clamped = Math.min(2.0, Math.max(1.0, Number(value) || 1.0));
    state.demandMultiplier = Math.round(clamped * 100) / 100;
    if (demandRangeInput) demandRangeInput.value = state.demandMultiplier.toFixed(1);
    if (demandNumberInput) demandNumberInput.value = state.demandMultiplier.toFixed(1);
    if (demandBadge) demandBadge.textContent = `${state.demandMultiplier.toFixed(1)}x`;
    if (simDemandReadout) simDemandReadout.textContent = `${state.demandMultiplier.toFixed(1)}x`;
  }

  /* -------------------------------------------------------
     Server-Side Location Autocomplete & Place Details
  ------------------------------------------------------- */
  function createLocationAutocomplete(options) {
    const { input, listEl, spinnerEl, statusEl, key } = options;
    if (!input || !listEl) return;
    if (input.dataset && input.dataset.autocompleteBound === "true") return;
    if (input.dataset) input.dataset.autocompleteBound = "true";

    let debounceTimer = null;
    let activeController = null;
    let selectionToken = 0;
    let latestRequestId = 0;
    let currentItems = [];
    let activeIndex = -1;
    let sessionToken = null;
    let lastCompletedQuery = "";
    let lastCompletedItems = null;
    let pendingQuery = "";

    function generateSessionToken() {
      if (window.crypto && typeof window.crypto.randomUUID === "function") {
        return window.crypto.randomUUID().replace(/-/g, "");
      }
      return `rc_${Date.now()}_${Math.random().toString(36).slice(2, 12)}`;
    }

    function ensureSessionToken() {
      if (!sessionToken) {
        sessionToken = generateSessionToken();
      }
      return sessionToken;
    }

    function resetSearchSession() {
      sessionToken = null;
    }

    function closeList() {
      listEl.hidden = true;
      listEl.innerHTML = "";
      currentItems = [];
      activeIndex = -1;
      input.setAttribute("aria-expanded", "false");
    }

    async function selectItem(item) {
      const currentSelectionToken = ++selectionToken;
      clearTimeout(debounceTimer);
      if (activeController) {
        activeController.abort();
        activeController = null;
      }
      pendingQuery = "";
      closeList();
      hideFormFeedback();

      const activeSession = sessionToken;

      if (typeof item.latitude === "number" && typeof item.longitude === "number") {
        state[key] = {
          place_id: item.place_id || null,
          display_name: item.display_name,
          latitude: item.latitude,
          longitude: item.longitude,
          place_type: item.place_type || null,
          country_code: item.country_code || null,
          country: item.country || null,
          selectedFromDropdown: true,
        };
        if (state.autocompleteErrors) state.autocompleteErrors[key] = null;
        lastCompletedQuery = String(item.display_name || "").trim().toLowerCase();
        lastCompletedItems = null;
        resetSearchSession();
        input.value = item.display_name;
        setStatusHint(
          statusEl,
          `Selected (${item.latitude.toFixed(4)}, ${item.longitude.toFixed(4)})`,
          "selected"
        );
        return;
      }

      if (!item.place_id) {
        state[key] = null;
        if (state.autocompleteErrors) state.autocompleteErrors[key] = "invalid_place";
        setStatusHint(statusEl, "Selected location is missing a valid place identifier.", "error");
        return;
      }

      input.value = item.display_name;
      setStatusHint(statusEl, "Resolving place coordinates...", "default");
      if (spinnerEl) spinnerEl.hidden = false;

      try {
        const tokenParam = activeSession
          ? `&session_token=${encodeURIComponent(activeSession)}`
          : "";
        const url = `/api/locations/details?place_id=${encodeURIComponent(item.place_id)}${tokenParam}`;
        const response = await fetch(url, {
          cache: "no-store",
          headers: { Accept: "application/json" },
        });
        const data = await response.json();
        if (currentSelectionToken !== selectionToken) return;

        if (!response.ok || data.status !== "success" || !data.place) {
          const err = new Error(data.message || `Place lookup failed (HTTP ${response.status}).`);
          err.errorType = data.error_type || (response.status === 429 ? "rate_limit" : "provider_error");
          err.httpStatus = response.status;
          throw err;
        }

        const place = data.place;
        if (typeof place.latitude !== "number" || typeof place.longitude !== "number") {
          throw new Error("Google Places did not return valid coordinates for this location.");
        }

        state[key] = {
          place_id: place.place_id || item.place_id,
          display_name: place.display_name || item.display_name,
          latitude: place.latitude,
          longitude: place.longitude,
          place_type: place.place_type || item.place_type || null,
          country_code: place.country_code || item.country_code || null,
          country: place.country || item.country || null,
          selectedFromDropdown: true,
        };
        if (state.autocompleteErrors) state.autocompleteErrors[key] = null;
        lastCompletedQuery = String(state[key].display_name || "").trim().toLowerCase();
        lastCompletedItems = null;
        resetSearchSession();
        input.value = state[key].display_name;
        setStatusHint(
          statusEl,
          `Selected (${state[key].latitude.toFixed(4)}, ${state[key].longitude.toFixed(4)})`,
          "selected"
        );
      } catch (error) {
        if (currentSelectionToken !== selectionToken) return;
        state[key] = null;
        if (state.autocompleteErrors) {
          state.autocompleteErrors[key] = error.errorType || "provider_error";
        }
        setStatusHint(statusEl, error.message || "Unable to resolve location coordinates.", "error");
      } finally {
        if (currentSelectionToken === selectionToken && spinnerEl) {
          spinnerEl.hidden = true;
        }
      }
    }

    function updateHighlight() {
      const children = listEl.querySelectorAll(".suggestion-item");
      children.forEach((child, idx) => {
        const isActive = idx === activeIndex;
        child.classList.toggle("active", isActive);
        child.setAttribute("aria-selected", String(isActive));
        if (isActive) {
          child.scrollIntoView({ block: "nearest" });
        }
      });
    }

    function formatSuggestionMeta(item) {
      const parts = [];
      if (item.place_type) parts.push(item.place_type);
      if (item.secondary_text) {
        parts.push(item.secondary_text);
      } else if (typeof item.latitude === "number" && typeof item.longitude === "number") {
        parts.push(`${item.latitude.toFixed(4)}, ${item.longitude.toFixed(4)}`);
      }
      return parts.join(" · ");
    }

    function renderSuggestions(items) {
      listEl.innerHTML = "";
      currentItems = items;
      activeIndex = -1;

      if (!items.length) {
        if (state.autocompleteErrors) state.autocompleteErrors[key] = "no_results";
        setStatusHint(statusEl, "No matching locations found. Try a more specific place name.", "error");
        closeList();
        return;
      }

      if (state.autocompleteErrors) state.autocompleteErrors[key] = null;
      setStatusHint(statusEl, "Select a location from the list.", "default");

      items.forEach((item, index) => {
        const li = document.createElement("li");
        li.className = "suggestion-item";
        li.setAttribute("role", "option");
        li.setAttribute("aria-selected", "false");

        const title = document.createElement("span");
        title.className = "suggestion-title";
        title.textContent = item.main_text || item.display_name;

        const meta = document.createElement("span");
        meta.className = "suggestion-meta";
        meta.textContent = formatSuggestionMeta(item);

        li.appendChild(title);
        if (meta.textContent) {
          li.appendChild(meta);
        }

        li.addEventListener("mousedown", (event) => {
          event.preventDefault();
          selectItem(item);
        });
        li.addEventListener("mouseenter", () => {
          activeIndex = index;
          updateHighlight();
        });

        listEl.appendChild(li);
      });

      listEl.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }

    async function fetchSuggestions(query) {
      const normalizedKey = query.toLowerCase();
      if (normalizedKey === pendingQuery && activeController) {
        return;
      }
      if (normalizedKey === lastCompletedQuery && Array.isArray(lastCompletedItems)) {
        renderSuggestions(lastCompletedItems);
        return;
      }

      if (activeController) {
        activeController.abort();
      }
      activeController = new AbortController();
      pendingQuery = normalizedKey;
      const reqId = ++latestRequestId;
      if (spinnerEl) spinnerEl.hidden = false;

      try {
        const token = ensureSessionToken();
        const url = `/api/locations/autocomplete?q=${encodeURIComponent(query)}&session_token=${encodeURIComponent(token)}`;
        const response = await fetch(url, {
          cache: "no-store",
          headers: { Accept: "application/json" },
          signal: activeController.signal,
        });
        const data = await response.json();
        if (reqId !== latestRequestId) return;

        if (!response.ok || data.status !== "success") {
          const err = new Error(data.message || `Location search failed (HTTP ${response.status}).`);
          err.httpStatus = response.status;
          err.errorType =
            data.error_type ||
            (response.status === 429
              ? "rate_limit"
              : response.status === 503
                ? "quota_error"
                : "provider_error");
          throw err;
        }

        const results = Array.isArray(data.results) ? data.results : [];
        lastCompletedQuery = normalizedKey;
        lastCompletedItems = results;
        renderSuggestions(results);
      } catch (error) {
        if (error && error.name === "AbortError") return;
        if (reqId !== latestRequestId) return;

        lastCompletedQuery = "";
        lastCompletedItems = null;
        closeList();

        let errType = (error && error.errorType) || "provider_error";
        let displayMsg = (error && error.message) || "Unable to search locations right now.";
        if (error && error.name === "TypeError") {
          errType = "network_error";
          displayMsg = "Network error while searching locations — check your connection and try again.";
        } else if (errType === "rate_limit" || (error && error.httpStatus === 429)) {
          errType = "rate_limit";
          displayMsg =
            displayMsg ||
            "Temporary Google Places rate limit reached. Pause briefly, then edit or retry.";
        }
        if (state.autocompleteErrors) state.autocompleteErrors[key] = errType;
        setStatusHint(statusEl, displayMsg, "error");
        if (state.activeMode === "live" && typeof offerDemoModeOnLiveError === "function") {
          offerDemoModeOnLiveError(displayMsg);
        }
      } finally {
        if (reqId === latestRequestId) {
          pendingQuery = "";
          if (spinnerEl) spinnerEl.hidden = true;
        }
      }
    }

    input.addEventListener("input", () => {
      selectionToken += 1;
      latestRequestId += 1;
      state[key] = null;
      if (state.autocompleteErrors) state.autocompleteErrors[key] = null;
      hideFormFeedback();
      const query = input.value.trim().replace(/\s+/g, " ");
      clearTimeout(debounceTimer);

      if (query.length < MIN_AUTOCOMPLETE_CHARS) {
        if (activeController) {
          activeController.abort();
          activeController = null;
        }
        pendingQuery = "";
        lastCompletedQuery = "";
        lastCompletedItems = null;
        if (!query.length) {
          resetSearchSession();
        }
        if (spinnerEl) spinnerEl.hidden = true;
        closeList();
        setStatusHint(
          statusEl,
          `Type at least ${MIN_AUTOCOMPLETE_CHARS} characters and select a location.`,
          "default"
        );
        return;
      }

      if (query.toLowerCase() === lastCompletedQuery && Array.isArray(lastCompletedItems)) {
        renderSuggestions(lastCompletedItems);
        return;
      }

      setStatusHint(statusEl, "Searching locations...", "default");
      debounceTimer = setTimeout(() => {
        fetchSuggestions(query);
      }, AUTOCOMPLETE_DEBOUNCE_MS);
    });

    input.addEventListener("keydown", (event) => {
      if (listEl.hidden || !currentItems.length) return;

      if (event.key === "ArrowDown") {
        event.preventDefault();
        activeIndex = (activeIndex + 1) % currentItems.length;
        updateHighlight();
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        activeIndex = (activeIndex - 1 + currentItems.length) % currentItems.length;
        updateHighlight();
      } else if (event.key === "Enter" && activeIndex >= 0) {
        event.preventDefault();
        selectItem(currentItems[activeIndex]);
      } else if (event.key === "Escape") {
        closeList();
      }
    });

    document.addEventListener("click", (event) => {
      if (!input.contains(event.target) && !listEl.contains(event.target)) {
        closeList();
      }
    });
  }

  /* -------------------------------------------------------
     Map Initialization & Rendering (Google Maps JS + Leaflet)
  ------------------------------------------------------- */
  function getMapContainer() {
    return document.getElementById("route-map") || document.getElementById("leaflet-map");
  }

  async function ensureGoogleMapInitialized() {
    if (state.googleAuthFailed) return false;
    if (state.map && state.gmaps) return true;

    const mapContainer = getMapContainer();
    if (!mapContainer) return false;

    if (!window.google || !window.google.maps || typeof window.google.maps.importLibrary !== "function") {
      showMapError("Google Maps JavaScript API could not be loaded (check API key and connectivity).");
      return false;
    }

    try {
      const [{ Map, Polyline, InfoWindow }, { LatLngBounds, SymbolPath }, { Marker }] =
        await Promise.all([
          window.google.maps.importLibrary("maps"),
          window.google.maps.importLibrary("core"),
          window.google.maps.importLibrary("marker"),
        ]);

      state.gmaps = { Map, Polyline, InfoWindow, LatLngBounds, SymbolPath, Marker };
      state.map = new Map(mapContainer, {
        center: { lat: 28.6139, lng: 77.209 },
        zoom: 12,
        mapTypeControl: false,
        streetViewControl: false,
        fullscreenControl: true,
      });
      state.googleInfoWindow = new InfoWindow();
      return true;
    } catch (error) {
      showMapError("Failed to initialize Google Maps.");
      return false;
    }
  }

  function ensureLeafletMapInitialized() {
    if (state.map) return true;
    const mapContainer = getMapContainer();
    if (!mapContainer) return false;

    if (typeof window.L === "undefined") {
      showMapError("Leaflet mapping library could not be loaded (check internet connectivity).");
      return false;
    }

    try {
      state.map = window.L.map(mapContainer, {
        zoomControl: true,
      }).setView([28.6139, 77.209], 12);

      window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(state.map);

      state.routeLayerGroup = window.L.layerGroup().addTo(state.map);
      return true;
    } catch (error) {
      showMapError("Failed to initialize interactive map.");
      return false;
    }
  }

  function setMapOverlayState(mode, errorMessage) {
    if (mapEmptyOverlay) mapEmptyOverlay.hidden = mode !== "empty";
    if (mapLoadingOverlay) mapLoadingOverlay.hidden = mode !== "loading";
    if (mapErrorOverlay) mapErrorOverlay.hidden = mode !== "error";
    if (mode === "error" && mapErrorText && errorMessage) {
      mapErrorText.textContent = errorMessage;
    }
  }

  function showMapError(message) {
    setMapOverlayState("error", message);
  }

  function updateRouteMetrics(route) {
    if (distanceValueEl) {
      distanceValueEl.textContent = route ? `${Number(route.distance_km).toFixed(2)} km` : "-- km";
    }
    if (durationValueEl) {
      durationValueEl.textContent = route ? formatDuration(route.duration_minutes) : "--";
    }
  }

  function formatRouteFeedback(route, idx) {
    const label = idx === 0 ? "Primary route" : `Alternative route ${idx}`;
    const summaryPart = route.summary ? ` via ${route.summary}` : "";
    const prefix = state.activeMode === "demo" ? "[DEMO SAMPLE] " : "";
    return `${prefix}${label}${summaryPart} ready (${Number(route.distance_km).toFixed(2)} km, ${formatDuration(route.duration_minutes)}) for ${getSelectedVehicleLabel()} at ${state.demandMultiplier.toFixed(1)}x demand.`;
  }

  async function selectAlternativeRoute(idx) {
    if (idx < 0 || idx >= state.routes.length) return;
    state.activeRouteIndex = idx;
    await renderRouteOnMap();
    renderAlternativesBar();
    showFormFeedback(formatRouteFeedback(state.routes[idx], idx), "info");
    await Promise.all([compareFaresForActiveRoute(), recommendForAvailableRoutes()]);
    await syncSimulationAfterContextChange();
    if (typeof window.refreshRideCompareAiInsights === "function") {
      window.refreshRideCompareAiInsights();
    }
  }

  function renderAlternativesBar() {
    if (!alternativesBar || !alternativesList) return;
    alternativesList.innerHTML = "";

    if (state.routes.length <= 1) {
      alternativesBar.hidden = true;
      return;
    }

    state.routes.forEach((route, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `alt-route-chip ${idx === state.activeRouteIndex ? "active" : ""}`;
      btn.setAttribute("aria-pressed", String(idx === state.activeRouteIndex));
      const baseLabel = idx === 0 ? "Primary Route" : `Alternative ${idx}`;
      const viaLabel = route.summary ? ` (${route.summary})` : "";
      btn.textContent = `${baseLabel}${viaLabel} · ${Number(route.distance_km).toFixed(1)} km (${formatDuration(route.duration_minutes)})`;
      btn.addEventListener("click", () => {
        selectAlternativeRoute(idx);
      });
      alternativesList.appendChild(btn);
    });

    alternativesBar.hidden = false;
  }

  function buildMarkerPopup(title, displayName) {
    const wrapper = document.createElement("div");
    const strong = document.createElement("strong");
    strong.textContent = title;
    const br = document.createElement("br");
    const text = document.createTextNode(displayName);
    wrapper.appendChild(strong);
    wrapper.appendChild(br);
    wrapper.appendChild(text);
    return wrapper;
  }

  function clearGoogleMapLayers() {
    state.googlePolylines.forEach((line) => line.setMap(null));
    state.googleMarkers.forEach((marker) => marker.setMap(null));
    state.googlePolylines = [];
    state.googleMarkers = [];
    if (state.googleInfoWindow) {
      state.googleInfoWindow.close();
    }
  }

  async function renderGoogleRouteOnMap(activeRoute) {
    const ready = await ensureGoogleMapInitialized();
    if (!ready || !state.gmaps) return;

    const { Polyline, LatLngBounds, SymbolPath, Marker } = state.gmaps;
    setMapOverlayState("none");
    clearGoogleMapLayers();

    // Draw inactive alternatives first so the selected route sits on top
    state.routes.forEach((route, idx) => {
      if (idx === state.activeRouteIndex) return;
      if (!Array.isArray(route.route_coordinates) || route.route_coordinates.length < 2) return;

      const altPath = route.route_coordinates.map(([lat, lng]) => ({ lat, lng }));
      const altPolyline = new Polyline({
        path: altPath,
        strokeColor: "#64748b",
        strokeOpacity: 0,
        strokeWeight: 4,
        clickable: true,
        zIndex: 2,
        icons: [
          {
            icon: {
              path: "M 0,-1 0,1",
              strokeOpacity: 0.78,
              scale: 3,
              strokeColor: "#64748b",
            },
            offset: "0",
            repeat: "14px",
          },
        ],
        map: state.map,
      });

      altPolyline.addListener("click", () => {
        selectAlternativeRoute(idx);
      });
      state.googlePolylines.push(altPolyline);
    });

    const activePath = activeRoute.route_coordinates.map(([lat, lng]) => ({ lat, lng }));
    const activePolyline = new Polyline({
      path: activePath,
      strokeColor: "#059669",
      strokeOpacity: 0.92,
      strokeWeight: 5,
      zIndex: 10,
      map: state.map,
    });
    state.googlePolylines.push(activePolyline);

    const pickupPos = { lat: state.pickup.latitude, lng: state.pickup.longitude };
    const destPos = { lat: state.destination.latitude, lng: state.destination.longitude };

    const pickupMarker = new Marker({
      position: pickupPos,
      map: state.map,
      title: `Pickup: ${state.pickup.display_name}`,
      icon: {
        path: SymbolPath.CIRCLE,
        scale: 8,
        fillColor: "#059669",
        fillOpacity: 1,
        strokeColor: "#ffffff",
        strokeWeight: 2.5,
      },
      zIndex: 20,
    });
    pickupMarker.addListener("click", () => {
      state.googleInfoWindow.setContent(buildMarkerPopup("Pickup", state.pickup.display_name));
      state.googleInfoWindow.open({ anchor: pickupMarker, map: state.map });
    });

    const destMarker = new Marker({
      position: destPos,
      map: state.map,
      title: `Destination: ${state.destination.display_name}`,
      icon: {
        path: SymbolPath.CIRCLE,
        scale: 8,
        fillColor: "#0f172a",
        fillOpacity: 1,
        strokeColor: "#ffffff",
        strokeWeight: 2.5,
      },
      zIndex: 20,
    });
    destMarker.addListener("click", () => {
      state.googleInfoWindow.setContent(
        buildMarkerPopup("Destination", state.destination.display_name)
      );
      state.googleInfoWindow.open({ anchor: destMarker, map: state.map });
    });

    state.googleMarkers.push(pickupMarker, destMarker);

    const bounds = new LatLngBounds();
    activePath.forEach((pt) => bounds.extend(pt));
    bounds.extend(pickupPos);
    bounds.extend(destPos);

    if (window.google?.maps?.event) {
      window.google.maps.event.trigger(state.map, "resize");
    }
    state.map.fitBounds(bounds, 44);
  }

  function renderLeafletRouteOnMap(activeRoute) {
    if (!ensureLeafletMapInitialized()) {
      return;
    }

    setMapOverlayState("none");
    state.routeLayerGroup.clearLayers();

    state.routes.forEach((route, idx) => {
      if (idx === state.activeRouteIndex) return;
      if (Array.isArray(route.route_coordinates) && route.route_coordinates.length >= 2) {
        const altLayer = window.L.polyline(route.route_coordinates, {
          color: "#94a3b8",
          weight: 4,
          opacity: 0.7,
          dashArray: "6 6",
        }).addTo(state.routeLayerGroup);
        altLayer.on("click", () => {
          selectAlternativeRoute(idx);
        });
      }
    });

    const primaryLayer = window.L.polyline(activeRoute.route_coordinates, {
      color: "#059669",
      weight: 5,
      opacity: 0.92,
    }).addTo(state.routeLayerGroup);

    const pickupIcon = window.L.divIcon({
      className: "",
      html: '<div class="custom-map-pin pin-pickup"></div>',
      iconSize: [16, 16],
      iconAnchor: [8, 8],
    });
    const destIcon = window.L.divIcon({
      className: "",
      html: '<div class="custom-map-pin pin-destination"></div>',
      iconSize: [16, 16],
      iconAnchor: [8, 8],
    });

    window.L.marker([state.pickup.latitude, state.pickup.longitude], { icon: pickupIcon })
      .bindPopup(buildMarkerPopup("Pickup", state.pickup.display_name))
      .addTo(state.routeLayerGroup);

    window.L.marker([state.destination.latitude, state.destination.longitude], { icon: destIcon })
      .bindPopup(buildMarkerPopup("Destination", state.destination.display_name))
      .addTo(state.routeLayerGroup);

    state.map.invalidateSize();
    state.map.fitBounds(primaryLayer.getBounds(), { padding: [40, 40] });
  }

  function hideOfflineSvgRouteMap() {
    if (offlineRouteMapEl) {
      offlineRouteMapEl.innerHTML = "";
      offlineRouteMapEl.hidden = true;
    }
  }

  function renderOfflineSvgRouteMap(activeRoute) {
    if (!offlineRouteMapEl) return;
    setMapOverlayState("none");
    offlineRouteMapEl.innerHTML = "";

    const header = createEl("div", "offline-map-badge-row");
    header.appendChild(
      createEl(
        "span",
        "badge badge-warning",
        state.activeMode === "demo"
          ? "OFFLINE DEMO GEOMETRY (ILLUSTRATIVE SAMPLE)"
          : "OFFLINE SCHEMATIC ROUTE VIEW"
      )
    );
    header.appendChild(
      createEl(
        "span",
        "muted-text",
        `${Number(activeRoute.distance_km).toFixed(2)} km · ${formatDuration(activeRoute.duration_minutes)}`
      )
    );
    offlineRouteMapEl.appendChild(header);

    const allPoints = [];
    state.routes.forEach((rt) => {
      if (Array.isArray(rt.route_coordinates)) {
        rt.route_coordinates.forEach(([lat, lon]) => {
          if (Number.isFinite(lat) && Number.isFinite(lon)) {
            allPoints.push([lat, lon]);
          }
        });
      }
    });
    if (!allPoints.length && state.pickup && state.destination) {
      allPoints.push([state.pickup.latitude, state.pickup.longitude]);
      allPoints.push([state.destination.latitude, state.destination.longitude]);
    }

    const svgNs = "http://www.w3.org/2000/svg";
    const canCreateSvg = typeof document.createElementNS === "function";
    if (canCreateSvg && allPoints.length >= 2) {
      const lats = allPoints.map((p) => p[0]);
      const lons = allPoints.map((p) => p[1]);
      const minLat = Math.min(...lats);
      const maxLat = Math.max(...lats);
      const minLon = Math.min(...lons);
      const maxLon = Math.max(...lons);
      const spanLat = Math.max(maxLat - minLat, 0.01);
      const spanLon = Math.max(maxLon - minLon, 0.01);

      const width = 520;
      const height = 260;
      const pad = 34;
      const project = ([lat, lon]) => {
        const x = pad + ((lon - minLon) / spanLon) * (width - pad * 2);
        const y = height - pad - ((lat - minLat) / spanLat) * (height - pad * 2);
        return [Number(x.toFixed(1)), Number(y.toFixed(1))];
      };

      const svg = document.createElementNS(svgNs, "svg");
      svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
      svg.setAttribute("class", "offline-map-svg");
      svg.setAttribute("role", "img");
      svg.setAttribute("aria-label", "Offline illustrative route geometry");

      // Draw inactive alternatives first
      state.routes.forEach((route, idx) => {
        if (idx === state.activeRouteIndex) return;
        if (!Array.isArray(route.route_coordinates) || route.route_coordinates.length < 2) return;
        const pts = route.route_coordinates.map(project).map(([x, y]) => `${x},${y}`).join(" ");
        const altLine = document.createElementNS(svgNs, "polyline");
        altLine.setAttribute("points", pts);
        altLine.setAttribute("fill", "none");
        altLine.setAttribute("stroke", "#94a3b8");
        altLine.setAttribute("stroke-width", "4");
        altLine.setAttribute("stroke-dasharray", "7 6");
        altLine.setAttribute("style", "cursor:pointer");
        altLine.addEventListener("click", () => selectAlternativeRoute(idx));
        svg.appendChild(altLine);
      });

      // Active corridor polyline
      if (Array.isArray(activeRoute.route_coordinates) && activeRoute.route_coordinates.length >= 2) {
        const activePts = activeRoute.route_coordinates
          .map(project)
          .map(([x, y]) => `${x},${y}`)
          .join(" ");
        const activeLine = document.createElementNS(svgNs, "polyline");
        activeLine.setAttribute("points", activePts);
        activeLine.setAttribute("fill", "none");
        activeLine.setAttribute("stroke", "#059669");
        activeLine.setAttribute("stroke-width", "5.5");
        activeLine.setAttribute("stroke-linecap", "round");
        activeLine.setAttribute("stroke-linejoin", "round");
        svg.appendChild(activeLine);
      }

      if (state.pickup && state.destination) {
        const [px, py] = project([state.pickup.latitude, state.pickup.longitude]);
        const [dx, dy] = project([state.destination.latitude, state.destination.longitude]);

        const pDot = document.createElementNS(svgNs, "circle");
        pDot.setAttribute("cx", String(px));
        pDot.setAttribute("cy", String(py));
        pDot.setAttribute("r", "7");
        pDot.setAttribute("fill", "#2563eb");
        pDot.setAttribute("stroke", "#ffffff");
        pDot.setAttribute("stroke-width", "2.5");
        svg.appendChild(pDot);

        const dDot = document.createElementNS(svgNs, "circle");
        dDot.setAttribute("cx", String(dx));
        dDot.setAttribute("cy", String(dy));
        dDot.setAttribute("r", "7");
        dDot.setAttribute("fill", "#dc2626");
        dDot.setAttribute("stroke", "#ffffff");
        dDot.setAttribute("stroke-width", "2.5");
        svg.appendChild(dDot);
      }

      offlineRouteMapEl.appendChild(svg);
    }

    const legend = createEl("div", "offline-map-legend");
    const pName = state.pickup ? state.pickup.name || state.pickup.display_name : "Pickup";
    const dName = state.destination ? state.destination.name || state.destination.display_name : "Destination";
    legend.appendChild(createEl("span", "", `Origin: ${pName}`));
    legend.appendChild(createEl("span", "", `Destination: ${dName}`));
    offlineRouteMapEl.appendChild(legend);
    offlineRouteMapEl.hidden = false;
  }

  async function renderRouteOnMap() {
    const activeRoute = state.routes[state.activeRouteIndex];
    if (!activeRoute || !state.pickup || !state.destination) return;

    updateRouteMetrics(activeRoute);

    // Offline Demo Mode uses local vector geometry directly so it makes zero Google Maps / tile requests.
    if (state.activeMode === "demo") {
      renderOfflineSvgRouteMap(activeRoute);
      return;
    }

    hideOfflineSvgRouteMap();
    if (state.mapProvider === "google") {
      await renderGoogleRouteOnMap(activeRoute);
    } else {
      renderLeafletRouteOnMap(activeRoute);
    }
  }

  function buildPlaceGeoPayload(loc, includeName) {
    if (!loc) return null;
    const obj = {
      latitude: loc.latitude,
      longitude: loc.longitude,
    };
    if (includeName && (loc.display_name || loc.name)) {
      obj.name = loc.display_name || loc.name;
    }
    if (loc.display_name) obj.display_name = loc.display_name;
    if (loc.country_code) obj.country_code = loc.country_code;
    if (loc.country) obj.country = loc.country;
    return obj;
  }

  function hasValidSelectedPlace(place) {
    return Boolean(
      place &&
      place.selectedFromDropdown === true &&
      typeof place.latitude === "number" &&
      Number.isFinite(place.latitude) &&
      typeof place.longitude === "number" &&
      Number.isFinite(place.longitude)
    );
  }

  /* -------------------------------------------------------
     Milestone 10: Explicit Demo Mode Switcher & Error Recovery
  ------------------------------------------------------- */
  function hideDemoFallbackOffer() {
    if (demoFallbackOffer) demoFallbackOffer.hidden = true;
  }

  function offerDemoModeOnLiveError(reasonMessage) {
    if (!mapConfig.demoModeAvailable || !demoFallbackOffer) return;
    if (demoFallbackOfferText) {
      demoFallbackOfferText.textContent =
        `${reasonMessage || "Live routing/location lookup is unavailable."} ` +
        "Live mode will not fabricate routes — you can explicitly switch to Offline Demo Mode to demonstrate curated sample Indian corridors.";
    }
    demoFallbackOffer.hidden = false;
  }

  async function loadDemoJourneysCatalog() {
    if (!demoJourneySelect) return;
    try {
      const resp = await fetch("/api/demo/journeys", {
        headers: { Accept: "application/json" },
      });
      const data = await resp.json();
      if (!resp.ok || data.status !== "success" || !Array.isArray(data.journeys)) {
        throw new Error(data.message || "Unable to load demo corridors.");
      }
      state.demoJourneys = data.journeys;
      demoJourneySelect.innerHTML = "";
      data.journeys.forEach((item) => {
        const opt = document.createElement("option");
        opt.value = item.demo_id;
        opt.textContent = `${item.title} (${Number(item.distance_km).toFixed(1)} km · ${formatDuration(item.duration_minutes)})`;
        demoJourneySelect.appendChild(opt);
      });
      if (demoJourneyHint && data.journeys.length) {
        const first = data.journeys[0];
        const elig =
          first.vehicle_feasibility && Array.isArray(first.vehicle_feasibility.eligible_vehicles)
            ? first.vehicle_feasibility.eligible_vehicles.map((v) => v.toUpperCase()).join(", ")
            : "";
        demoJourneyHint.textContent = `${first.category}${elig ? ` · Eligible: ${elig}` : ""}`;
      }
    } catch (err) {
      showFormFeedback(err.message || "Offline demo corridors unavailable.", "error");
    }
  }

  function setActiveMode(nextMode) {
    const resolved = nextMode === "demo" && mapConfig.demoModeAvailable ? "demo" : "live";
    state.activeMode = resolved;
    const isDemo = resolved === "demo";

    if (demoGlobalBanner) demoGlobalBanner.hidden = !isDemo;
    if (liveLocationGroup) liveLocationGroup.hidden = isDemo;
    if (demoCorridorPanel) demoCorridorPanel.hidden = !isDemo;
    hideDemoFallbackOffer();
    hideFormFeedback();

    if (modeLiveBtn) {
      modeLiveBtn.classList.toggle("is-active", !isDemo);
      modeLiveBtn.setAttribute("aria-pressed", String(!isDemo));
    }
    if (modeDemoBtn) {
      modeDemoBtn.classList.toggle("is-active", isDemo);
      modeDemoBtn.setAttribute("aria-pressed", String(isDemo));
    }
    if (tripModeBadge) {
      tripModeBadge.textContent = isDemo ? "Offline Demo Mode" : "Live Routing";
      tripModeBadge.className = `badge ${isDemo ? "badge-warning" : "badge-accent"}`;
    }
    if (tripPlannerSubtitle) {
      tripPlannerSubtitle.textContent = isDemo
        ? "Select a curated Indian sample corridor (uses zero Google Maps / Places APIs)."
        : "Search pickup and destination locations to compute an actual road route.";
    }
    if (routeMapSubtitle) {
      routeMapSubtitle.textContent = isDemo
        ? "Offline Exhibition Demo Mode: Illustrative static sample corridor geometry (not live navigation)."
        : "Road-route visualization with distance, duration, and clickable alternatives.";
    }

    // Clear active route/comparison state strictly when switching modes so live and demo never mix
    state.routes = [];
    state.activeRouteIndex = 0;
    state.pickup = null;
    state.destination = null;
    state.lastComparison = null;
    hideOfflineSvgRouteMap();
    setMapOverlayState("empty");
    updateRouteMetrics(null);
    if (alternativesBar) alternativesBar.hidden = true;
    resetFareComparisonUi();
    resetRecommendationsUi();
    resetSimulationResultsUi();
    refreshSaveJourneyButtonState();
    if (typeof window.syncRideCompareAiMode === "function") {
      window.syncRideCompareAiMode();
    }

    if (isDemo && !state.demoJourneys.length) {
      loadDemoJourneysCatalog();
    }
  }

  /* -------------------------------------------------------
     Route Calculation Flow (POST /api/routes or POST /api/demo/routes)
  ------------------------------------------------------- */
  async function calculateDemoRoute() {
    const demoId = demoJourneySelect ? demoJourneySelect.value : "";
    if (!demoId) {
      showFormFeedback("Please select a curated demo corridor.", "error");
      return;
    }

    hideFormFeedback();
    setMapOverlayState("loading");
    if (compareSubmitBtn) compareSubmitBtn.disabled = true;
    if (compareSubmitLabel) compareSubmitLabel.textContent = "Loading Demo Route...";

    try {
      const response = await fetch("/api/demo/routes", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({ demo_id: demoId }),
      });
      const data = await response.json();
      if (!response.ok || data.status !== "success" || !data.route) {
        throw new Error(data.message || `Demo corridor failed (HTTP ${response.status}).`);
      }

      state.pickup = data.pickup;
      state.destination = data.destination;
      const primary = {
        distance_km: data.route.distance_km,
        duration_minutes: data.route.duration_minutes,
        geometry: data.route.geometry,
        route_coordinates: data.route.route_coordinates,
        summary: data.route.summary || null,
        route_labels: data.route.route_labels || [],
        is_demo: true,
        data_source: "demo_sample",
      };
      const alternatives = Array.isArray(data.route.alternatives) ? data.route.alternatives : [];
      state.routes = [primary, ...alternatives];
      state.activeRouteIndex = 0;

      await renderRouteOnMap();
      renderAlternativesBar();

      showFormFeedback(formatRouteFeedback(primary, 0), "info");
      resetSimulationResultsUi();
      await Promise.all([compareFaresForActiveRoute(), recommendForAvailableRoutes()]);
      refreshSaveJourneyButtonState();
    } catch (error) {
      state.routes = [];
      state.lastComparison = null;
      clearPersistedAiContext();
      resetFareComparisonUi();
      resetRecommendationsUi();
      resetSimulationResultsUi();
      refreshSaveJourneyButtonState();
      if (typeof window.syncRideCompareAiContext === "function") {
        window.syncRideCompareAiContext();
      }
      updateRouteMetrics(null);
      if (alternativesBar) alternativesBar.hidden = true;
      const message = error.message || "Unable to load demo route.";
      showFormFeedback(message, "error");
      showMapError(message);
    } finally {
      if (compareSubmitBtn) compareSubmitBtn.disabled = false;
      if (compareSubmitLabel) compareSubmitLabel.textContent = "Compare Rides";
    }
  }

  async function calculateRoute() {
    if (state.activeMode === "demo") {
      await calculateDemoRoute();
      return;
    }

    hideDemoFallbackOffer();
    if (!hasValidSelectedPlace(state.pickup) || !hasValidSelectedPlace(state.destination)) {
      const errs = state.autocompleteErrors || {};
      let msg =
        "Please search and select both a pickup location and a destination from the suggestion dropdown.";
      if (errs.pickup === "quota_error" || errs.destination === "quota_error") {
        msg =
          "Location autocomplete reached its Google Cloud project quota limit. Wait for quota reset or raise the quota, then select both locations from the dropdown before comparing.";
      } else if (errs.pickup === "rate_limit" || errs.destination === "rate_limit") {
        msg =
          "Autocomplete encountered a temporary rate limit. Pause a moment, search again, and select both locations from the dropdown before comparing.";
      } else if (errs.pickup || errs.destination) {
        msg =
          "Location lookup did not complete cleanly. Retry your search and select both pickup and destination from the suggestion dropdown.";
      }
      showFormFeedback(msg, "error");
      return;
    }

    if (
      Math.abs(state.pickup.latitude - state.destination.latitude) < 1e-6 &&
      Math.abs(state.pickup.longitude - state.destination.longitude) < 1e-6
    ) {
      showFormFeedback("Pickup and destination locations must be different.", "error");
      return;
    }

    hideFormFeedback();
    setMapOverlayState("loading");
    if (compareSubmitBtn) compareSubmitBtn.disabled = true;
    if (compareSubmitLabel) compareSubmitLabel.textContent = "Calculating Route...";

    try {
      const response = await fetch("/api/routes", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({
          pickup: buildPlaceGeoPayload(state.pickup, false),
          destination: buildPlaceGeoPayload(state.destination, false),
        }),
      });

      const data = await response.json();
      if (!response.ok || data.status !== "success" || !data.route) {
        throw new Error(data.message || `Route request failed (HTTP ${response.status}).`);
      }

      const primary = {
        distance_km: data.route.distance_km,
        duration_minutes: data.route.duration_minutes,
        geometry: data.route.geometry,
        route_coordinates: data.route.route_coordinates,
        summary: data.route.summary || null,
        route_labels: data.route.route_labels || [],
      };
      const alternatives = Array.isArray(data.route.alternatives) ? data.route.alternatives : [];
      state.routes = [primary, ...alternatives];
      state.activeRouteIndex = 0;

      await renderRouteOnMap();
      renderAlternativesBar();

      showFormFeedback(formatRouteFeedback(primary, 0), "info");
      resetSimulationResultsUi();
      await Promise.all([compareFaresForActiveRoute(), recommendForAvailableRoutes()]);
      if (typeof window.refreshRideCompareAiInsights === "function") {
        window.refreshRideCompareAiInsights();
      }
    } catch (error) {
      state.routes = [];
      state.lastComparison = null;
      clearPersistedAiContext();
      resetFareComparisonUi();
      resetRecommendationsUi();
      resetSimulationResultsUi();
      refreshSaveJourneyButtonState();
      if (typeof window.syncRideCompareAiContext === "function") {
        window.syncRideCompareAiContext();
      }
      updateRouteMetrics(null);
      if (alternativesBar) alternativesBar.hidden = true;
      const message = error.message || "Unable to fetch road route.";
      showFormFeedback(message, "error");
      showMapError(message);
      if (!/international|different country/i.test(message)) {
        offerDemoModeOnLiveError(message);
      }
    } finally {
      if (compareSubmitBtn) compareSubmitBtn.disabled = false;
      if (compareSubmitLabel) compareSubmitLabel.textContent = "Compare Rides";
    }
  }

  /* -------------------------------------------------------
     Fare Comparison Flow (POST /api/compare)
  ------------------------------------------------------- */
  function showFareFeedback(message, type) {
    if (!fareFeedback) return;
    fareFeedback.textContent = message;
    fareFeedback.className = `alert-box ${type === "error" ? "alert-error" : "alert-info"}`;
    fareFeedback.hidden = false;
  }

  function hideFareFeedback() {
    if (fareFeedback) fareFeedback.hidden = true;
  }

  function resetFareComparisonUi(preserveFeedback = false) {
    state.lastComparison = null;
    if (!preserveFeedback) {
      hideFareFeedback();
    }
    hideSaveJourneyFeedback();
    state.saveSubmissionToken = null;
    refreshSaveJourneyButtonState();
    if (fareResultsSubtitle && !preserveFeedback) {
      fareResultsSubtitle.textContent = "Select a route and vehicle category to compare estimated fares.";
    }
    if (allCombinationsSection) allCombinationsSection.hidden = true;
    if (allCombinationsTbody) allCombinationsTbody.innerHTML = "";
    if (!providerCardsGrid) return;

    const cards = providerCardsGrid.querySelectorAll("[data-provider-card]");
    cards.forEach((card) => {
      card.classList.add("provider-card-empty");
      const badge = card.querySelector("[data-vehicle-badge]");
      const amount = card.querySelector("[data-fare-amount]");
      const caption = card.querySelector("[data-fare-caption]");
      const breakdownEl = card.querySelector("[data-fare-breakdown]");
      const skeleton = card.querySelector("[data-fare-skeleton]");
      if (badge) badge.textContent = "Estimate";
      if (amount) amount.textContent = "--";
      if (caption) caption.textContent = "Select locations and compare rides to calculate estimated fare";
      if (breakdownEl) {
        breakdownEl.innerHTML = "";
        breakdownEl.hidden = true;
      }
      if (skeleton) skeleton.hidden = true;
    });
  }

  function setFaresLoadingState() {
    if (!providerCardsGrid) return;
    const cards = providerCardsGrid.querySelectorAll("[data-provider-card]");
    cards.forEach((card) => {
      const caption = card.querySelector("[data-fare-caption]");
      const breakdownEl = card.querySelector("[data-fare-breakdown]");
      const skeleton = card.querySelector("[data-fare-skeleton]");
      if (caption) caption.textContent = "Calculating estimated fare...";
      if (breakdownEl) breakdownEl.hidden = true;
      if (skeleton) skeleton.hidden = false;
    });
  }

  function appendBreakdownRow(listEl, label, valueText, extraClass) {
    const li = document.createElement("li");
    li.className = extraClass ? `fare-breakdown-row ${extraClass}` : "fare-breakdown-row";
    const span = document.createElement("span");
    span.textContent = label;
    const strong = document.createElement("strong");
    strong.textContent = valueText;
    li.appendChild(span);
    li.appendChild(strong);
    listEl.appendChild(li);
  }

  function renderFareComparisonResults(comparisonData) {
    if (!comparisonData || !Array.isArray(comparisonData.results)) return;
    state.lastComparison = comparisonData;
    hideFareFeedback();

    const selectedVehicleId = getSelectedVehicleId();
    const journey = comparisonData.journey || {};

    if (fareResultsSubtitle) {
      const demoTag = state.activeMode === "demo" ? "[DEMO SAMPLE] " : "";
      fareResultsSubtitle.textContent =
        `${demoTag}Model estimates for ${Number(journey.distance_km).toFixed(2)} km, ` +
        `${formatDuration(journey.duration_minutes)} at ` +
        `${Number(journey.demand_multiplier || 1.0).toFixed(1)}x demand.`;
    }

    const activeVehicleEstimates =
      (comparisonData.by_vehicle && comparisonData.by_vehicle[selectedVehicleId]) || [];

    if (providerCardsGrid) {
      activeVehicleEstimates.forEach((item) => {
        const card = providerCardsGrid.querySelector(`[data-provider-card="${item.provider}"]`);
        if (!card) return;
        card.classList.remove("provider-card-empty");

        const badge = card.querySelector("[data-vehicle-badge]");
        const amount = card.querySelector("[data-fare-amount]");
        const caption = card.querySelector("[data-fare-caption]");
        const breakdownEl = card.querySelector("[data-fare-breakdown]");
        const skeleton = card.querySelector("[data-fare-skeleton]");

        if (badge) badge.textContent = item.vehicle_name;
        if (amount) amount.textContent = formatInr(item.estimated_fare);
        if (caption) {
          caption.textContent =
            `${item.provider_model_label} · ${item.vehicle_name} estimate (${comparisonData.currency})`;
        }
        if (skeleton) skeleton.hidden = true;

        if (breakdownEl) {
          breakdownEl.innerHTML = "";
          const list = document.createElement("ul");
          list.className = "fare-breakdown-list";
          const b = item.breakdown;

          appendBreakdownRow(list, "Base fare", formatInr(b.base_fare));
          appendBreakdownRow(
            list,
            `Distance charge (${Number(journey.distance_km).toFixed(2)} km)`,
            formatInr(b.distance_charge)
          );
          appendBreakdownRow(
            list,
            `Time charge (${formatDuration(journey.duration_minutes)})`,
            formatInr(b.time_charge)
          );
          if (b.minimum_fare_applied) {
            appendBreakdownRow(
              list,
              `Min. fare adjustment (min ${formatInr(b.minimum_fare)})`,
              `+${formatInr(b.minimum_fare_adjustment)}`,
              "row-highlight"
            );
          }
          appendBreakdownRow(
            list,
            `Demand adjustment (${Number(b.demand_multiplier).toFixed(1)}x)`,
            `+${formatInr(b.demand_adjustment)}`
          );
          appendBreakdownRow(
            list,
            "Additional fixed charges",
            formatInr(b.additional_fixed_charges)
          );
          appendBreakdownRow(list, "Final estimated fare", formatInr(b.final_fare), "row-total");

          breakdownEl.appendChild(list);
          breakdownEl.hidden = false;
        }
      });
    }

    if (allCombinationsSection && allCombinationsTbody) {
      allCombinationsTbody.innerHTML = "";
      comparisonData.results.forEach((item) => {
        const b = item.breakdown;
        const tr = document.createElement("tr");
        if (item.vehicle === selectedVehicleId) {
          tr.className = "row-selected-vehicle";
        }

        const cells = [
          item.provider_model_label,
          item.vehicle_name,
          formatInr(b.base_fare),
          formatInr(b.distance_charge),
          formatInr(b.time_charge),
          b.minimum_fare_applied ? `+${formatInr(b.minimum_fare_adjustment)}` : formatInr(0),
          `+${formatInr(b.demand_adjustment)}`,
          formatInr(b.additional_fixed_charges),
          formatInr(b.final_fare),
        ];

        cells.forEach((textVal, idx) => {
          const td = document.createElement("td");
          td.textContent = textVal;
          if (idx === cells.length - 1) td.className = "col-final";
          tr.appendChild(td);
        });
        allCombinationsTbody.appendChild(tr);
      });

      if (combinationsMeta) {
        const ineligible = comparisonData.vehicle_feasibility && Array.isArray(comparisonData.vehicle_feasibility.ineligible_vehicles)
          ? comparisonData.vehicle_feasibility.ineligible_vehicles
          : [];
        const excludedSuffix = ineligible.length
          ? ` · Ineligible for route: ${ineligible.map((v) => v.charAt(0).toUpperCase() + v.slice(1)).join(", ")}`
          : "";
        combinationsMeta.textContent =
          `${comparisonData.results.length} eligible combinations · ${comparisonData.currency} · ` +
          `${Number(journey.demand_multiplier || 1.0).toFixed(1)}x demand${excludedSuffix}`;
      }
      allCombinationsSection.hidden = false;
    }

    state.saveSubmissionToken = createSubmissionToken();
    if (state.savedFingerprint !== buildCurrentComparisonFingerprint()) {
      hideSaveJourneyFeedback();
    }
    refreshSaveJourneyButtonState();
    if (typeof window.syncRideCompareAiContext === "function") {
      window.syncRideCompareAiContext();
    }
  }

  async function compareFaresForActiveRoute() {
    const activeRoute = state.routes[state.activeRouteIndex];
    if (!activeRoute) return;

    const validatedDemand = readValidatedDemandMultiplier();
    if (validatedDemand === null) {
      showFareFeedback("Demand multiplier must be between 1.0 and 2.0.", "error");
      return;
    }
    syncDemandMultiplierUi(validatedDemand);
    setFaresLoadingState();

    try {
      const comparePayload = {
        distance_km: activeRoute.distance_km,
        duration_minutes: activeRoute.duration_minutes,
        vehicle: getSelectedVehicleId(),
        demand_multiplier: validatedDemand,
        route: {
          summary: activeRoute.summary || null,
          route_index: state.activeRouteIndex,
          pickup_name: state.pickup ? state.pickup.display_name : null,
          destination_name: state.destination ? state.destination.display_name : null,
        },
      };
      if (state.pickup) comparePayload.pickup = buildPlaceGeoPayload(state.pickup, false);
      if (state.destination) comparePayload.destination = buildPlaceGeoPayload(state.destination, false);

      const response = await fetch("/api/compare", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify(comparePayload),
      });
      const data = await response.json();
      if (!response.ok || data.status !== "success") {
        throw new Error(data.message || `Fare calculation failed (HTTP ${response.status}).`);
      }
      renderFareComparisonResults(data);
    } catch (error) {
      clearPersistedAiContext();
      resetFareComparisonUi(true);
      resetRecommendationsUi();
      resetSimulationResultsUi();
      if (typeof window.syncRideCompareAiContext === "function") {
        window.syncRideCompareAiContext();
      }
      if (fareResultsSubtitle) {
        fareResultsSubtitle.textContent = "Fare comparison unavailable for this journey/vehicle selection.";
      }
      showFareFeedback(error.message || "Unable to calculate fare estimates.", "error");
    }
  }

  /* -------------------------------------------------------
     Recommendation Flow (POST /api/recommend)
  ------------------------------------------------------- */
  function resetRecommendationsUi() {
    state.lastRecommendation = null;
    if (recCheapestCard) recCheapestCard.classList.remove("rec-active");
    if (recFastestCard) recFastestCard.classList.remove("rec-active");
    if (recBestCard) recBestCard.classList.remove("rec-active");
    if (recCheapestBadge) recCheapestBadge.hidden = true;
    if (recFastestBadge) recFastestBadge.hidden = true;
    if (recBestBadge) recBestBadge.hidden = true;

    if (recCheapestTitle) recCheapestTitle.textContent = "Select a route to rank options";
    if (recCheapestMeta) recCheapestMeta.textContent = "Evaluates all distinct routes × 3 provider models";
    if (recCheapestReason) recCheapestReason.textContent = "";

    if (recFastestTitle) recFastestTitle.textContent = "Select a route to rank options";
    if (recFastestMeta) recFastestMeta.textContent = "Uses Google Routes API estimated durations";
    if (recFastestReason) recFastestReason.textContent = "";

    if (recBestTitle) recBestTitle.textContent = "Select a route to rank options";
    if (recBestMeta) recBestMeta.textContent = "62.5% price · 37.5% travel time (availability unverified)";
    if (recBestReason) recBestReason.textContent = "";
  }

  function setRecommendationsLoadingState() {
    if (recCheapestTitle) recCheapestTitle.textContent = "Calculating cheapest option...";
    if (recFastestTitle) recFastestTitle.textContent = "Evaluating fastest route...";
    if (recBestTitle) recBestTitle.textContent = "Scoring multi-factor options...";
    if (recCheapestReason) recCheapestReason.textContent = "";
    if (recFastestReason) recFastestReason.textContent = "";
    if (recBestReason) recBestReason.textContent = "";
  }

  function renderRecommendations(data) {
    if (!data || !data.cheapest || !data.fastest || !data.best_overall) return;
    state.lastRecommendation = data;

    const c = data.cheapest;
    if (recCheapestCard) recCheapestCard.classList.add("rec-active");
    if (recCheapestBadge) {
      recCheapestBadge.textContent = c.is_tied ? `Tied (${c.tied_options.length})` : c.vehicle_name;
      recCheapestBadge.hidden = false;
    }
    if (recCheapestTitle) {
      recCheapestTitle.textContent = c.is_tied
        ? `${c.tied_options.map((t) => t.provider_name).join(" / ")} · ${c.vehicle_name} — ${formatInr(c.estimated_fare)}`
        : `${c.provider_name} · ${c.vehicle_name} — ${formatInr(c.estimated_fare)}`;
    }
    if (recCheapestMeta) {
      recCheapestMeta.textContent =
        `via ${c.route_name} · ${Number(c.distance_km).toFixed(2)} km · ` +
        `${formatDuration(c.duration_minutes)}`;
    }
    if (recCheapestReason) recCheapestReason.textContent = c.explanation || "";

    const f = data.fastest;
    if (recFastestCard) recFastestCard.classList.add("rec-active");
    if (recFastestBadge) {
      recFastestBadge.textContent = f.is_tied ? `Tied (${f.tied_routes.length})` : f.vehicle_name;
      recFastestBadge.hidden = false;
    }
    if (recFastestTitle) {
      recFastestTitle.textContent = f.is_tied
        ? `${f.tied_routes.map((r) => r.route_name).join(" / ")} — ${formatDuration(f.duration_minutes)}`
        : `${f.route_name} — ${formatDuration(f.duration_minutes)}`;
    }
    if (recFastestMeta) {
      const providerNames = Array.isArray(f.provider_models)
        ? f.provider_models.map((p) => p.provider_name).join(", ")
        : "";
      recFastestMeta.textContent =
        `${Number(f.distance_km).toFixed(2)} km · ${f.vehicle_name}: ${providerNames}`;
    }
    if (recFastestReason) recFastestReason.textContent = f.explanation || "";

    const b = data.best_overall;
    if (recBestCard) recBestCard.classList.add("rec-active");
    if (recBestBadge) {
      recBestBadge.textContent = `Score ${Number(b.scores.weighted_score).toFixed(4)}`;
      recBestBadge.hidden = false;
    }
    if (recBestTitle) {
      recBestTitle.textContent = b.is_tied
        ? `${b.tied_options.map((t) => t.provider_name).join(" / ")} · ${b.vehicle_name} — ${formatInr(b.estimated_fare)}`
        : `${b.provider_name} · ${b.vehicle_name} — ${formatInr(b.estimated_fare)}`;
    }
    if (recBestMeta) {
      recBestMeta.textContent =
        `via ${b.route_name} · ${Number(b.distance_km).toFixed(2)} km · ` +
        `${formatDuration(b.duration_minutes)} · P=${Number(b.scores.normalized_price).toFixed(2)}, ` +
        `T=${Number(b.scores.normalized_duration).toFixed(2)}`;
    }
    if (recBestReason) recBestReason.textContent = b.explanation || "";
    if (typeof window.syncRideCompareAiContext === "function") {
      window.syncRideCompareAiContext();
    }
  }

  async function recommendForAvailableRoutes() {
    if (!Array.isArray(state.routes) || !state.routes.length) return;

    const validatedDemand = readValidatedDemandMultiplier();
    if (validatedDemand === null) {
      showFareFeedback("Demand multiplier must be between 1.0 and 2.0.", "error");
      return;
    }

    setRecommendationsLoadingState();

    const routeCandidates = state.routes.map((route, idx) => ({
      route_index: idx,
      route_name: route.summary || (idx === 0 ? "Primary Route" : `Alternative ${idx}`),
      distance_km: route.distance_km,
      duration_minutes: route.duration_minutes,
    }));

    try {
      const recPayload = {
        routes: routeCandidates,
        vehicle: getSelectedVehicleId(),
        demand_multiplier: validatedDemand,
      };
      if (state.pickup) recPayload.pickup = buildPlaceGeoPayload(state.pickup, false);
      if (state.destination) recPayload.destination = buildPlaceGeoPayload(state.destination, false);

      const response = await fetch("/api/recommend", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify(recPayload),
      });
      const data = await response.json();
      if (!response.ok || data.status !== "success") {
        throw new Error(data.message || `Recommendation failed (HTTP ${response.status}).`);
      }
      renderRecommendations(data);
    } catch (error) {
      resetRecommendationsUi();
      showFareFeedback(error.message || "Unable to compute ride recommendations.", "error");
    }
  }

  /* -------------------------------------------------------
     Dynamic Scenario Simulator (POST /api/simulate)
  ------------------------------------------------------- */
  function showSimFeedback(el, message, variant) {
    if (!el) return;
    el.textContent = message;
    let cls = "alert-info";
    if (variant === "error") cls = "alert-error";
    if (variant === "warning") cls = "alert-warning";
    el.className = `alert-box ${cls}`;
    el.hidden = false;
  }

  function hideSimFeedback(el) {
    if (el) el.hidden = true;
  }

  function resetSimulationResultsUi() {
    state.simulation = { hasResult: false, isStale: false, lastResult: null };
    if (simResultsPanel) simResultsPanel.classList.remove("sim-stale");
    if (simResultsBody) simResultsBody.hidden = true;
    if (simFareComparisonTbody) simFareComparisonTbody.innerHTML = "";
    refreshSaveJourneyButtonState();
    if (simResultsBadge) {
      simResultsBadge.textContent = "Awaiting Scenario";
      simResultsBadge.className = "badge badge-neutral";
    }
    if (simResultsSubtitle) {
      simResultsSubtitle.textContent =
        "Select traffic, weather, and demand conditions and click Run Simulation to compare against baseline.";
    }
    hideSimFeedback(simStatusBanner);
    hideSimFeedback(simFeedback);
  }

  function markSimulationStale(message) {
    if (!state.simulation.hasResult) return;
    state.simulation.isStale = true;
    const notice =
      message || "Scenario inputs changed — click Run Simulation to update results.";
    if (simResultsPanel) simResultsPanel.classList.add("sim-stale");
    if (simResultsBadge) {
      simResultsBadge.textContent = "Update Needed";
      simResultsBadge.className = "badge badge-neutral";
    }
    showSimFeedback(simStatusBanner, notice, "warning");
    showSimFeedback(simFeedback, notice, "warning");
    refreshSaveJourneyButtonState();
  }

  async function syncSimulationAfterContextChange() {
    if (!state.simulation.hasResult) return;
    if (state.simulation.isStale) {
      markSimulationStale(
        "Route or vehicle changed alongside pending scenario edits — click Run Simulation to update."
      );
    } else {
      await runSimulation();
    }
  }

  function formatRecShort(recObj, isFastest) {
    if (!recObj) return "--";
    if (isFastest) {
      return `${recObj.route_name} (${formatDuration(recObj.duration_minutes)})`;
    }
    const prefix = recObj.is_tied && Array.isArray(recObj.tied_options)
      ? recObj.tied_options.map((t) => t.provider_name).join("/")
      : recObj.provider_name;
    return `${prefix} via ${recObj.route_name} — ${formatInr(recObj.estimated_fare)}`;
  }

  function renderSimulationResults(data) {
    if (!data || !data.comparison_summary) return;
    state.simulation = { hasResult: true, isStale: false, lastResult: data };

    if (simResultsPanel) simResultsPanel.classList.remove("sim-stale");
    hideSimFeedback(simStatusBanner);
    hideSimFeedback(simFeedback);

    const summary = data.comparison_summary;
    const scenario = data.scenario || {};
    const mult = data.multipliers || {};

    if (simResultsBadge) {
      simResultsBadge.textContent = scenario.is_baseline ? "Baseline" : "Simulated";
      simResultsBadge.className = scenario.is_baseline
        ? "badge badge-neutral"
        : "badge badge-accent";
    }
    if (simResultsSubtitle) {
      simResultsSubtitle.textContent =
        `${scenario.traffic_label} traffic · ${scenario.weather_label} weather · ` +
        `${Number(scenario.demand_multiplier || 1.0).toFixed(1)}x demand (${summary.active_route_name})`;
    }

    if (simBaselineDuration) {
      simBaselineDuration.textContent = formatDuration(summary.baseline_duration_minutes);
    }
    if (simSimulatedDuration) {
      simSimulatedDuration.textContent = formatDuration(summary.simulated_duration_minutes);
    }
    if (simDurationMultipliersMeta) {
      simDurationMultipliersMeta.textContent =
        `${Number(mult.traffic_multiplier || 1.0).toFixed(2)}x × ` +
        `${Number(mult.weather_multiplier || 1.0).toFixed(2)}x`;
    }
    if (simAdditionalDelay) {
      simAdditionalDelay.textContent = formatDurationDelta(summary.additional_delay_minutes);
    }
    if (simDelayPercent) {
      simDelayPercent.textContent = `+${Number(summary.delay_percentage).toFixed(1)}%`;
    }
    if (simImpactSummary) {
      simImpactSummary.textContent = summary.impact_summary || "";
    }

    if (simFareComparisonTbody) {
      simFareComparisonTbody.innerHTML = "";
      const deltas = Array.isArray(summary.provider_fare_deltas)
        ? summary.provider_fare_deltas
        : [];
      deltas.forEach((row) => {
        const tr = document.createElement("tr");
        const deltaText =
          row.fare_difference >= 0
            ? `+${formatInr(row.fare_difference)} (+${Number(row.fare_change_percentage).toFixed(1)}%)`
            : `${formatInr(row.fare_difference)} (${Number(row.fare_change_percentage).toFixed(1)}%)`;

        const vals = [
          row.provider_model_label,
          row.vehicle_name,
          formatInr(row.baseline_fare),
          formatInr(row.simulated_fare),
          deltaText,
        ];
        vals.forEach((val, idx) => {
          const td = document.createElement("td");
          td.textContent = val;
          if (idx === 3) td.className = "col-final";
          tr.appendChild(td);
        });
        simFareComparisonTbody.appendChild(tr);
      });
    }

    const baseRec = data.baseline_recommendations || {};
    const simRec = data.simulated_recommendations || {};
    if (simRecCheapestBase) {
      simRecCheapestBase.textContent = `Baseline: ${formatRecShort(baseRec.cheapest, false)}`;
    }
    if (simRecCheapestSim) {
      simRecCheapestSim.textContent = `Simulated: ${formatRecShort(simRec.cheapest, false)}`;
    }
    if (simRecFastestBase) {
      simRecFastestBase.textContent = `Baseline: ${formatRecShort(baseRec.fastest, true)}`;
    }
    if (simRecFastestSim) {
      simRecFastestSim.textContent = `Simulated: ${formatRecShort(simRec.fastest, true)}`;
    }
    if (simRecBestBase) {
      const baseScore = baseRec.best_overall?.scores?.weighted_score;
      simRecBestBase.textContent =
        `Baseline: ${formatRecShort(baseRec.best_overall, false)}` +
        (baseScore !== undefined ? ` (Score ${Number(baseScore).toFixed(4)})` : "");
    }
    if (simRecBestSim) {
      const simScore = simRec.best_overall?.scores?.weighted_score;
      simRecBestSim.textContent =
        `Simulated: ${formatRecShort(simRec.best_overall, false)}` +
        (simScore !== undefined ? ` (Score ${Number(simScore).toFixed(4)})` : "");
    }

    if (simResultsBody) simResultsBody.hidden = false;
    state.saveSubmissionToken = createSubmissionToken();
    if (state.savedFingerprint !== buildCurrentComparisonFingerprint()) {
      hideSaveJourneyFeedback();
    }
    refreshSaveJourneyButtonState();
    if (typeof window.syncRideCompareAiContext === "function") {
      window.syncRideCompareAiContext();
    }
  }

  async function runSimulation() {
    if (!Array.isArray(state.routes) || !state.routes.length) {
      showSimFeedback(
        simStatusBanner,
        "Please select pickup and destination locations and compute a route first.",
        "error"
      );
      return;
    }

    const validatedDemand = readValidatedDemandMultiplier();
    if (validatedDemand === null) {
      showSimFeedback(simStatusBanner, "Demand multiplier must be between 1.0 and 2.0.", "error");
      return;
    }
    syncDemandMultiplierUi(validatedDemand);

    const traffic = simTrafficSelect ? simTrafficSelect.value : "normal";
    const weather = simWeatherSelect ? simWeatherSelect.value : "clear";

    if (simRunBtn) simRunBtn.disabled = true;
    if (simRunLabel) simRunLabel.textContent = "Running Simulation...";
    showSimFeedback(simStatusBanner, "Running dynamic scenario simulation...", "info");

    const routeCandidates = state.routes.map((route, idx) => ({
      route_index: idx,
      route_name: route.summary || (idx === 0 ? "Primary Route" : `Alternative ${idx}`),
      distance_km: route.distance_km,
      duration_minutes: route.duration_minutes,
    }));

    try {
      const simPayload = {
        routes: routeCandidates,
        vehicle: getSelectedVehicleId(),
        traffic,
        weather,
        demand_multiplier: validatedDemand,
        selected_route_index: state.activeRouteIndex,
      };
      if (state.pickup) simPayload.pickup = buildPlaceGeoPayload(state.pickup, false);
      if (state.destination) simPayload.destination = buildPlaceGeoPayload(state.destination, false);

      const response = await fetch("/api/simulate", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify(simPayload),
      });
      const data = await response.json();
      if (!response.ok || data.status !== "success") {
        throw new Error(data.message || `Simulation failed (HTTP ${response.status}).`);
      }
      renderSimulationResults(data);
      if (typeof window.refreshRideCompareAiInsights === "function") {
        window.refreshRideCompareAiInsights();
      }
    } catch (error) {
      showSimFeedback(simStatusBanner, error.message || "Unable to run scenario simulation.", "error");
      showSimFeedback(simFeedback, error.message || "Unable to run scenario simulation.", "error");
    } finally {
      if (simRunBtn) simRunBtn.disabled = false;
      if (simRunLabel) simRunLabel.textContent = "Run Simulation";
    }
  }

  async function resetSimulationToBaseline() {
    if (simTrafficSelect) simTrafficSelect.value = "normal";
    if (simWeatherSelect) simWeatherSelect.value = "clear";
    syncDemandMultiplierUi(1.0);

    if (state.routes.length > 0) {
      const activeRoute = state.routes[state.activeRouteIndex];
      showFormFeedback(formatRouteFeedback(activeRoute, state.activeRouteIndex), "info");
      await Promise.all([compareFaresForActiveRoute(), recommendForAvailableRoutes()]);
      await runSimulation();
    } else {
      resetSimulationResultsUi();
    }
  }

  /* -------------------------------------------------------
     Wire Compare Page Controls
  ------------------------------------------------------- */
  if (compareForm) {
    const pickupStatusEl = document.getElementById("pickup-status");
    const destStatusEl = document.getElementById("destination-status");

    createLocationAutocomplete({
      input: pickupInput,
      listEl: document.getElementById("pickup-suggestions"),
      spinnerEl: document.getElementById("pickup-spinner"),
      statusEl: pickupStatusEl,
      key: "pickup",
    });

    createLocationAutocomplete({
      input: destinationInput,
      listEl: document.getElementById("destination-suggestions"),
      spinnerEl: document.getElementById("destination-spinner"),
      statusEl: destStatusEl,
      key: "destination",
    });

    if (swapBtn && pickupInput && destinationInput) {
      swapBtn.addEventListener("click", () => {
        const tempText = pickupInput.value;
        pickupInput.value = destinationInput.value;
        destinationInput.value = tempText;

        const tempLoc = state.pickup;
        state.pickup = state.destination;
        state.destination = tempLoc;

        if (state.autocompleteErrors) {
          const tempErr = state.autocompleteErrors.pickup;
          state.autocompleteErrors.pickup = state.autocompleteErrors.destination;
          state.autocompleteErrors.destination = tempErr;
        }
        hideFormFeedback();

        if (state.pickup) {
          setStatusHint(
            pickupStatusEl,
            `Selected (${state.pickup.latitude.toFixed(4)}, ${state.pickup.longitude.toFixed(4)})`,
            "selected"
          );
        } else {
          setStatusHint(
            pickupStatusEl,
            `Type at least ${MIN_AUTOCOMPLETE_CHARS} characters and select a location.`,
            "default"
          );
        }

        if (state.destination) {
          setStatusHint(
            destStatusEl,
            `Selected (${state.destination.latitude.toFixed(4)}, ${state.destination.longitude.toFixed(4)})`,
            "selected"
          );
        } else {
          setStatusHint(
            destStatusEl,
            `Type at least ${MIN_AUTOCOMPLETE_CHARS} characters and select a location.`,
            "default"
          );
        }

        if (state.pickup && state.destination) {
          calculateRoute();
        }
      });
    }

    compareForm.addEventListener("submit", (event) => {
      event.preventDefault();
      calculateRoute();
    });

    const vehicleRadios = compareForm.querySelectorAll('input[name="vehicle"]');
    vehicleRadios.forEach((radio) => {
      radio.addEventListener("change", () => {
        if (state.routes.length > 0) {
          const activeRoute = state.routes[state.activeRouteIndex];
          showFormFeedback(formatRouteFeedback(activeRoute, state.activeRouteIndex), "info");
          compareFaresForActiveRoute();
          recommendForAvailableRoutes();
          syncSimulationAfterContextChange();
          if (typeof window.refreshRideCompareAiInsights === "function") {
            window.refreshRideCompareAiInsights();
          }
        }
      });
    });

    if (demandRangeInput && demandNumberInput) {
      demandRangeInput.addEventListener("input", () => {
        syncDemandMultiplierUi(demandRangeInput.value);
        markSimulationStale();
        if (state.routes.length > 0) {
          compareFaresForActiveRoute();
          recommendForAvailableRoutes();
        }
      });

      demandNumberInput.addEventListener("change", () => {
        const validated = readValidatedDemandMultiplier();
        if (validated === null) {
          showFareFeedback("Demand multiplier must be between 1.0 and 2.0.", "error");
          return;
        }
        syncDemandMultiplierUi(validated);
        markSimulationStale();
        if (state.routes.length > 0) {
          const activeRoute = state.routes[state.activeRouteIndex];
          showFormFeedback(formatRouteFeedback(activeRoute, state.activeRouteIndex), "info");
          compareFaresForActiveRoute();
          recommendForAvailableRoutes();
        }
      });
    }

    if (simTrafficSelect) {
      simTrafficSelect.addEventListener("change", () => {
        markSimulationStale();
      });
    }
    if (simWeatherSelect) {
      simWeatherSelect.addEventListener("change", () => {
        markSimulationStale();
      });
    }
    if (simRunBtn) {
      simRunBtn.addEventListener("click", () => {
        runSimulation();
      });
    }
    if (simResetBtn) {
      simResetBtn.addEventListener("click", () => {
        resetSimulationToBaseline();
      });
    }
    if (saveJourneyBtn) {
      saveJourneyBtn.addEventListener("click", () => {
        saveCurrentJourney();
      });
    }
    if (modeLiveBtn) {
      modeLiveBtn.addEventListener("click", () => {
        setActiveMode("live");
      });
    }
    if (modeDemoBtn) {
      modeDemoBtn.addEventListener("click", () => {
        setActiveMode("demo");
      });
    }
    if (demoFallbackSwitchBtn) {
      demoFallbackSwitchBtn.addEventListener("click", () => {
        setActiveMode("demo");
      });
    }
    const heroDemoCtaBtn = document.getElementById("hero-demo-cta");
    if (heroDemoCtaBtn) {
      heroDemoCtaBtn.addEventListener("click", () => {
        setActiveMode("demo");
        const ws = document.getElementById("compare-workspace");
        if (ws && typeof ws.scrollIntoView === "function") {
          ws.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      });
    }
    const heroCompareCta = document.getElementById("hero-compare-cta");
    if (heroCompareCta) {
      heroCompareCta.addEventListener("click", (event) => {
        const ws = document.getElementById("compare-workspace");
        if (ws && typeof ws.scrollIntoView === "function") {
          event.preventDefault();
          ws.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      });
    }
    if (demoJourneySelect && demoJourneyHint) {
      demoJourneySelect.addEventListener("change", () => {
        const match = state.demoJourneys.find((j) => j.demo_id === demoJourneySelect.value);
        if (match) {
          const elig =
            match.vehicle_feasibility && Array.isArray(match.vehicle_feasibility.eligible_vehicles)
              ? match.vehicle_feasibility.eligible_vehicles.map((v) => v.toUpperCase()).join(", ")
              : "";
          demoJourneyHint.textContent = `${match.category}${elig ? ` · Eligible: ${elig}` : ""}`;
        }
      });
    }
    if (state.activeMode === "demo") {
      setActiveMode("demo");
    }
    refreshSaveJourneyButtonState();
  }

  /* -------------------------------------------------------
     Milestone 8: Save Journey Helpers (POST /api/history)
  ------------------------------------------------------- */
  function createSubmissionToken() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return `rc-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  }

  function showSaveJourneyFeedback(message, variant) {
    if (!saveJourneyFeedback) return;
    saveJourneyFeedback.textContent = message;
    let cls = "alert-info";
    if (variant === "error") cls = "alert-error";
    if (variant === "warning") cls = "alert-warning";
    if (variant === "success") cls = "alert-success";
    saveJourneyFeedback.className = `alert-box ${cls}`;
    saveJourneyFeedback.hidden = false;
  }

  function hideSaveJourneyFeedback() {
    if (saveJourneyFeedback) saveJourneyFeedback.hidden = true;
  }

  function buildCurrentComparisonFingerprint() {
    if (!state.routes.length || !state.lastComparison) return null;
    const pickupName = state.pickup
      ? state.pickup.display_name || state.pickup.name || ""
      : (pickupInput && pickupInput.value ? pickupInput.value.trim() : "");
    const destName = state.destination
      ? state.destination.display_name || state.destination.name || ""
      : (destinationInput && destinationInput.value ? destinationInput.value.trim() : "");
    const vehicle = getSelectedVehicleId();
    const demand = Number(state.demandMultiplier || 1.0).toFixed(2);
    const simKey =
      state.simulation && state.simulation.hasResult && !state.simulation.isStale && state.simulation.lastResult
        ? `${state.simulation.lastResult.scenario?.traffic || ""}|${state.simulation.lastResult.scenario?.weather || ""}|${Number(state.simulation.lastResult.scenario?.demand_multiplier || demand).toFixed(2)}`
        : "baseline";
    return `${pickupName}|${destName}|${state.activeRouteIndex}|${vehicle}|${demand}|${simKey}`;
  }

  function refreshSaveJourneyButtonState() {
    if (!saveJourneyBtn) return;
    if (state.activeMode === "demo") {
      saveJourneyBtn.disabled = true;
      if (saveJourneyLabel) saveJourneyLabel.textContent = "Demo Mode (Not Saved)";
      return;
    }
    const hasValidComparison =
      Array.isArray(state.routes) &&
      state.routes.length > 0 &&
      Boolean(state.lastComparison);

    if (!hasValidComparison) {
      saveJourneyBtn.disabled = true;
      if (saveJourneyLabel) saveJourneyLabel.textContent = "Save Journey";
      return;
    }

    if (state.isSavingJourney) {
      saveJourneyBtn.disabled = true;
      if (saveJourneyLabel) saveJourneyLabel.textContent = "Saving...";
      return;
    }

    const currentFp = buildCurrentComparisonFingerprint();
    if (state.savedFingerprint && currentFp && state.savedFingerprint === currentFp) {
      saveJourneyBtn.disabled = true;
      if (saveJourneyLabel) saveJourneyLabel.textContent = "Saved";
      return;
    }

    saveJourneyBtn.disabled = false;
    if (saveJourneyLabel) saveJourneyLabel.textContent = "Save Journey";
  }

  async function saveCurrentJourney() {
    if (state.activeMode === "demo") {
      showSaveJourneyFeedback(
        "Offline Demo Mode journeys are illustrative exhibition samples and are intentionally isolated from SQLite Journey History.",
        "warning"
      );
      refreshSaveJourneyButtonState();
      return;
    }

    if (!state.routes.length || !state.lastComparison) {
      showSaveJourneyFeedback(
        "Complete a route and fare comparison before saving a journey.",
        "error"
      );
      return;
    }

    if (state.simulation && state.simulation.hasResult && state.simulation.isStale) {
      showSaveJourneyFeedback(
        "Scenario inputs changed — click Run Simulation or Reset to Baseline before saving so stale simulation results are not stored.",
        "warning"
      );
      return;
    }

    const pickupLabel = state.pickup
      ? state.pickup.display_name || state.pickup.name
      : (pickupInput ? pickupInput.value.trim() : "");
    const destLabel = state.destination
      ? state.destination.display_name || state.destination.name
      : (destinationInput ? destinationInput.value.trim() : "");

    if (!pickupLabel || !destLabel) {
      showSaveJourneyFeedback("Pickup and destination names are required to save.", "error");
      return;
    }

    const activeFingerprint = buildCurrentComparisonFingerprint();
    if (state.savedFingerprint && activeFingerprint && state.savedFingerprint === activeFingerprint) {
      showSaveJourneyFeedback("This comparison has already been saved.", "info");
      refreshSaveJourneyButtonState();
      return;
    }

    if (!state.saveSubmissionToken) {
      state.saveSubmissionToken = createSubmissionToken();
    }

    const routeCandidates = state.routes.map((route, idx) => ({
      route_index: idx,
      route_name: route.summary || (idx === 0 ? "Primary Route" : `Alternative ${idx}`),
      summary: route.summary || null,
      distance_km: route.distance_km,
      duration_minutes: route.duration_minutes,
    }));

    const payload = {
      submission_token: state.saveSubmissionToken,
      pickup: buildPlaceGeoPayload(state.pickup, true) || {
        name: pickupLabel,
        latitude: null,
        longitude: null,
      },
      destination: buildPlaceGeoPayload(state.destination, true) || {
        name: destLabel,
        latitude: null,
        longitude: null,
      },
      routes: routeCandidates,
      selected_route_index: state.activeRouteIndex,
      vehicle: getSelectedVehicleId(),
      demand_multiplier: state.demandMultiplier,
    };

    if (
      state.simulation &&
      state.simulation.hasResult &&
      !state.simulation.isStale &&
      state.simulation.lastResult &&
      state.simulation.lastResult.scenario
    ) {
      const scen = state.simulation.lastResult.scenario;
      payload.simulation = {
        traffic: scen.traffic,
        weather: scen.weather,
        demand_multiplier: scen.demand_multiplier,
        is_stale: false,
      };
    }

    state.isSavingJourney = true;
    refreshSaveJourneyButtonState();
    showSaveJourneyFeedback("Saving journey comparison to SQLite...", "info");

    try {
      const response = await fetch("/api/history", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (response.status === 409) {
        state.savedFingerprint = activeFingerprint;
        showSaveJourneyFeedback(
          data.message || "This comparison was already saved.",
          "warning"
        );
        return;
      }
      if (!response.ok || data.status !== "success") {
        throw new Error(data.message || `Save failed (HTTP ${response.status}).`);
      }

      state.savedFingerprint = activeFingerprint;
      const savedMsg = payload.simulation
        ? `Journey #${data.journey_id} and its associated scenario were saved to History.`
        : `Journey #${data.journey_id} was saved to History.`;
      showSaveJourneyFeedback(savedMsg, "success");
    } catch (error) {
      showSaveJourneyFeedback(error.message || "Unable to save journey.", "error");
    } finally {
      state.isSavingJourney = false;
      refreshSaveJourneyButtonState();
    }
  }

  /* -------------------------------------------------------
     Milestone 8: Journey History Page (/history)
  ------------------------------------------------------- */
  function formatIsoTimestamp(isoStr) {
    if (!isoStr) return "--";
    const parsed = new Date(isoStr);
    if (Number.isNaN(parsed.getTime())) return String(isoStr);
    return parsed.toLocaleString("en-IN", {
      dateStyle: "medium",
      timeStyle: "short",
    });
  }

  function showHistoryFeedback(message, variant) {
    if (!historyFeedback) return;
    historyFeedback.textContent = message;
    let cls = "alert-info";
    if (variant === "error") cls = "alert-error";
    if (variant === "success") cls = "alert-success";
    historyFeedback.className = `alert-box ${cls}`;
    historyFeedback.hidden = false;
  }

  function hideHistoryFeedback() {
    if (historyFeedback) historyFeedback.hidden = true;
  }

  function renderRecommendationText(recObj, type) {
    if (!recObj) return "N/A";
    if (type === "fastest") {
      return `${recObj.route_name || "Route"} (${formatDuration(recObj.duration_minutes)})`;
    }
    const providerLabel = recObj.is_tied && Array.isArray(recObj.tied_options)
      ? recObj.tied_options.map((t) => t.provider_name).join("/")
      : recObj.provider_name || recObj.provider || "N/A";
    return `${providerLabel} · ${formatInr(recObj.estimated_fare)}`;
  }

  function createEl(tag, className, textValue) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (textValue !== undefined && textValue !== null) {
      el.textContent = String(textValue);
    }
    return el;
  }

  function renderHistoryDetail(journey) {
    if (!historyDetailPanel || !historyDetailBody) return;
    historyDetailBody.innerHTML = "";
    if (historyDetailSubtitle) {
      historyDetailSubtitle.textContent =
        `Journey #${journey.id} · Saved ${formatIsoTimestamp(journey.created_at)}`;
    }

    const summaryGrid = createEl("div", "detail-summary-grid");
    const items = [
      ["Pickup", journey.pickup_name],
      ["Destination", journey.destination_name],
      ["Selected Route", `${journey.route_name} (${Number(journey.distance_km).toFixed(2)} km, ${formatDuration(journey.baseline_duration_minutes)})`],
      ["Vehicle & Demand", `${journey.vehicle_name || journey.selected_vehicle} · ${Number(journey.demand_multiplier || 1.0).toFixed(1)}x demand`],
      ["Model Version", journey.fare_model_version || "m4-v1"],
      ["Disclaimer", "Model-based estimates, not live provider quotes."],
    ];
    items.forEach(([lbl, val]) => {
      const box = createEl("div", "detail-summary-item");
      box.appendChild(createEl("span", "detail-summary-label", lbl));
      box.appendChild(createEl("strong", "detail-summary-value", val));
      summaryGrid.appendChild(box);
    });
    historyDetailBody.appendChild(summaryGrid);

    const fares = Array.isArray(journey.fare_results) ? journey.fare_results : [];
    const selectedFares = fares.filter((f) => f.is_selected_vehicle);
    if (selectedFares.length) {
      historyDetailBody.appendChild(
        createEl("h4", "detail-section-title", `Baseline Provider Fare Estimates (${journey.vehicle_name || journey.selected_vehicle})`)
      );
      const wrap = createEl("div", "table-scroll");
      const table = createEl("table", "combinations-table");
      table.innerHTML =
        "<thead><tr><th>Provider Model</th><th>Base</th><th>Distance</th><th>Time</th><th>Demand</th><th>Final Est. Fare</th></tr></thead>";
      const tbody = document.createElement("tbody");
      selectedFares.forEach((f) => {
        const tr = document.createElement("tr");
        [
          f.provider_model_label || f.provider,
          formatInr(f.base_fare),
          formatInr(f.distance_charge),
          formatInr(f.time_charge),
          `+${formatInr(f.demand_adjustment)}`,
          formatInr(f.final_fare),
        ].forEach((cellVal, idx) => {
          const td = document.createElement("td");
          td.textContent = cellVal;
          if (idx === 5) td.className = "col-final";
          tr.appendChild(td);
        });
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      wrap.appendChild(table);
      historyDetailBody.appendChild(wrap);
    }

    const recs = journey.recommendations || {};
    historyDetailBody.appendChild(createEl("h4", "detail-section-title", "Saved Recommendations"));
    const recRow = createEl("div", "detail-rec-grid");
    [
      ["Cheapest Ride", recs.cheapest, "cheapest"],
      ["Fastest Route", recs.fastest, "fastest"],
      ["Best Overall", recs.best_overall, "best"],
    ].forEach(([title, obj, kind]) => {
      const card = createEl("div", "detail-rec-card");
      card.appendChild(createEl("span", "detail-summary-label", title));
      card.appendChild(createEl("strong", "detail-summary-value", renderRecommendationText(obj, kind)));
      if (obj && obj.explanation) {
        card.appendChild(createEl("p", "detail-rec-explain", obj.explanation));
      }
      recRow.appendChild(card);
    });
    historyDetailBody.appendChild(recRow);

    const scenarios = Array.isArray(journey.scenarios) ? journey.scenarios : [];
    if (scenarios.length) {
      historyDetailBody.appendChild(
        createEl("h4", "detail-section-title", `Associated Simulation Scenarios (${scenarios.length})`)
      );
      scenarios.forEach((sc) => {
        const scBox = createEl("div", "detail-scenario-box");
        const header = createEl(
          "div",
          "detail-scenario-header",
          `${String(sc.traffic_condition).toUpperCase()} traffic · ${String(sc.weather_condition).toUpperCase()} weather · ${Number(sc.demand_multiplier).toFixed(1)}x demand`
        );
        const meta = createEl(
          "p",
          "detail-scenario-meta",
          `Baseline ${formatDuration(sc.baseline_duration_minutes)} -> Simulated ${formatDuration(sc.simulated_duration_minutes)} (${formatDurationDelta(sc.additional_delay_minutes)} / +${Number(sc.delay_percentage).toFixed(1)}%)`
        );
        scBox.appendChild(header);
        scBox.appendChild(meta);

        const scFares = Array.isArray(sc.simulated_fares) ? sc.simulated_fares : [];
        if (scFares.length) {
          const pills = createEl("div", "history-fare-chips");
          scFares.forEach((sf) => {
            pills.appendChild(
              createEl("span", "history-fare-chip", `${sf.provider_name || sf.provider}: ${formatInr(sf.final_fare)}`)
            );
          });
          scBox.appendChild(pills);
        }
        historyDetailBody.appendChild(scBox);
      });
    }

    historyDetailPanel.hidden = false;
  }

  async function inspectHistoryJourney(journeyId) {
    hideHistoryFeedback();
    try {
      const response = await fetch(`/api/history/${journeyId}`, {
        headers: { Accept: "application/json" },
      });
      const data = await response.json();
      if (!response.ok || data.status !== "success") {
        throw new Error(data.message || `Unable to load journey #${journeyId}.`);
      }
      renderHistoryDetail(data.journey);
    } catch (error) {
      showHistoryFeedback(error.message || "Failed to load journey details.", "error");
    }
  }

  async function loadJourneyHistory() {
    if (!historyList) return;
    hideHistoryFeedback();
    if (historyLoading) historyLoading.hidden = false;
    if (historyEmptyState) historyEmptyState.hidden = true;
    historyList.innerHTML = "";

    const params = new URLSearchParams();
    const qVal = historySearchInput ? historySearchInput.value.trim() : "";
    const vehicleVal = historyVehicleFilter ? historyVehicleFilter.value : "";
    if (qVal) params.set("q", qVal);
    if (vehicleVal) params.set("vehicle", vehicleVal);

    try {
      const qs = params.toString();
      const response = await fetch(`/api/history${qs ? `?${qs}` : ""}`, {
        headers: { Accept: "application/json" },
      });
      const data = await response.json();
      if (!response.ok || data.status !== "success") {
        throw new Error(data.message || "Unable to fetch journey history.");
      }

      const journeys = Array.isArray(data.journeys) ? data.journeys : [];
      if (historyCountBadge) {
        const total = typeof data.total === "number" ? data.total : journeys.length;
        historyCountBadge.textContent = `${total} saved`;
      }

      if (!journeys.length) {
        if (historyEmptyState) historyEmptyState.hidden = false;
        return;
      }

      journeys.forEach((j) => {
        const card = createEl("article", "history-card");
        card.setAttribute("data-journey-id", String(j.id));

        const top = createEl("div", "history-card-top");
        const titleWrap = createEl("div", "history-card-title-wrap");
        titleWrap.appendChild(createEl("h4", "history-card-route", `${j.pickup_name} → ${j.destination_name}`));
        const metaRow = createEl("div", "history-card-meta");
        metaRow.appendChild(createEl("span", null, formatIsoTimestamp(j.created_at)));
        metaRow.appendChild(createEl("span", "history-meta-badge", j.route_name));
        metaRow.appendChild(
          createEl(
            "span",
            null,
            `${Number(j.distance_km).toFixed(2)} km · ${formatDuration(j.baseline_duration_minutes)} baseline`
          )
        );
        const vehicleDisplay =
          j.vehicle_name ||
          (j.selected_vehicle
            ? `${j.selected_vehicle.charAt(0).toUpperCase()}${j.selected_vehicle.slice(1)}`
            : "Vehicle");
        metaRow.appendChild(
          createEl(
            "span",
            "history-meta-badge",
            `${vehicleDisplay} · ${Number(j.demand_multiplier || 1.0).toFixed(1)}x demand`
          )
        );
        titleWrap.appendChild(metaRow);
        top.appendChild(titleWrap);

        const actions = createEl("div", "history-card-actions");
        if (j.scenario_count > 0) {
          actions.appendChild(
            createEl("span", "badge badge-accent", `${j.scenario_count} scenario${j.scenario_count > 1 ? "s" : ""}`)
          );
        }
        const inspectBtn = createEl("button", "btn-outline-animated btn-sm", "Inspect Details");
        inspectBtn.type = "button";
        inspectBtn.addEventListener("click", () => inspectHistoryJourney(j.id));
        actions.appendChild(inspectBtn);
        top.appendChild(actions);
        card.appendChild(top);

        const faresSection = createEl("div", "history-section-block");
        faresSection.appendChild(
          createEl("span", "history-section-label", `Model Fare Estimates (${vehicleDisplay})`)
        );
        const chips = createEl("div", "history-fare-chips");
        (Array.isArray(j.provider_fares) ? j.provider_fares : []).forEach((f) => {
          const chip = createEl("div", "history-fare-chip");
          chip.appendChild(createEl("span", "history-fare-chip-provider", f.provider_name || f.provider));
          chip.appendChild(
            createEl("span", "history-fare-chip-value", `${formatInr(f.final_fare)} (est.)`)
          );
          chips.appendChild(chip);
        });
        faresSection.appendChild(chips);
        card.appendChild(faresSection);

        const recSection = createEl("div", "history-section-block");
        recSection.appendChild(createEl("span", "history-section-label", "Saved Recommendations"));
        const recSummary = createEl("div", "history-rec-summary");
        [
          ["Cheapest Ride", renderRecommendationText(j.cheapest, "cheapest")],
          ["Fastest Route", renderRecommendationText(j.fastest, "fastest")],
          ["Best Overall", renderRecommendationText(j.best_overall, "best")],
        ].forEach(([labelText, valueText]) => {
          const recItem = createEl("div", "history-rec-item");
          recItem.appendChild(createEl("span", "history-rec-label", labelText));
          recItem.appendChild(createEl("strong", "history-rec-value", valueText));
          recSummary.appendChild(recItem);
        });
        recSection.appendChild(recSummary);
        card.appendChild(recSection);

        historyList.appendChild(card);
      });
    } catch (error) {
      showHistoryFeedback(error.message || "Error loading saved journeys.", "error");
    } finally {
      if (historyLoading) historyLoading.hidden = true;
    }
  }

  if (historyList) {
    let searchTimer = null;
    if (historyRefreshBtn) {
      historyRefreshBtn.addEventListener("click", () => loadJourneyHistory());
    }
    if (historySearchInput) {
      historySearchInput.addEventListener("input", () => {
        if (searchTimer) clearTimeout(searchTimer);
        searchTimer = setTimeout(() => loadJourneyHistory(), 250);
      });
    }
    if (historyVehicleFilter) {
      historyVehicleFilter.addEventListener("change", () => loadJourneyHistory());
    }
    if (historyDetailCloseBtn && historyDetailPanel) {
      historyDetailCloseBtn.addEventListener("click", () => {
        historyDetailPanel.hidden = true;
      });
    }
    loadJourneyHistory();
  }

  /* -------------------------------------------------------
     Milestone 8: Analytics Dashboard (/analytics)
  ------------------------------------------------------- */
  function showAnalyticsFeedback(message, variant) {
    if (!analyticsFeedback) return;
    analyticsFeedback.textContent = message;
    analyticsFeedback.className = `alert-box ${variant === "error" ? "alert-error" : "alert-info"}`;
    analyticsFeedback.hidden = false;
  }

  function hideAnalyticsFeedback() {
    if (analyticsFeedback) analyticsFeedback.hidden = true;
  }

  function destroyAnalyticsCharts() {
    Object.keys(state.charts).forEach((key) => {
      if (state.charts[key] && typeof state.charts[key].destroy === "function") {
        state.charts[key].destroy();
      }
      delete state.charts[key];
    });
    if (providerCategoryStatus) providerCategoryStatus.innerHTML = "";
    if (trendsSingleDateNote) {
      trendsSingleDateNote.hidden = true;
      trendsSingleDateNote.textContent = "";
    }
  }

  function renderAnalyticsCharts(data) {
    destroyAnalyticsCharts();
    if (providerCategoryStatus) providerCategoryStatus.innerHTML = "";
    if (trendsSingleDateNote) {
      trendsSingleDateNote.hidden = true;
      trendsSingleDateNote.textContent = "";
    }

    const categories = Array.isArray(data.provider_averages_by_vehicle)
      ? data.provider_averages_by_vehicle
      : [];
    if (providerCategoryStatus && categories.length) {
      categories.forEach((cat) => {
        const pill = createEl(
          "span",
          cat.has_data ? "analytics-category-pill" : "analytics-category-pill is-empty",
          cat.has_data
            ? `${cat.vehicle_name}: ${cat.journey_count} saved`
            : `${cat.vehicle_name}: No saved records`
        );
        providerCategoryStatus.appendChild(pill);
      });
    }

    if (typeof window.Chart !== "function") {
      showAnalyticsFeedback(
        "Chart.js could not be loaded (check internet connection). Summary metrics above are still live from SQLite.",
        "info"
      );
      return;
    }

    if (providerAveragesChartCanvas && categories.length) {
      const providerDefs = [
        { id: "uber", label: "Uber-inspired Model", color: "#0f294d" },
        { id: "ola", label: "Ola-inspired Model", color: "#2563eb" },
        { id: "rapido", label: "Rapido-inspired Model", color: "#38bdf8" },
      ];
      const categoryLabels = categories.map((cat) =>
        cat.has_data
          ? `${cat.vehicle_name} (${cat.journey_count})`
          : `${cat.vehicle_name} (No data)`
      );
      const datasets = providerDefs.map((pDef) => ({
        label: pDef.label,
        data: categories.map((cat) => {
          if (!cat.has_data || !Array.isArray(cat.providers)) return null;
          const match = cat.providers.find((p) => p.provider === pDef.id);
          return match ? match.average_fare : null;
        }),
        backgroundColor: pDef.color,
        borderRadius: 6,
        maxBarThickness: 42,
      }));

      state.charts.providerAverages = new window.Chart(providerAveragesChartCanvas, {
        type: "bar",
        data: {
          labels: categoryLabels,
          datasets,
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          layout: { padding: { top: 8, right: 8, left: 4, bottom: 4 } },
          plugins: {
            legend: {
              position: "bottom",
              labels: { boxWidth: 12, padding: 16, usePointStyle: true },
            },
            tooltip: {
              callbacks: {
                label(ctx) {
                  if (ctx.parsed.y === null || ctx.parsed.y === undefined) {
                    return `${ctx.dataset.label}: No saved records`;
                  }
                  const cat = categories[ctx.dataIndex];
                  const match = cat && cat.providers
                    ? cat.providers.find((p) => p.model_label === ctx.dataset.label)
                    : null;
                  const sampleText = match ? ` · n=${match.sample_count}` : "";
                  return `${ctx.dataset.label}: ₹${Number(ctx.parsed.y).toFixed(2)} avg (est.${sampleText})`;
                },
              },
            },
          },
          scales: {
            x: {
              grid: { display: false },
            },
            y: {
              beginAtZero: true,
              grid: { color: "#e2e8f0" },
              ticks: {
                callback(val) {
                  return `₹${val}`;
                },
              },
            },
          },
        },
      });
    }

    const vehicles = Array.isArray(data.vehicle_distribution) ? data.vehicle_distribution : [];
    const activeVehicles = vehicles.filter((v) => v.count > 0);
    if (vehicleDistributionChartCanvas && activeVehicles.length) {
      const colorByVehicle = { bike: "#0f294d", auto: "#2563eb", cab: "#38bdf8" };
      state.charts.vehicleDistribution = new window.Chart(vehicleDistributionChartCanvas, {
        type: "doughnut",
        data: {
          labels: activeVehicles.map((v) => `${v.vehicle_name}: ${v.count} (${v.percentage}%)`),
          datasets: [
            {
              data: activeVehicles.map((v) => v.count),
              backgroundColor: activeVehicles.map((v) => colorByVehicle[v.vehicle] || "#64748b"),
              borderWidth: 2,
              borderColor: "#ffffff",
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "60%",
          layout: { padding: { top: 8, right: 8, left: 8, bottom: 4 } },
          plugins: {
            legend: {
              position: "bottom",
              labels: { boxWidth: 12, padding: 14, usePointStyle: true },
            },
          },
        },
      });
    }

    const trends = Array.isArray(data.journey_trends) ? data.journey_trends : [];
    if (journeyTrendsChartCanvas && trends.length) {
      const isSingleDate = trends.length === 1;
      if (isSingleDate && trendsSingleDateNote) {
        const onlyDay = trends[0];
        trendsSingleDateNote.textContent =
          `Single recorded date (${onlyDay.date}): ${onlyDay.journey_count} saved journey` +
          `${onlyDay.journey_count === 1 ? "" : "s"}, average route distance ` +
          `${Number(onlyDay.average_distance_km).toFixed(2)} km. Multi-day trend lines appear automatically when journeys are saved across multiple dates.`;
        trendsSingleDateNote.hidden = false;
      }

      const maxCount = Math.max(...trends.map((t) => Number(t.journey_count) || 0), 1);
      state.charts.journeyTrends = new window.Chart(journeyTrendsChartCanvas, {
        type: isSingleDate ? "bar" : "line",
        data: {
          labels: trends.map((t) => t.date),
          datasets: isSingleDate
            ? [
                {
                  type: "bar",
                  label: "Saved Journeys",
                  data: trends.map((t) => t.journey_count),
                  backgroundColor: "rgba(37, 99, 235, 0.82)",
                  borderColor: "#1d4ed8",
                  borderRadius: 6,
                  maxBarThickness: 56,
                  yAxisID: "y",
                },
                {
                  type: "line",
                  label: "Avg Distance (km)",
                  data: trends.map((t) => t.average_distance_km),
                  borderColor: "#0f294d",
                  backgroundColor: "#0f294d",
                  pointRadius: 7,
                  pointHoverRadius: 9,
                  showLine: false,
                  yAxisID: "y1",
                },
              ]
            : [
                {
                  label: "Saved Journeys",
                  data: trends.map((t) => t.journey_count),
                  borderColor: "#2563eb",
                  backgroundColor: "rgba(37, 99, 235, 0.14)",
                  pointRadius: 4,
                  pointHoverRadius: 6,
                  tension: 0.25,
                  fill: true,
                  yAxisID: "y",
                },
                {
                  label: "Avg Distance (km)",
                  data: trends.map((t) => t.average_distance_km),
                  borderColor: "#0f294d",
                  backgroundColor: "rgba(15, 41, 77, 0.1)",
                  pointRadius: 4,
                  pointHoverRadius: 6,
                  tension: 0.25,
                  yAxisID: "y1",
                },
              ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          layout: { padding: { top: 8, right: 8, left: 4, bottom: 4 } },
          plugins: {
            legend: {
              position: "bottom",
              labels: { boxWidth: 12, padding: 16, usePointStyle: true },
            },
          },
          scales: {
            x: {
              offset: isSingleDate,
              grid: { display: false },
            },
            y: {
              beginAtZero: true,
              suggestedMax: maxCount + 1,
              ticks: { stepSize: 1, precision: 0 },
              grid: { color: "#e2e8f0" },
              title: { display: true, text: "Saved Journeys" },
            },
            y1: {
              beginAtZero: true,
              position: "right",
              grid: { drawOnChartArea: false },
              title: { display: true, text: "Avg Distance (km)" },
            },
          },
        },
      });
    }
  }

  async function loadAnalyticsDashboard() {
    if (!analyticsPanel) return;
    hideAnalyticsFeedback();
    if (analyticsLoading) analyticsLoading.hidden = false;

    try {
      const response = await fetch("/api/analytics", {
        headers: { Accept: "application/json" },
      });
      const data = await response.json();
      if (!response.ok || data.status !== "success") {
        throw new Error(data.message || "Unable to load analytics metrics.");
      }

      const summary = data.summary || {};
      const scenarios = data.scenario_summary || {};
      if (kpiTotalJourneys) kpiTotalJourneys.textContent = String(summary.total_journeys || 0);
      if (kpiScenariosMeta) {
        const scCount = scenarios.total_scenarios || 0;
        kpiScenariosMeta.textContent =
          `${scCount} linked simulation scenario${scCount === 1 ? "" : "s"} (not counted as journeys)`;
      }

      if (!data.has_data) {
        if (kpiAvgDistance) kpiAvgDistance.textContent = "--";
        if (kpiAvgDuration) kpiAvgDuration.textContent = "--";
        if (kpiAvgSavings) kpiAvgSavings.textContent = "--";
        if (kpiTotalSavings) kpiTotalSavings.textContent = "Comparable estimates only";
        if (kpiTopVehicle) kpiTopVehicle.textContent = "--";
        if (analyticsEmptyState) analyticsEmptyState.hidden = false;
        if (analyticsChartsGrid) analyticsChartsGrid.hidden = true;
        destroyAnalyticsCharts();
        return;
      }

      if (kpiAvgDistance) kpiAvgDistance.textContent = `${Number(summary.average_distance_km || 0).toFixed(2)} km`;
      if (kpiAvgDuration) {
        kpiAvgDuration.textContent =
          summary.average_baseline_duration_minutes !== null &&
          summary.average_baseline_duration_minutes !== undefined
            ? `Avg duration ${formatDuration(summary.average_baseline_duration_minutes)}`
            : "Avg duration --";
      }
      if (kpiAvgSavings) kpiAvgSavings.textContent = formatInr(summary.average_potential_savings_inr || 0);
      if (kpiTotalSavings) {
        kpiTotalSavings.textContent =
          `Total ${formatInr(summary.total_potential_savings_inr || 0)} across ${summary.comparable_journeys_count || 0} comparable journeys`;
      }
      const vehicles = Array.isArray(data.vehicle_distribution) ? data.vehicle_distribution : [];
      const sortedVehicles = [...vehicles].sort((a, b) => (b.count || 0) - (a.count || 0));
      if (kpiTopVehicle) {
        if (summary.top_vehicle_category && sortedVehicles.length) {
          kpiTopVehicle.textContent = `${summary.top_vehicle_category} (${sortedVehicles[0].percentage}%)`;
        } else if (sortedVehicles.length) {
          kpiTopVehicle.textContent = `${sortedVehicles[0].vehicle_name} (${sortedVehicles[0].percentage}%)`;
        }
      }

      if (analyticsEmptyState) analyticsEmptyState.hidden = true;
      if (analyticsChartsGrid) analyticsChartsGrid.hidden = false;
      renderAnalyticsCharts(data);
    } catch (error) {
      showAnalyticsFeedback(error.message || "Error loading analytics.", "error");
    } finally {
      if (analyticsLoading) analyticsLoading.hidden = true;
    }
  }

  if (analyticsPanel) {
    if (analyticsRefreshBtn) {
      analyticsRefreshBtn.addEventListener("click", () => loadAnalyticsDashboard());
    }
    loadAnalyticsDashboard();
  }

  /* -------------------------------------------------------
     Milestone 9: Research Lab, Reproducible Experiments & CSV Export
  ------------------------------------------------------- */
  const researchRoot = document.getElementById("research-lab-root");
  if (researchRoot) {
    const resRefreshAllBtn = document.getElementById("res-refresh-all-btn");
    const resOverviewFeedback = document.getElementById("res-overview-feedback");
    const resKpiExperiments = document.getElementById("res-kpi-experiments");
    const resKpiExperimentsMeta = document.getElementById("res-kpi-experiments-meta");
    const resKpiObservations = document.getElementById("res-kpi-observations");
    const resKpiObservationsMeta = document.getElementById("res-kpi-observations-meta");
    const resKpiJourneys = document.getElementById("res-kpi-journeys");
    const resKpiDuration = document.getElementById("res-kpi-duration");
    const resKpiDurationMeta = document.getElementById("res-kpi-duration-meta");

    const resConfigForm = document.getElementById("res-config-form");
    const resExpName = document.getElementById("res-exp-name");
    const resSelectAllJourneysBtn = document.getElementById("res-select-all-journeys-btn");
    const resClearJourneysBtn = document.getElementById("res-clear-journeys-btn");
    const resJourneysEmpty = document.getElementById("res-journeys-empty");
    const resJourneysChecklist = document.getElementById("res-journeys-checklist");
    const resVehiclesGroup = document.getElementById("res-vehicles-group");
    const resProvidersGroup = document.getElementById("res-providers-group");
    const resTrafficSelect = document.getElementById("res-traffic-select");
    const resWeatherSelect = document.getElementById("res-weather-select");
    const resDemandRange = document.getElementById("res-demand-range");
    const resDemandInput = document.getElementById("res-demand-input");
    const resDemandBadge = document.getElementById("res-demand-badge");
    const resConfigSummary = document.getElementById("res-config-summary");
    const resConfigFeedback = document.getElementById("res-config-feedback");
    const resCreateBtn = document.getElementById("res-create-btn");
    const resCreateRunBtn = document.getElementById("res-create-run-btn");
    const resCreateRunLabel = document.getElementById("res-create-run-label");

    const resHistoryTypeFilter = document.getElementById("res-history-type-filter");
    const resHistoryCountBadge = document.getElementById("res-history-count-badge");
    const resHistoryFeedback = document.getElementById("res-history-feedback");
    const resHistoryLoading = document.getElementById("res-history-loading");
    const resHistoryEmpty = document.getElementById("res-history-empty");
    const resExperimentsList = document.getElementById("res-experiments-list");

    const resActiveExpBadge = document.getElementById("res-active-exp-badge");
    const resSelectedEmpty = document.getElementById("res-selected-empty");
    const resSelectedDetail = document.getElementById("res-selected-detail");
    const resDetailTitle = document.getElementById("res-detail-title");
    const resDetailMeta = document.getElementById("res-detail-meta");
    const resDetailRerunBtn = document.getElementById("res-detail-rerun-btn");
    const resDetailExportResultsLink = document.getElementById("res-detail-export-results-link");
    const resDetailExportSummaryLink = document.getElementById("res-detail-export-summary-link");
    const resDetailWarnings = document.getElementById("res-detail-warnings");
    const resDetailRecs = document.getElementById("res-detail-recs");
    const resDetailTbody = document.getElementById("res-detail-tbody");

    const resAnalysisEmpty = document.getElementById("res-analysis-empty");
    const resAnalysisGrid = document.getElementById("res-analysis-grid");
    const resBaselineEmptyNote = document.getElementById("res-baseline-empty-note");
    const resBaselineChartCanvas = document.getElementById("res-baseline-chart");
    const resBaselineInsights = document.getElementById("res-baseline-insights");
    const resSimulatedEmptyNote = document.getElementById("res-simulated-empty-note");
    const resSimulatedChartCanvas = document.getElementById("res-simulated-chart");
    const resSimulatedInsights = document.getElementById("res-simulated-insights");

    const researchState = {
      savedJourneys: [],
      journeyCheckboxes: [],
      selectedExperimentId: null,
      charts: {},
    };

    function showResearchAlert(el, msg, variant) {
      if (!el) return;
      el.textContent = msg;
      el.className = `alert-box ${variant === "error" ? "alert-error" : "alert-info"}`;
      el.hidden = false;
    }

    function hideResearchAlert(el) {
      if (el) el.hidden = true;
    }

    function getCheckedValues(container, fallbackQuery) {
      if (container && typeof container.querySelectorAll === "function") {
        return Array.from(container.querySelectorAll('input[type="checkbox"]:checked')).map(
          (cb) => cb.value
        );
      }
      if (typeof document.querySelectorAll === "function") {
        return Array.from(document.querySelectorAll(`${fallbackQuery}:checked`)).map(
          (cb) => cb.value
        );
      }
      return [];
    }

    function getExperimentType() {
      if (resConfigForm && typeof resConfigForm.querySelector === "function") {
        const checked = resConfigForm.querySelector('input[name="res_exp_type"]:checked');
        if (checked && checked.value) return checked.value;
      }
      return "baseline";
    }

    function syncScenarioInputsForType() {
      const expType = getExperimentType();
      const isSim = expType === "simulated";
      if (resTrafficSelect) {
        if (!isSim) resTrafficSelect.value = "normal";
        resTrafficSelect.disabled = !isSim;
      }
      if (resWeatherSelect) {
        if (!isSim) resWeatherSelect.value = "clear";
        resWeatherSelect.disabled = !isSim;
      }
      if (resDemandRange) {
        if (!isSim) resDemandRange.value = "1";
        resDemandRange.disabled = !isSim;
      }
      if (resDemandInput) {
        if (!isSim) resDemandInput.value = "1";
        resDemandInput.disabled = !isSim;
      }
      if (!isSim && resDemandBadge) {
        resDemandBadge.textContent = "1.00x";
      }
      updateConfigSummary();
    }

    function getResearchDemand() {
      if (getExperimentType() === "baseline") return 1.0;
      const raw = resDemandInput ? Number(resDemandInput.value) : 1.0;
      if (!Number.isFinite(raw)) return 1.0;
      return Math.min(2.0, Math.max(1.0, Math.round(raw * 100) / 100));
    }

    function syncDemandControls(newValue) {
      const clamped = Math.min(2.0, Math.max(1.0, Math.round(Number(newValue || 1.0) * 100) / 100));
      if (resDemandRange) resDemandRange.value = String(clamped);
      if (resDemandInput) resDemandInput.value = String(clamped);
      if (resDemandBadge) resDemandBadge.textContent = `${clamped.toFixed(2)}x`;
      updateConfigSummary();
    }

    function getSelectedJourneyIds() {
      if (researchState.journeyCheckboxes.length) {
        return researchState.journeyCheckboxes
          .filter((cb) => cb.checked)
          .map((cb) => Number(cb.value))
          .filter((id) => Number.isInteger(id) && id > 0);
      }
      return getCheckedValues(resJourneysChecklist, 'input[name="res_journeys"]')
        .map((v) => Number(v))
        .filter((id) => Number.isInteger(id) && id > 0);
    }

    function updateConfigSummary() {
      if (!resConfigSummary) return;
      const jIds = getSelectedJourneyIds();
      const vehicles = getCheckedValues(resVehiclesGroup, 'input[name="res_vehicles"]');
      const providers = getCheckedValues(resProvidersGroup, 'input[name="res_providers"]');
      const expType = getExperimentType();
      const traffic = resTrafficSelect ? resTrafficSelect.value : "normal";
      const weather = resWeatherSelect ? resWeatherSelect.value : "clear";
      const demand = getResearchDemand();
      const maxObservations = jIds.length * vehicles.length * providers.length;

      resConfigSummary.textContent =
        `Configuration Preview: ${jIds.length} saved journey(s) × ${vehicles.length} vehicle category(s) × ` +
        `${providers.length} provider model(s) (up to ${maxObservations} model estimate row(s)). ` +
        `Mode: ${expType.toUpperCase()} | Traffic: ${traffic} | Weather: ${weather} | Demand: ${demand.toFixed(2)}x. ` +
        `Uses stored SQLite route snapshots with zero Google Maps API calls.`;
    }

    async function loadSavedJourneysForResearch() {
      if (!resJourneysChecklist) return;
      try {
        const resp = await fetch("/api/history?limit=100", {
          headers: { Accept: "application/json" },
        });
        const data = await resp.json();
        if (!resp.ok || data.status !== "success") {
          throw new Error(data.message || "Failed to load saved journeys.");
        }
        const journeys = Array.isArray(data.journeys) ? data.journeys : [];
        researchState.savedJourneys = journeys;
        researchState.journeyCheckboxes = [];
        resJourneysChecklist.innerHTML = "";

        if (!journeys.length) {
          if (resJourneysEmpty) resJourneysEmpty.hidden = false;
          updateConfigSummary();
          return;
        }
        if (resJourneysEmpty) resJourneysEmpty.hidden = true;

        journeys.forEach((j, idx) => {
          const label = createEl("label", "res-journey-option");
          const cb = createEl("input");
          cb.type = "checkbox";
          cb.name = "res_journeys";
          cb.value = String(j.id);
          if (idx === 0) cb.checked = true;
          cb.addEventListener("change", updateConfigSummary);

          const meta = createEl("div", "res-journey-option-meta");
          meta.appendChild(
            createEl(
              "span",
              "res-journey-option-title",
              `#${j.id}: ${j.pickup_name} → ${j.destination_name}`
            )
          );
          meta.appendChild(
            createEl(
              "span",
              "res-journey-option-sub",
              `${Number(j.distance_km).toFixed(2)} km · ${formatDuration(j.baseline_duration_minutes)} · ` +
                `Saved ${String(j.selected_vehicle || "").toUpperCase()} (${j.route_name})`
            )
          );
          label.appendChild(cb);
          label.appendChild(meta);
          resJourneysChecklist.appendChild(label);
          researchState.journeyCheckboxes.push(cb);
        });
        updateConfigSummary();
      } catch (err) {
        showResearchAlert(resConfigFeedback, err.message || "Could not load saved journeys.", "error");
      }
    }

    function renderExperimentDetail(exp) {
      if (!resSelectedDetail || !resSelectedEmpty) return;
      researchState.selectedExperimentId = exp.id;
      resSelectedEmpty.hidden = true;
      resSelectedDetail.hidden = false;

      if (resActiveExpBadge) {
        resActiveExpBadge.textContent = `Experiment #${exp.id} · ${exp.status.toUpperCase()}`;
        resActiveExpBadge.className = `badge ${exp.status === "completed" ? "badge-info" : "badge-neutral"}`;
      }
      if (resDetailTitle) {
        resDetailTitle.textContent = `#${exp.id}: ${exp.experiment_name}`;
      }
      if (resDetailMeta) {
        resDetailMeta.textContent =
          `${String(exp.experiment_type).toUpperCase()} | ${exp.journeys_count} journey(s) | ` +
          `Traffic: ${exp.traffic_condition} | Weather: ${exp.weather_condition} | ` +
          `Demand: ${Number(exp.demand_multiplier).toFixed(2)}x | Run count: ${exp.run_count} | ` +
          `Model: ${exp.fare_model_version}`;
      }
      if (resDetailExportResultsLink) {
        resDetailExportResultsLink.href = `/api/research/experiments/${exp.id}/export?type=results`;
      }
      if (resDetailExportSummaryLink) {
        resDetailExportSummaryLink.href = `/api/research/experiments/${exp.id}/export?type=summary`;
      }

      if (resDetailWarnings) {
        const ineligible =
          exp.execution_summary && Array.isArray(exp.execution_summary.ineligible_combinations)
            ? exp.execution_summary.ineligible_combinations
            : [];
        if (ineligible.length) {
          resDetailWarnings.textContent =
            "Vehicle Feasibility Exclusions: " +
            ineligible.map((x) => `Journey #${x.journey_id} (${x.vehicle_name}): ${x.reason}`).join(" ");
          resDetailWarnings.hidden = false;
        } else {
          resDetailWarnings.hidden = true;
        }
      }

      if (resDetailRecs) {
        resDetailRecs.innerHTML = "";
        const recs = Array.isArray(exp.recommendations) ? exp.recommendations : [];
        recs.slice(0, 3).forEach((rec) => {
          const card = createEl("div", "detail-rec-card");
          card.appendChild(
            createEl("span", "detail-summary-label", `Journey #${rec.journey_id} · ${rec.vehicle_name}`)
          );
          if (rec.cheapest) {
            card.appendChild(
              createEl(
                "strong",
                "detail-summary-value",
                `Cheapest: ${rec.cheapest.provider_name} (${formatInr(rec.cheapest.estimated_fare)})`
              )
            );
          }
          if (rec.fastest) {
            card.appendChild(
              createEl(
                "span",
                "detail-rec-explain",
                `Fastest: ${rec.fastest.route_name} · ${formatDuration(rec.fastest.duration_minutes)}`
              )
            );
          }
          if (rec.best_overall) {
            card.appendChild(
              createEl(
                "span",
                "detail-rec-explain",
                `Best Overall: ${rec.best_overall.provider_name} (Score ${Number(rec.best_overall.scores.weighted_score).toFixed(4)})`
              )
            );
          }
          resDetailRecs.appendChild(card);
        });
      }

      if (resDetailTbody) {
        resDetailTbody.innerHTML = "";
        const rows = Array.isArray(exp.results) ? exp.results : [];
        if (!rows.length) {
          const tr = createEl("tr");
          const td = createEl("td", "", "No execution rows yet. Click 'Re-run Experiment' to execute.");
          td.colSpan = 12;
          tr.appendChild(td);
          resDetailTbody.appendChild(tr);
        } else {
          rows.forEach((r) => {
            const tr = createEl("tr");
            tr.appendChild(createEl("td", "", `#${r.source_journey_id}: ${r.pickup_name} → ${r.destination_name}`));
            tr.appendChild(createEl("td", "", r.vehicle_name));
            tr.appendChild(createEl("td", "", r.provider_model_label));
            tr.appendChild(createEl("td", "", `${Number(r.distance_km).toFixed(2)} km`));
            tr.appendChild(createEl("td", "", formatDuration(r.baseline_duration_minutes)));
            tr.appendChild(
              createEl(
                "td",
                "",
                r.simulated_duration_minutes !== null && r.simulated_duration_minutes !== undefined
                  ? formatDuration(r.simulated_duration_minutes)
                  : "—"
              )
            );
            tr.appendChild(
              createEl(
                "td",
                "",
                `${r.traffic_condition} / ${r.weather_condition} / ${Number(r.demand_multiplier).toFixed(2)}x`
              )
            );
            tr.appendChild(createEl("td", "", formatInr(r.base_fare)));
            tr.appendChild(createEl("td", "", formatInr(r.distance_charge)));
            tr.appendChild(createEl("td", "", formatInr(r.time_charge)));
            tr.appendChild(createEl("td", "", formatInr(r.demand_adjustment)));
            tr.appendChild(createEl("td", "fare-total-cell", formatInr(r.final_fare)));
            resDetailTbody.appendChild(tr);
          });
        }
      }
    }

    async function inspectExperiment(expId) {
      hideResearchAlert(resHistoryFeedback);
      try {
        const resp = await fetch(`/api/research/experiments/${expId}`, {
          headers: { Accept: "application/json" },
        });
        const data = await resp.json();
        if (!resp.ok || data.status !== "success") {
          throw new Error(data.message || "Unable to load experiment details.");
        }
        renderExperimentDetail(data.experiment);
        await loadExperimentsHistory();
      } catch (err) {
        showResearchAlert(resHistoryFeedback, err.message || "Error loading experiment.", "error");
      }
    }

    async function rerunExperimentById(expId) {
      hideResearchAlert(resHistoryFeedback);
      try {
        const resp = await fetch(`/api/research/experiments/${expId}/run`, {
          method: "POST",
          headers: { Accept: "application/json" },
        });
        const data = await resp.json();
        if (!resp.ok || data.status !== "success") {
          throw new Error(data.message || "Experiment execution failed.");
        }
        showResearchAlert(resHistoryFeedback, data.message || "Experiment executed.", "info");
        renderExperimentDetail(data.experiment);
        await Promise.all([loadExperimentsHistory(), loadResearchAnalysis()]);
      } catch (err) {
        showResearchAlert(resHistoryFeedback, err.message || "Execution failed.", "error");
      }
    }

    async function deleteExperimentById(expId) {
      hideResearchAlert(resHistoryFeedback);
      try {
        const resp = await fetch(`/api/research/experiments/${expId}`, {
          method: "DELETE",
          headers: { Accept: "application/json" },
        });
        const data = await resp.json();
        if (!resp.ok || data.status !== "success") {
          throw new Error(data.message || "Failed to delete experiment.");
        }
        if (researchState.selectedExperimentId === expId) {
          researchState.selectedExperimentId = null;
          if (resSelectedDetail) resSelectedDetail.hidden = true;
          if (resSelectedEmpty) resSelectedEmpty.hidden = false;
          if (resActiveExpBadge) resActiveExpBadge.textContent = "No Experiment Selected";
        }
        showResearchAlert(resHistoryFeedback, data.message || "Experiment deleted.", "info");
        await Promise.all([loadExperimentsHistory(), loadResearchAnalysis()]);
      } catch (err) {
        showResearchAlert(resHistoryFeedback, err.message || "Delete failed.", "error");
      }
    }

    async function loadExperimentsHistory() {
      if (!resExperimentsList) return;
      if (resHistoryLoading) resHistoryLoading.hidden = false;
      try {
        const filterVal = resHistoryTypeFilter ? resHistoryTypeFilter.value : "";
        const qs = filterVal ? `?type=${encodeURIComponent(filterVal)}` : "";
        const resp = await fetch(`/api/research/experiments${qs}`, {
          headers: { Accept: "application/json" },
        });
        const data = await resp.json();
        if (!resp.ok || data.status !== "success") {
          throw new Error(data.message || "Unable to fetch experiment history.");
        }

        const list = Array.isArray(data.experiments) ? data.experiments : [];
        if (resHistoryCountBadge) {
          resHistoryCountBadge.textContent = `${list.length} Experiment${list.length === 1 ? "" : "s"}`;
        }
        resExperimentsList.innerHTML = "";
        if (!list.length) {
          if (resHistoryEmpty) resHistoryEmpty.hidden = false;
          return;
        }
        if (resHistoryEmpty) resHistoryEmpty.hidden = true;

        list.forEach((exp) => {
          const card = createEl(
            "article",
            `res-exp-card${researchState.selectedExperimentId === exp.id ? " is-selected" : ""}`
          );
          const top = createEl("div", "res-exp-card-top");
          const left = createEl("div");
          left.appendChild(
            createEl("h3", "history-card-route", `#${exp.id}: ${exp.experiment_name}`)
          );
          const badges = createEl("div", "res-exp-badges");
          badges.appendChild(
            createEl(
              "span",
              `badge ${exp.experiment_type === "baseline" ? "badge-info" : "badge-accent"}`,
              exp.experiment_type === "baseline" ? "Baseline" : "Simulated"
            )
          );
          badges.appendChild(
            createEl(
              "span",
              `badge ${exp.status === "completed" ? "badge-info" : "badge-neutral"}`,
              exp.status.toUpperCase()
            )
          );
          badges.appendChild(
            createEl(
              "span",
              "history-meta-badge",
              `${exp.journeys_count} journey(s) · ${exp.vehicle_names.join(", ")} · ${exp.result_count} rows`
            )
          );
          badges.appendChild(
            createEl(
              "span",
              "history-meta-badge",
              `${exp.traffic_condition} / ${exp.weather_condition} / ${Number(exp.demand_multiplier).toFixed(2)}x`
            )
          );
          left.appendChild(badges);

          const actions = createEl("div", "res-exp-actions");
          const inspectBtn = createEl("button", "btn-outline-animated btn-sm", "Inspect Results");
          inspectBtn.type = "button";
          inspectBtn.addEventListener("click", () => inspectExperiment(exp.id));

          const runBtn = createEl("button", "btn-outline-animated btn-sm", exp.run_count > 0 ? "Re-run" : "Run");
          runBtn.type = "button";
          runBtn.addEventListener("click", () => rerunExperimentById(exp.id));

          const csvLink = createEl("a", "btn-outline-animated btn-sm", "CSV");
          csvLink.href = `/api/research/experiments/${exp.id}/export?type=results`;

          const delBtn = createEl("button", "btn-outline-animated btn-sm btn-danger-outline", "Delete");
          delBtn.type = "button";
          delBtn.addEventListener("click", () => deleteExperimentById(exp.id));

          actions.appendChild(inspectBtn);
          actions.appendChild(runBtn);
          actions.appendChild(csvLink);
          actions.appendChild(delBtn);

          top.appendChild(left);
          top.appendChild(actions);
          card.appendChild(top);
          resExperimentsList.appendChild(card);
        });
      } catch (err) {
        showResearchAlert(resHistoryFeedback, err.message || "Error loading experiments.", "error");
      } finally {
        if (resHistoryLoading) resHistoryLoading.hidden = true;
      }
    }

    function destroyResearchCharts() {
      Object.keys(researchState.charts).forEach((key) => {
        if (researchState.charts[key] && typeof researchState.charts[key].destroy === "function") {
          researchState.charts[key].destroy();
        }
        delete researchState.charts[key];
      });
    }

    function renderAnalysisCharts(data) {
      destroyResearchCharts();
      const base = data.baseline_analysis || {};
      const sim = data.simulated_analysis || {};

      if (resBaselineInsights) {
        resBaselineInsights.innerHTML = "";
        if (base.has_data) {
          resBaselineInsights.appendChild(
            createEl(
              "div",
              "res-insight-row",
              `Sample size: n=${base.sample_count} estimates across ${base.experiment_count} baseline experiment(s). ` +
                `Avg baseline duration: ${formatDuration(base.average_baseline_duration_minutes)}.`
            )
          );
          if (base.potential_savings && base.potential_savings.comparable_groups_count > 0) {
            resBaselineInsights.appendChild(
              createEl(
                "div",
                "res-insight-row",
                `Comparable groups: ${base.potential_savings.comparable_groups_count} | ` +
                  `Avg provider spread: ${formatInr(base.potential_savings.average_savings_inr)} ` +
                  `(Max: ${formatInr(base.potential_savings.max_savings_inr)}).`
              )
            );
          }
        }
      }

      if (resSimulatedInsights) {
        resSimulatedInsights.innerHTML = "";
        if (sim.has_data && sim.duration_impact) {
          resSimulatedInsights.appendChild(
            createEl(
              "div",
              "res-insight-row",
              `Sample size: n=${sim.sample_count} estimates across ${sim.experiment_count} simulated experiment(s). ` +
                `Avg duration ${formatDuration(sim.duration_impact.average_baseline_duration_minutes)} → ` +
                `${formatDuration(sim.duration_impact.average_simulated_duration_minutes)} ` +
                `(${formatDurationDelta(sim.duration_impact.average_additional_delay_minutes)}, +${Number(sim.duration_impact.average_delay_percentage || 0).toFixed(1)}%).`
            )
          );
          if (Array.isArray(sim.by_demand_multiplier) && sim.by_demand_multiplier.length) {
            resSimulatedInsights.appendChild(
              createEl(
                "div",
                "res-insight-row",
                `Demand multiplier levels recorded: ${sim.by_demand_multiplier.map((d) => `${d.label} (n=${d.sample_count})`).join(", ")}.`
              )
            );
          }
        }
      }

      if (resBaselineEmptyNote) resBaselineEmptyNote.hidden = Boolean(base.has_data);
      if (resSimulatedEmptyNote) resSimulatedEmptyNote.hidden = Boolean(sim.has_data);

      if (typeof window.Chart !== "function") return;

      if (resBaselineChartCanvas && base.has_data && Array.isArray(base.by_vehicle)) {
        const providerDefs = [
          { id: "uber", label: "Uber-inspired", color: "#0f294d" },
          { id: "ola", label: "Ola-inspired", color: "#2563eb" },
          { id: "rapido", label: "Rapido-inspired", color: "#0d9488" },
        ];
        const vehCats = base.by_vehicle;
        researchState.charts.baseline = new window.Chart(resBaselineChartCanvas, {
          type: "bar",
          data: {
            labels: vehCats.map((c) => `${c.vehicle_name} (n=${c.sample_count})`),
            datasets: providerDefs.map((p) => ({
              label: p.label,
              data: vehCats.map((c) => {
                const match = (c.providers || []).find((pr) => pr.provider === p.id);
                return match ? match.average_fare : null;
              }),
              backgroundColor: p.color,
              borderRadius: 6,
            })),
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: {
                position: "bottom",
                labels: { boxWidth: 12, padding: 14, usePointStyle: true },
              },
            },
            scales: {
              x: { grid: { display: false } },
              y: { beginAtZero: true, grid: { color: "#e2e8f0" } },
            },
          },
        });
      }

      if (resSimulatedChartCanvas && sim.has_data && Array.isArray(sim.by_traffic_condition)) {
        const conds = sim.by_traffic_condition;
        researchState.charts.simulated = new window.Chart(resSimulatedChartCanvas, {
          type: "bar",
          data: {
            labels: conds.map((c) => `${c.label} (n=${c.sample_count})`),
            datasets: [
              {
                label: "Avg Baseline Dur. (min)",
                data: conds.map((c) => (c.has_data ? c.average_baseline_duration_minutes : null)),
                backgroundColor: "#93c5fd",
                borderRadius: 6,
              },
              {
                label: "Avg Simulated Dur. (min)",
                data: conds.map((c) => (c.has_data ? c.average_simulated_duration_minutes : null)),
                backgroundColor: "#e05a47",
                borderRadius: 6,
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: {
                position: "bottom",
                labels: { boxWidth: 12, padding: 14, usePointStyle: true },
              },
            },
            scales: {
              x: { grid: { display: false } },
              y: { beginAtZero: true, grid: { color: "#e2e8f0" } },
            },
          },
        });
      }
    }

    async function loadResearchAnalysis() {
      try {
        const resp = await fetch("/api/research/analysis", {
          headers: { Accept: "application/json" },
        });
        const data = await resp.json();
        if (!resp.ok || data.status !== "success") {
          throw new Error(data.message || "Unable to load research analysis.");
        }

        const ov = data.overview || {};
        if (resKpiExperiments) resKpiExperiments.textContent = String(ov.total_experiments || 0);
        if (resKpiExperimentsMeta) {
          resKpiExperimentsMeta.textContent = `${ov.baseline_experiments || 0} baseline · ${ov.simulated_experiments || 0} simulated completed`;
        }
        if (resKpiObservations) resKpiObservations.textContent = String(ov.total_result_rows || 0);
        if (resKpiObservationsMeta) {
          resKpiObservationsMeta.textContent = `${ov.baseline_result_rows || 0} baseline · ${ov.simulated_result_rows || 0} simulated rows`;
        }
        if (resKpiJourneys) resKpiJourneys.textContent = String(ov.distinct_journeys_tested || 0);

        const baseDur =
          data.baseline_analysis && data.baseline_analysis.average_baseline_duration_minutes;
        const simDur =
          data.simulated_analysis &&
          data.simulated_analysis.duration_impact &&
          data.simulated_analysis.duration_impact.average_simulated_duration_minutes;
        if (resKpiDuration) {
          if (baseDur !== null && baseDur !== undefined) {
            resKpiDuration.textContent = formatDuration(baseDur);
          } else if (simDur !== null && simDur !== undefined) {
            resKpiDuration.textContent = formatDuration(simDur);
          } else {
            resKpiDuration.textContent = "--";
          }
        }
        if (resKpiDurationMeta) {
          resKpiDurationMeta.textContent =
            simDur !== null && simDur !== undefined
              ? `Simulated avg: ${formatDuration(simDur)}`
              : "Awaiting simulated observations";
        }

        if (!data.has_data) {
          if (resAnalysisEmpty) resAnalysisEmpty.hidden = false;
          if (resAnalysisGrid) resAnalysisGrid.hidden = true;
          destroyResearchCharts();
          return;
        }
        if (resAnalysisEmpty) resAnalysisEmpty.hidden = true;
        if (resAnalysisGrid) resAnalysisGrid.hidden = false;
        renderAnalysisCharts(data);
      } catch (err) {
        showResearchAlert(resOverviewFeedback, err.message || "Error loading research analysis.", "error");
      }
    }

    async function handleCreateExperiment(executeNow) {
      hideResearchAlert(resConfigFeedback);
      const name = resExpName ? resExpName.value.trim() : "";
      const journeyIds = getSelectedJourneyIds();
      const vehicles = getCheckedValues(resVehiclesGroup, 'input[name="res_vehicles"]');
      const providers = getCheckedValues(resProvidersGroup, 'input[name="res_providers"]');
      const expType = getExperimentType();
      const traffic = resTrafficSelect ? resTrafficSelect.value : "normal";
      const weather = resWeatherSelect ? resWeatherSelect.value : "clear";
      const demand = getResearchDemand();

      if (!name) {
        showResearchAlert(resConfigFeedback, "Please enter a descriptive experiment name.", "error");
        return;
      }
      if (!journeyIds.length) {
        showResearchAlert(resConfigFeedback, "Please select at least one saved SQLite journey.", "error");
        return;
      }
      if (!vehicles.length || !providers.length) {
        showResearchAlert(
          resConfigFeedback,
          "Please select at least one vehicle category and one provider model.",
          "error"
        );
        return;
      }

      if (resCreateBtn) resCreateBtn.disabled = true;
      if (resCreateRunBtn) resCreateRunBtn.disabled = true;
      if (resCreateRunLabel) resCreateRunLabel.textContent = executeNow ? "Running..." : "Saving...";

      try {
        const resp = await fetch("/api/research/experiments", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({
            experiment_name: name,
            journey_ids: journeyIds,
            vehicles,
            providers,
            experiment_type: expType,
            traffic,
            weather,
            demand_multiplier: demand,
            execute: Boolean(executeNow),
          }),
        });
        const data = await resp.json();
        if (!resp.ok || data.status !== "success") {
          throw new Error(data.message || "Could not create experiment.");
        }
        showResearchAlert(
          resConfigFeedback,
          executeNow
            ? `Experiment #${data.experiment_id} created and executed reproducibly.`
            : `Draft experiment #${data.experiment_id} saved.`,
          "info"
        );
        renderExperimentDetail(data.experiment);
        await Promise.all([loadExperimentsHistory(), loadResearchAnalysis()]);
      } catch (err) {
        showResearchAlert(resConfigFeedback, err.message || "Experiment failed.", "error");
      } finally {
        if (resCreateBtn) resCreateBtn.disabled = false;
        if (resCreateRunBtn) resCreateRunBtn.disabled = false;
        if (resCreateRunLabel) resCreateRunLabel.textContent = "Create & Run Experiment";
      }
    }

    if (resConfigForm) {
      if (typeof resConfigForm.querySelectorAll === "function") {
        resConfigForm.querySelectorAll('input[name="res_exp_type"]').forEach((radio) => {
          radio.addEventListener("change", syncScenarioInputsForType);
        });
      }
      resConfigForm.addEventListener("submit", (event) => {
        event.preventDefault();
        handleCreateExperiment(true);
      });
    }
    if (resCreateBtn) {
      resCreateBtn.addEventListener("click", () => handleCreateExperiment(false));
    }
    if (resVehiclesGroup) {
      resVehiclesGroup.addEventListener("change", updateConfigSummary);
    }
    if (resProvidersGroup) {
      resProvidersGroup.addEventListener("change", updateConfigSummary);
    }
    if (resTrafficSelect) {
      resTrafficSelect.addEventListener("change", updateConfigSummary);
    }
    if (resWeatherSelect) {
      resWeatherSelect.addEventListener("change", updateConfigSummary);
    }
    if (resDemandRange) {
      resDemandRange.addEventListener("input", () => syncDemandControls(resDemandRange.value));
    }
    if (resDemandInput) {
      resDemandInput.addEventListener("change", () => syncDemandControls(resDemandInput.value));
    }
    if (resSelectAllJourneysBtn) {
      resSelectAllJourneysBtn.addEventListener("click", () => {
        researchState.journeyCheckboxes.forEach((cb) => {
          cb.checked = true;
        });
        updateConfigSummary();
      });
    }
    if (resClearJourneysBtn) {
      resClearJourneysBtn.addEventListener("click", () => {
        researchState.journeyCheckboxes.forEach((cb) => {
          cb.checked = false;
        });
        updateConfigSummary();
      });
    }
    if (resHistoryTypeFilter) {
      resHistoryTypeFilter.addEventListener("change", () => loadExperimentsHistory());
    }
    if (resDetailRerunBtn) {
      resDetailRerunBtn.addEventListener("click", () => {
        if (researchState.selectedExperimentId) {
          rerunExperimentById(researchState.selectedExperimentId);
        }
      });
    }
    if (resRefreshAllBtn) {
      resRefreshAllBtn.addEventListener("click", () => {
        loadSavedJourneysForResearch();
        loadExperimentsHistory();
        loadResearchAnalysis();
      });
    }

    syncScenarioInputsForType();
    loadSavedJourneysForResearch();
    loadExperimentsHistory();
    loadResearchAnalysis();
  }

  /* -------------------------------------------------------
     Feedback Page (/feedback)
  ------------------------------------------------------- */
  const feedbackForm = document.getElementById("feedback-form");
  if (feedbackForm) {
    const fbNameInput = document.getElementById("feedback-name");
    const fbEmailInput = document.getElementById("feedback-email");
    const fbCategorySelect = document.getElementById("feedback-category");
    const fbMessageInput = document.getElementById("feedback-message");
    const fbCharCount = document.getElementById("feedback-char-count");
    const fbStatus = document.getElementById("feedback-form-status");
    const fbSubmitBtn = document.getElementById("feedback-submit-btn");
    const fbSubmitLabel = document.getElementById("feedback-submit-label");

    function showFeedbackStatus(message, variant) {
      if (!fbStatus) return;
      fbStatus.textContent = message;
      let cls = "alert-info";
      if (variant === "error") cls = "alert-error";
      if (variant === "success") cls = "alert-success";
      fbStatus.className = `alert-box ${cls}`;
      fbStatus.hidden = false;
    }

    function hideFeedbackStatus() {
      if (fbStatus) fbStatus.hidden = true;
    }

    function updateFeedbackCharCount() {
      if (!fbCharCount || !fbMessageInput) return;
      fbCharCount.textContent = `${fbMessageInput.value.length} / 2000`;
    }

    if (fbMessageInput) {
      fbMessageInput.addEventListener("input", () => {
        updateFeedbackCharCount();
        hideFeedbackStatus();
      });
      updateFeedbackCharCount();
    }
    if (fbNameInput) fbNameInput.addEventListener("input", hideFeedbackStatus);
    if (fbEmailInput) fbEmailInput.addEventListener("input", hideFeedbackStatus);
    if (fbCategorySelect) fbCategorySelect.addEventListener("change", hideFeedbackStatus);

    feedbackForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      hideFeedbackStatus();

      const nameVal = fbNameInput ? fbNameInput.value.trim() : "";
      const emailVal = fbEmailInput ? fbEmailInput.value.trim() : "";
      const categoryVal = fbCategorySelect ? fbCategorySelect.value : "general";
      const messageVal = fbMessageInput ? fbMessageInput.value.trim() : "";

      if (nameVal.length < 2) {
        showFeedbackStatus("Please enter your name (at least 2 characters).", "error");
        if (fbNameInput && typeof fbNameInput.focus === "function") fbNameInput.focus();
        return;
      }
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(emailVal)) {
        showFeedbackStatus("Please enter a valid email address.", "error");
        if (fbEmailInput && typeof fbEmailInput.focus === "function") fbEmailInput.focus();
        return;
      }
      if (messageVal.length < 5) {
        showFeedbackStatus("Please share at least 5 characters of feedback.", "error");
        if (fbMessageInput && typeof fbMessageInput.focus === "function") fbMessageInput.focus();
        return;
      }

      if (fbSubmitBtn) fbSubmitBtn.disabled = true;
      if (fbSubmitLabel) fbSubmitLabel.textContent = "Submitting...";

      try {
        const resp = await fetch("/api/feedback", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify({
            name: nameVal,
            email: emailVal,
            category: categoryVal,
            message: messageVal,
          }),
        });
        const data = await resp.json();
        if (!resp.ok || data.status !== "success") {
          throw new Error(data.message || "Unable to submit feedback right now.");
        }

        showFeedbackStatus(
          data.message || "Thank you for your feedback! Your submission has been saved.",
          "success"
        );
        feedbackForm.reset();
        updateFeedbackCharCount();
      } catch (err) {
        showFeedbackStatus(err.message || "Failed to submit feedback.", "error");
      } finally {
        if (fbSubmitBtn) fbSubmitBtn.disabled = false;
        if (fbSubmitLabel) fbSubmitLabel.textContent = "Submit Feedback";
      }
    });
  }

  /* -------------------------------------------------------
     Google Gemini AI Integration: Ride Insights + Floating Chat
  ------------------------------------------------------- */
  const aiChatFab = document.getElementById("ai-chat-fab");
  const aiChatPanel = document.getElementById("ai-chat-panel");
  const aiChatCloseBtn = document.getElementById("ai-chat-close-btn");
  const aiChatClearBtn = document.getElementById("ai-chat-clear-btn");
  const aiChatStatusBadge = document.getElementById("ai-chat-status-badge");
  const aiChatOfflineBanner = document.getElementById("ai-chat-offline-banner");
  const aiChatMessages = document.getElementById("ai-chat-messages");
  const aiChatTyping = document.getElementById("ai-chat-typing");
  const aiChatForm = document.getElementById("ai-chat-form");
  const aiChatInput = document.getElementById("ai-chat-input");
  const aiChatSendBtn = document.getElementById("ai-chat-send-btn");

  const AI_CONTEXT_STORAGE_KEY = "ridecompare_active_ai_context_v1";

  function readPersistedAiContext() {
    try {
      if (typeof sessionStorage === "undefined" || !sessionStorage) return null;
      const raw = sessionStorage.getItem(AI_CONTEXT_STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || parsed.is_demo || parsed.mode === "demo") {
        return null;
      }
      if (!Array.isArray(parsed.providers) || !parsed.providers.length) {
        return null;
      }
      return parsed;
    } catch (_err) {
      return null;
    }
  }

  function writePersistedAiContext(ctx) {
    try {
      if (typeof sessionStorage === "undefined" || !sessionStorage) return;
      if (!ctx || ctx.is_demo || ctx.mode === "demo") {
        sessionStorage.removeItem(AI_CONTEXT_STORAGE_KEY);
        return;
      }
      sessionStorage.setItem(AI_CONTEXT_STORAGE_KEY, JSON.stringify(ctx));
    } catch (_err) {
      // Ignore storage quota/privacy mode errors cleanly
    }
  }

  function clearPersistedAiContext() {
    try {
      if (typeof sessionStorage === "undefined" || !sessionStorage) return;
      sessionStorage.removeItem(AI_CONTEXT_STORAGE_KEY);
    } catch (_err) {
      // Ignore storage errors cleanly
    }
  }

  function buildInMemoryAiComparisonContext() {
    if (state.activeMode === "demo" || !state.routes.length || !state.lastComparison) {
      return null;
    }
    const activeRoute = state.routes[state.activeRouteIndex] || {};
    const vehicle = getSelectedVehicleId();
    const byVeh = state.lastComparison.by_vehicle || {};
    const providers = Array.isArray(byVeh[vehicle]) ? byVeh[vehicle] : [];
    if (!providers.length) return null;

    const pickupName = state.pickup
      ? state.pickup.display_name || state.pickup.name || ""
      : (pickupInput && pickupInput.value ? pickupInput.value.trim() : "");
    const destName = state.destination
      ? state.destination.display_name || state.destination.name || ""
      : (destinationInput && destinationInput.value ? destinationInput.value.trim() : "");

    const ctx = {
      mode: "live",
      is_demo: false,
      pickup_name: pickupName,
      destination_name: destName,
      route_name: activeRoute.summary || (state.activeRouteIndex === 0 ? "Primary Route" : `Alternative ${state.activeRouteIndex}`),
      routes_evaluated: state.routes.length,
      available_routes: state.routes.slice(0, 4).map((r, idx) => ({
        route_index: idx,
        route_name: r.summary || (idx === 0 ? "Primary Route" : `Alternative ${idx}`),
        distance_km: r.distance_km,
        duration_minutes: r.duration_minutes,
      })),
      distance_km: activeRoute.distance_km,
      duration_minutes: activeRoute.duration_minutes,
      vehicle,
      demand_multiplier: state.demandMultiplier,
      providers,
      recommendations: state.lastRecommendation
        ? {
            cheapest: state.lastRecommendation.cheapest || null,
            fastest: state.lastRecommendation.fastest || null,
            best_overall: state.lastRecommendation.best_overall || null,
          }
        : {},
    };

    if (
      state.simulation &&
      state.simulation.hasResult &&
      !state.simulation.isStale &&
      state.simulation.lastResult &&
      state.simulation.lastResult.comparison_summary
    ) {
      const sim = state.simulation.lastResult;
      const sum = sim.comparison_summary;
      const sc = sim.scenario || {};
      ctx.simulation = {
        traffic_condition: sc.traffic_label || sc.traffic || "",
        weather_condition: sc.weather_label || sc.weather || "",
        demand_multiplier: sc.demand_multiplier || state.demandMultiplier,
        baseline_duration_minutes: sum.baseline_duration_minutes,
        simulated_duration_minutes: sum.simulated_duration_minutes,
        additional_delay_minutes: sum.additional_delay_minutes,
        delay_percentage: sum.delay_percentage,
        impact_summary: sum.impact_summary || "",
      };
    }

    return ctx;
  }

  function buildAiComparisonContext() {
    if (state.activeMode === "demo") {
      return null;
    }
    return buildInMemoryAiComparisonContext() || readPersistedAiContext();
  }

  function showAiInsightsAlert(msg, variant) {
    if (!aiInsightsStatus) return;
    aiInsightsStatus.textContent = msg;
    let cls = "alert-info";
    if (variant === "error") cls = "alert-error";
    if (variant === "warning") cls = "alert-warning";
    aiInsightsStatus.className = `alert-box ${cls}`;
    aiInsightsStatus.hidden = false;
  }

  function hideAiInsightsAlert() {
    if (aiInsightsStatus) aiInsightsStatus.hidden = true;
  }

  function syncAiChatModeBanner() {
    const isDemo = state.activeMode === "demo";
    if (aiChatStatusBadge) {
      if (isDemo) {
        aiChatStatusBadge.textContent = "Offline Demo";
        aiChatStatusBadge.className = "badge badge-warning";
      } else if (aiConfig.configured) {
        aiChatStatusBadge.textContent = "Online";
        aiChatStatusBadge.className = "badge badge-online";
      } else {
        aiChatStatusBadge.textContent = "Not Configured";
        aiChatStatusBadge.className = "badge badge-neutral";
      }
    }
    if (aiChatOfflineBanner) {
      if (isDemo) {
        aiChatOfflineBanner.textContent =
          "Online Gemini AI is unavailable while Offline Demo Mode is active. Offline route comparisons and simulator features continue working normally.";
        aiChatOfflineBanner.className = "ai-chat-banner ai-chat-banner-warning";
        aiChatOfflineBanner.hidden = false;
      } else if (!aiConfig.configured) {
        aiChatOfflineBanner.textContent =
          "Gemini API key is not configured on the server yet. Add GEMINI_API_KEY in .env to enable AI responses.";
        aiChatOfflineBanner.className = "ai-chat-banner";
        aiChatOfflineBanner.hidden = false;
      } else {
        aiChatOfflineBanner.hidden = true;
      }
    }
  }

  function syncActiveAiContext() {
    if (state.activeMode === "demo") {
      clearPersistedAiContext();
      window.RIDECOMPARE_ACTIVE_AI_CONTEXT = null;
      syncAiChatModeBanner();
      return;
    }
    const inMemory = buildInMemoryAiComparisonContext();
    if (inMemory) {
      writePersistedAiContext(inMemory);
    }
    window.RIDECOMPARE_ACTIVE_AI_CONTEXT = inMemory || readPersistedAiContext();
    syncAiChatModeBanner();
  }

  function resetAiInsightsUi() {
    if (!aiInsightsPanel) return;
    if (aiInsightsLoading) aiInsightsLoading.hidden = true;
    if (aiInsightsBody) aiInsightsBody.hidden = true;
    hideAiInsightsAlert();

    if (state.activeMode === "demo") {
      clearPersistedAiContext();
      if (aiInsightsBadge) {
        aiInsightsBadge.textContent = "Offline Demo";
        aiInsightsBadge.className = "badge badge-warning";
      }
      if (aiInsightsRefreshBtn) aiInsightsRefreshBtn.disabled = true;
      if (aiInsightsBtnLabel) aiInsightsBtnLabel.textContent = "Unavailable Offline";
      if (aiInsightsPlaceholder) aiInsightsPlaceholder.hidden = true;
      showAiInsightsAlert(
        "Online Gemini AI Insights are unavailable while Offline Demo Mode is active. All offline sample comparisons, rankings, and scenario simulations work normally.",
        "warning"
      );
      syncActiveAiContext();
      return;
    }

    const ctx = buildInMemoryAiComparisonContext();
    if (!ctx) {
      if (aiInsightsBadge) {
        aiInsightsBadge.textContent = "Awaiting Comparison";
        aiInsightsBadge.className = "badge badge-neutral";
      }
      if (aiInsightsRefreshBtn) aiInsightsRefreshBtn.disabled = true;
      if (aiInsightsBtnLabel) aiInsightsBtnLabel.textContent = "Generate AI Insights";
      if (aiInsightsPlaceholder) aiInsightsPlaceholder.hidden = false;
    } else {
      if (aiInsightsBadge) {
        aiInsightsBadge.textContent = aiConfig.configured ? "Ready" : "Key Required";
        aiInsightsBadge.className = `badge ${aiConfig.configured ? "badge-info" : "badge-neutral"}`;
      }
      if (aiInsightsRefreshBtn) aiInsightsRefreshBtn.disabled = false;
      if (aiInsightsBtnLabel) aiInsightsBtnLabel.textContent = "Generate AI Insights";
      if (aiInsightsPlaceholder) aiInsightsPlaceholder.hidden = false;
    }
    syncActiveAiContext();
  }

  async function requestAiRideInsights(options) {
    if (!aiInsightsPanel) return;
    const isManual = Boolean(options && options.manual);

    if (state.activeMode === "demo") {
      resetAiInsightsUi();
      return;
    }

    const ctx = buildAiComparisonContext();
    if (!ctx) {
      resetAiInsightsUi();
      return;
    }

    if (!isManual && !aiConfig.configured) {
      resetAiInsightsUi();
      return;
    }

    const seq = ++state.aiInsightSeq;
    hideAiInsightsAlert();
    if (aiInsightsPlaceholder) aiInsightsPlaceholder.hidden = true;
    if (aiInsightsLoading) aiInsightsLoading.hidden = false;
    if (aiInsightsRefreshBtn) aiInsightsRefreshBtn.disabled = true;
    if (aiInsightsBtnLabel) aiInsightsBtnLabel.textContent = "Generating...";
    if (aiInsightsBadge) {
      aiInsightsBadge.textContent = "Analyzing...";
      aiInsightsBadge.className = "badge badge-info";
    }

    try {
      const resp = await fetch("/api/ai/ride-insight", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({ mode: "live", context: ctx }),
      });
      const data = await resp.json();
      if (seq !== state.aiInsightSeq) return;
      if (!resp.ok || data.status !== "success" || !data.insight) {
        throw new Error(data.message || `AI insights unavailable (HTTP ${resp.status}).`);
      }

      const ins = data.insight;
      if (aiInsightSummary) aiInsightSummary.textContent = ins.comparison_summary || "";
      if (aiInsightCheapest) aiInsightCheapest.textContent = ins.cheapest_explanation || "";
      if (aiInsightFastest) aiInsightFastest.textContent = ins.fastest_explanation || "";
      if (aiInsightBest) aiInsightBest.textContent = ins.best_overall_explanation || "";
      if (aiInsightSimulation) aiInsightSimulation.textContent = ins.simulation_note || "";
      if (aiInsightTakeaway) aiInsightTakeaway.textContent = ins.practical_takeaway || "";
      if (aiInsightDisclaimer) aiInsightDisclaimer.textContent = data.disclaimer || "";

      if (aiInsightsBody) aiInsightsBody.hidden = false;
      if (aiInsightsBadge) {
        aiInsightsBadge.textContent = data.model ? `Gemini · ${data.model}` : "Gemini Ready";
        aiInsightsBadge.className = "badge badge-teal";
      }
      if (aiInsightsBtnLabel) aiInsightsBtnLabel.textContent = "Refresh Insights";
    } catch (err) {
      if (seq !== state.aiInsightSeq) return;
      if (aiInsightsBody) aiInsightsBody.hidden = true;
      showAiInsightsAlert(err.message || "Unable to load Gemini AI insights right now.", "error");
      if (aiInsightsBadge) {
        aiInsightsBadge.textContent = "Unavailable";
        aiInsightsBadge.className = "badge badge-neutral";
      }
      if (aiInsightsBtnLabel) aiInsightsBtnLabel.textContent = "Retry AI Insights";
    } finally {
      if (seq === state.aiInsightSeq) {
        if (aiInsightsLoading) aiInsightsLoading.hidden = true;
        if (aiInsightsRefreshBtn && state.activeMode !== "demo" && buildAiComparisonContext()) {
          aiInsightsRefreshBtn.disabled = false;
        }
      }
    }
  }

  window.syncRideCompareAiContext = function () {
    syncActiveAiContext();
  };

  window.syncRideCompareAiMode = function () {
    state.aiInsightSeq += 1;
    resetAiInsightsUi();
  };

  window.refreshRideCompareAiInsights = function () {
    syncActiveAiContext();
    if (state.activeMode === "demo") {
      resetAiInsightsUi();
      return;
    }
    if (aiConfig.configured) {
      requestAiRideInsights({ manual: false });
    } else {
      resetAiInsightsUi();
    }
  };

  if (aiInsightsRefreshBtn) {
    aiInsightsRefreshBtn.addEventListener("click", () => {
      requestAiRideInsights({ manual: true });
    });
  }

  if (aiInsightsPanel) {
    resetAiInsightsUi();
  }

  /* -------------------------------------------------------
     Floating AI Assistant Chat Panel (All Pages)
  ------------------------------------------------------- */
  if (aiChatFab && aiChatPanel) {
    let aiChatCloseTimer = null;

    function appendTextNodeSafe(parentEl, str) {
      if (!parentEl || !str) return;
      if (typeof document.createTextNode === "function") {
        parentEl.appendChild(document.createTextNode(str));
      } else {
        const span = document.createElement("span");
        span.textContent = str;
        parentEl.appendChild(span);
      }
    }

    function appendInlineMarkdown(parentEl, rawText) {
      const tokenRe = /(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`)/g;
      let lastIndex = 0;
      let match;
      while ((match = tokenRe.exec(rawText)) !== null) {
        if (match.index > lastIndex) {
          appendTextNodeSafe(parentEl, rawText.slice(lastIndex, match.index));
        }
        const token = match[0];
        if (token.startsWith("**") || token.startsWith("__")) {
          const strong = document.createElement("strong");
          strong.textContent = token.slice(2, -2);
          parentEl.appendChild(strong);
        } else if (token.startsWith("`")) {
          const code = document.createElement("code");
          code.className = "ai-md-code";
          code.textContent = token.slice(1, -1);
          parentEl.appendChild(code);
        }
        lastIndex = tokenRe.lastIndex;
      }
      if (lastIndex < rawText.length) {
        appendTextNodeSafe(parentEl, rawText.slice(lastIndex));
      }
    }

    function renderSafeAiMarkdown(containerEl, markdownText) {
      const normalized = String(markdownText || "")
        .replace(/\r\n/g, "\n")
        .replace(/\r/g, "\n")
        .trim();
      containerEl.innerHTML = "";
      if (!normalized) {
        return;
      }

      const lines = normalized.split("\n");
      let listEl = null;
      let listType = null;
      let paragraphLines = [];

      function flushParagraph() {
        if (!paragraphLines.length) return;
        const p = document.createElement("p");
        p.className = "ai-md-p";
        paragraphLines.forEach((line, idx) => {
          if (idx > 0) {
            p.appendChild(document.createElement("br"));
          }
          appendInlineMarkdown(p, line);
        });
        containerEl.appendChild(p);
        paragraphLines = [];
      }

      function flushList() {
        if (listEl) {
          containerEl.appendChild(listEl);
          listEl = null;
          listType = null;
        }
      }

      lines.forEach((rawLine) => {
        const line = rawLine.trim();
        if (!line) {
          flushParagraph();
          flushList();
          return;
        }

        const headingMatch = line.match(/^(#{1,4})\s+(.+)$/);
        if (headingMatch) {
          flushParagraph();
          flushList();
          const level = headingMatch[1].length;
          const heading = document.createElement(level <= 2 ? "h4" : "h5");
          heading.className = level <= 2 ? "ai-md-heading" : "ai-md-subheading";
          appendInlineMarkdown(heading, headingMatch[2]);
          containerEl.appendChild(heading);
          return;
        }

        const ulMatch = line.match(/^[-*+•]\s+(.+)$/);
        if (ulMatch) {
          flushParagraph();
          if (!listEl || listType !== "ul") {
            flushList();
            listEl = document.createElement("ul");
            listEl.className = "ai-md-list";
            listType = "ul";
          }
          const li = document.createElement("li");
          appendInlineMarkdown(li, ulMatch[1]);
          listEl.appendChild(li);
          return;
        }

        const olMatch = line.match(/^\d+[.)]\s+(.+)$/);
        if (olMatch) {
          flushParagraph();
          if (!listEl || listType !== "ol") {
            flushList();
            listEl = document.createElement("ol");
            listEl.className = "ai-md-list ai-md-list-ordered";
            listType = "ol";
          }
          const li = document.createElement("li");
          appendInlineMarkdown(li, olMatch[1]);
          listEl.appendChild(li);
          return;
        }

        flushList();
        paragraphLines.push(line);
      });

      flushParagraph();
      flushList();
    }

    function appendChatBubble(role, text, extraClass) {
      if (!aiChatMessages) return;
      const wrapper = document.createElement("div");
      wrapper.className = `ai-msg ${role === "user" ? "ai-msg-user" : "ai-msg-assistant"}${extraClass ? ` ${extraClass}` : ""}`;
      const roleEl = document.createElement("span");
      roleEl.className = "ai-msg-role";
      if (role === "user") {
        roleEl.textContent = "You";
      } else {
        const avatar = document.createElement("img");
        avatar.className = "ai-msg-avatar";
        avatar.src = aiConfig.aiLogoUrl || "/static/images/ridecompare-ai-logo.svg";
        avatar.alt = "";
        avatar.width = 16;
        avatar.height = 16;
        const roleLabel = document.createElement("span");
        roleLabel.textContent = "RideCompare AI";
        roleEl.appendChild(avatar);
        roleEl.appendChild(roleLabel);
      }
      const bubble = document.createElement("div");
      bubble.className = "ai-msg-bubble";
      if (role === "user") {
        bubble.textContent = text;
      } else {
        renderSafeAiMarkdown(bubble, text);
      }
      wrapper.appendChild(roleEl);
      wrapper.appendChild(bubble);
      aiChatMessages.appendChild(wrapper);
      aiChatMessages.scrollTop = aiChatMessages.scrollHeight;
    }

    function setChatOpen(isOpen) {
      if (aiChatCloseTimer) {
        clearTimeout(aiChatCloseTimer);
        aiChatCloseTimer = null;
      }
      const reducedMotion =
        typeof window.matchMedia === "function" &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches;

      aiChatFab.hidden = isOpen;
      aiChatFab.setAttribute("aria-expanded", String(isOpen));

      if (isOpen) {
        aiChatPanel.hidden = false;
        aiChatPanel.classList.remove("is-closing");
        syncAiChatModeBanner();
        if (aiChatMessages) aiChatMessages.scrollTop = aiChatMessages.scrollHeight;
        if (typeof window.requestAnimationFrame === "function" && !reducedMotion) {
          window.requestAnimationFrame(() => {
            aiChatPanel.classList.add("is-open");
          });
        } else {
          aiChatPanel.classList.add("is-open");
        }
        if (aiChatInput && typeof aiChatInput.focus === "function") {
          aiChatInput.focus();
        }
        return;
      }

      aiChatPanel.classList.remove("is-open");
      if (reducedMotion || typeof window.requestAnimationFrame !== "function") {
        aiChatPanel.classList.remove("is-closing");
        aiChatPanel.hidden = true;
      } else {
        aiChatPanel.classList.add("is-closing");
        aiChatCloseTimer = setTimeout(() => {
          aiChatPanel.hidden = true;
          aiChatPanel.classList.remove("is-closing");
          aiChatCloseTimer = null;
        }, 180);
      }
    }

    function clearChatHistory() {
      state.aiChatHistory = [];
      if (!aiChatMessages) return;
      aiChatMessages.innerHTML = "";
      appendChatBubble(
        "assistant",
        "Conversation cleared. Ask me how RideCompare estimates INR fares, compares Bike, Auto, and Cab routes, or ranks Cheapest, Fastest, and Best Overall."
      );
    }

    async function sendChatQuestion(questionText) {
      const cleaned = String(questionText || "").trim();
      if (!cleaned) return;
      if (cleaned.length > 500) {
        appendChatBubble("assistant", "Please keep questions under 500 characters.", "ai-msg-error");
        return;
      }

      appendChatBubble("user", cleaned);
      if (aiChatInput) aiChatInput.value = "";

      if (state.activeMode === "demo") {
        appendChatBubble(
          "assistant",
          "Online Gemini AI is disabled while Offline Demo Mode is active. Switch back to Live Routing with internet and a configured API key to chat with Gemini.",
          "ai-msg-error"
        );
        return;
      }

      if (aiChatTyping) aiChatTyping.hidden = false;
      if (aiChatSendBtn) aiChatSendBtn.disabled = true;
      if (aiChatMessages) aiChatMessages.scrollTop = aiChatMessages.scrollHeight;

      try {
        const resp = await fetch("/api/ai/chat", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify({
            mode: "live",
            message: cleaned,
            history: state.aiChatHistory.slice(-8),
            context: buildAiComparisonContext(),
          }),
        });
        const data = await resp.json();
        if (!resp.ok || data.status !== "success" || !data.reply) {
          throw new Error(data.message || `AI Assistant unavailable (HTTP ${resp.status}).`);
        }

        state.aiChatHistory.push({ role: "user", text: cleaned });
        state.aiChatHistory.push({ role: "model", text: data.reply });
        if (state.aiChatHistory.length > 16) {
          state.aiChatHistory = state.aiChatHistory.slice(-16);
        }
        appendChatBubble("assistant", data.reply);
      } catch (err) {
        appendChatBubble(
          "assistant",
          err.message || "Unable to reach Google Gemini AI right now. Please try again shortly.",
          "ai-msg-error"
        );
      } finally {
        if (aiChatTyping) aiChatTyping.hidden = true;
        if (aiChatSendBtn) aiChatSendBtn.disabled = false;
        if (aiChatInput && typeof aiChatInput.focus === "function") aiChatInput.focus();
      }
    }

    aiChatFab.addEventListener("click", () => {
      setChatOpen(Boolean(aiChatPanel.hidden));
    });
    if (aiChatCloseBtn) {
      aiChatCloseBtn.addEventListener("click", () => setChatOpen(false));
    }
    if (aiChatClearBtn) {
      aiChatClearBtn.addEventListener("click", () => clearChatHistory());
    }
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !aiChatPanel.hidden) {
        setChatOpen(false);
      }
    });

    if (typeof aiChatPanel.querySelectorAll === "function") {
      aiChatPanel.querySelectorAll("[data-ai-prompt]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const prompt = btn.getAttribute("data-ai-prompt");
          if (prompt) sendChatQuestion(prompt);
        });
      });
    }

    if (aiChatForm) {
      aiChatForm.addEventListener("submit", (event) => {
        event.preventDefault();
        if (aiChatInput) {
          sendChatQuestion(aiChatInput.value);
        }
      });
    }

    syncActiveAiContext();
  }
})();
