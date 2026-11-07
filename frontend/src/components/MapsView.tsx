import { useEffect, useRef, useState } from "react";
import type { ProductSurface } from "../app/App";
import ProductSwitcher from "./ProductSwitcher";
import { createMapLayer, createMapTrip, deleteMapLayer, deleteMapTrip, getMapLayer, getMapMatrix, getMapsStatus, investigateMapLayer, investigateMapTrip, listMapLayers, listMapTrips, listProjects,
  optimizeMapRoute, optimizeMapTripSchedule, planMapRoute, queryMapLayer, scheduleMapTrip, searchMapPlaces, type MapLayer, type MapLayerDetail, type MapManualStop, type MapMatrix, type MapOptimizedTripSchedule, type MapPlace, type MapRoute, type MapSpatialQuery, type MapTrip, type MapTripSchedule, type Project } from "../lib/api";

type TravelMode = "driving" | "walking" | "cycling";

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Map provider request failed.";
}

function RouteGeometry({ route }: { route: MapRoute }) {
  const coordinates = route.geometry.coordinates;
  const longitudes = coordinates.map(point => point[0]);
  const latitudes = coordinates.map(point => point[1]);
  const minLon = Math.min(...longitudes), maxLon = Math.max(...longitudes);
  const minLat = Math.min(...latitudes), maxLat = Math.max(...latitudes);
  const spanLon = Math.max(maxLon - minLon, 0.00001), spanLat = Math.max(maxLat - minLat, 0.00001);
  const path = coordinates.map(([lon, lat], index) => `${index ? "L" : "M"}${15 + 70 * (lon - minLon) / spanLon},${85 - 70 * (lat - minLat) / spanLat}`).join(" ");
  return <svg className="maps-route-geometry" viewBox="0 0 100 100" role="img" aria-label="Provider route geometry without a basemap">
    <path d={path} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    <circle cx={15 + 70 * (coordinates[0][0] - minLon) / spanLon} cy={85 - 70 * (coordinates[0][1] - minLat) / spanLat} r="2.5" />
    <circle cx={15 + 70 * (coordinates[coordinates.length - 1][0] - minLon) / spanLon} cy={85 - 70 * (coordinates[coordinates.length - 1][1] - minLat) / spanLat} r="2.5" />
  </svg>;
}

function LayerGeometry({ layer }: { layer: MapLayerDetail }) {
  const [west, south, east, north] = layer.bbox;
  const x = (lon: number) => 10 + 80 * (lon - west) / Math.max(east - west, 0.00001);
  const y = (lat: number) => 90 - 80 * (lat - south) / Math.max(north - south, 0.00001);
  const path = (ring: number[][]) => ring.map(([lon, lat], index) => `${index ? "L" : "M"}${x(lon)},${y(lat)}`).join(" ");
  return <svg className="maps-layer-geometry" viewBox="0 0 100 100" role="img" aria-label={`Geometry preview for ${layer.name}, without a basemap`}>
    {layer.geojson.features.map((feature, index) => {
      const geometry = feature.geometry;
      if (geometry.type === "Point") return <circle key={index} cx={x(geometry.coordinates[0])} cy={y(geometry.coordinates[1])} r="2" />;
      if (geometry.type === "LineString") return <path key={index} d={path(geometry.coordinates)} fill="none" stroke="currentColor" strokeWidth="1.3" />;
      return <path key={index} d={geometry.coordinates.map(path).join(" ")} fill="currentColor" fillOpacity=".16" fillRule="evenodd" stroke="currentColor" strokeWidth=".8" />;
    })}
  </svg>;
}

export default function MapsView({ onMenuClick, onNavigate }: { onMenuClick: () => void; onNavigate: (surface: ProductSurface) => void }) {
  const [configured, setConfigured] = useState<boolean | null>(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<MapPlace[]>([]);
  const [stops, setStops] = useState<MapPlace[]>([]);
  const [mode, setMode] = useState<TravelMode>("driving");
  const [routes, setRoutes] = useState<MapRoute[]>([]);
  const [routeIndex, setRouteIndex] = useState(0);
  const [retrievedAt, setRetrievedAt] = useState<string | null>(null);
  const [busy, setBusy] = useState<"search" | "route" | "optimize" | "matrix" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [optimizationNote, setOptimizationNote] = useState<string | null>(null);
  const [matrix, setMatrix] = useState<MapMatrix | null>(null);
  const [matrixLabels, setMatrixLabels] = useState<string[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("");
  const [trips, setTrips] = useState<MapTrip[]>([]);
  const [layers, setLayers] = useState<MapLayer[]>([]);
  const [selectedLayer, setSelectedLayer] = useState<MapLayerDetail | null>(null);
  const [layerName, setLayerName] = useState("");
  const [layerFile, setLayerFile] = useState<File | null>(null);
  const [layerQuestion, setLayerQuestion] = useState("");
  const [spatialLongitude, setSpatialLongitude] = useState("");
  const [spatialLatitude, setSpatialLatitude] = useState("");
  const [spatialRadius, setSpatialRadius] = useState("1000");
  const [spatialResult, setSpatialResult] = useState<MapSpatialQuery | null>(null);
  const [layerBusy, setLayerBusy] = useState<string | null>(null);
  const layerFileInput = useRef<HTMLInputElement>(null);
  const [tripName, setTripName] = useState("");
  const [manualStops, setManualStops] = useState<MapManualStop[]>([]);
  const [stopLabel, setStopLabel] = useState("");
  const [stopLongitude, setStopLongitude] = useState("");
  const [stopLatitude, setStopLatitude] = useState("");
  const [stopWindowStart, setStopWindowStart] = useState("");
  const [stopWindowEnd, setStopWindowEnd] = useState("");
  const [stopDwell, setStopDwell] = useState("0");
  const [tripDeparture, setTripDeparture] = useState("");
  const [tripSchedule, setTripSchedule] = useState<MapTripSchedule | null>(null);
  const [optimizedTripSchedule, setOptimizedTripSchedule] = useState<MapOptimizedTripSchedule | null>(null);
  const [tripBusy, setTripBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void getMapsStatus().then(status => { if (active) setConfigured(status.configured); })
      .catch(cause => { if (active) { setConfigured(false); setError(errorText(cause)); } });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    void Promise.all([listProjects(), listMapTrips(), listMapLayers()]).then(([hubs, saved, savedLayers]) => {
      if (!active) return;
      setProjects(hubs); setProjectId(current => current || hubs[0]?.id || ""); setTrips(saved); setLayers(savedLayers);
    }).catch(cause => { if (active) setError(errorText(cause)); });
    return () => { active = false; };
  }, []);

  const search = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (query.trim().length < 2) return;
    setBusy("search"); setError(null);
    try {
      const result = await searchMapPlaces(query.trim());
      setResults(result.places);
    } catch (cause) { setError(errorText(cause)); }
    finally { setBusy(null); }
  };

  const addStop = (place: MapPlace) => {
    if (busy !== null || stops.length >= 12 || stops.some(item => item.id === place.id)) return;
    setStops(rows => [...rows, place]);
    setRoutes([]); setOptimizationNote(null); setMatrix(null);
  };

  const removeStop = (index: number) => {
    if (busy !== null) return;
    setStops(rows => rows.filter((_, current) => current !== index));
    setRoutes([]); setOptimizationNote(null); setMatrix(null);
  };

  const plan = async () => {
    setBusy("route"); setError(null);
    try {
      const result = await planMapRoute(stops.map(({longitude, latitude}) => ({longitude, latitude})), mode);
      setRoutes(result.routes); setRouteIndex(0); setRetrievedAt(result.retrieved_at);
      setOptimizationNote(null);
    } catch (cause) { setError(errorText(cause)); }
    finally { setBusy(null); }
  };

  const optimize = async () => {
    if (stops.length < 4) return;
    setBusy("optimize"); setError(null);
    try {
      const result = await optimizeMapRoute(stops.map(({longitude, latitude}) => ({longitude, latitude})), mode);
      setStops(current => result.order.map(index => current[index]));
      setRoutes([result.route]); setRouteIndex(0); setRetrievedAt(result.retrieved_at);
      setOptimizationNote(result.constraint_note);
      setMatrix(null);
    } catch (cause) { setError(errorText(cause)); }
    finally { setBusy(null); }
  };

  const calculateMatrix = async () => {
    if (stops.length < 2 || stops.length > 6) return;
    setBusy("matrix"); setError(null);
    try {
      const result = await getMapMatrix(stops.map(({longitude, latitude}) => ({longitude, latitude})), mode);
      setMatrix(result); setMatrixLabels(stops.map(stop => stop.name));
    } catch (cause) { setError(errorText(cause)); }
    finally { setBusy(null); }
  };

  const addManualStop = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const longitude = Number(stopLongitude), latitude = Number(stopLatitude);
    if (!stopLabel.trim() || !stopLongitude.trim() || !stopLatitude.trim() ||
        !Number.isFinite(longitude) || !Number.isFinite(latitude) ||
        longitude < -180 || longitude > 180 || latitude < -90 || latitude > 90 || manualStops.length >= 12) {
      setError("Enter a stop label and valid longitude/latitude coordinates."); return;
    }
    const dwell = Number(stopDwell);
    const earliest = stopWindowStart ? new Date(stopWindowStart) : null;
    const latest = stopWindowEnd ? new Date(stopWindowEnd) : null;
    if (!Number.isInteger(dwell) || dwell < 0 || dwell > 1440 ||
        (earliest && !Number.isFinite(earliest.getTime())) ||
        (latest && !Number.isFinite(latest.getTime())) ||
        (earliest && latest && latest < earliest)) {
      setError("Enter valid arrival windows in order and a dwell time from 0 to 1,440 minutes."); return;
    }
    setManualStops(rows => [...rows, { label: stopLabel.trim(), longitude, latitude,
      ...(earliest ? {window_start: earliest.toISOString()} : {}),
      ...(latest ? {window_end: latest.toISOString()} : {}),
      ...(dwell ? {dwell_minutes: dwell} : {}) }]);
    setStopLabel(""); setStopLongitude(""); setStopLatitude("");
    setStopWindowStart(""); setStopWindowEnd(""); setStopDwell("0"); setError(null);
  };

  const saveTrip = async () => {
    if (!projectId || tripName.trim().length < 2 || manualStops.length < 2) return;
    setTripBusy("save"); setError(null);
    try {
      const saved = await createMapTrip({ project_id: projectId, name: tripName.trim(), mode,
        origin: "user_entered", stops: manualStops });
      setTrips(rows => [saved, ...rows]); setTripName(""); setManualStops([]);
      setNotice("Trip saved. Route geometry and travel times are recalculated from the provider when requested.");
    } catch (cause) { setError(errorText(cause)); }
    finally { setTripBusy(null); }
  };

  const openTrip = (trip: MapTrip) => {
    setStops(trip.stops.map((stop, index) => ({ id: `${trip.id}-${index}`, name: stop.label,
      address: `${stop.latitude}, ${stop.longitude}`, latitude: stop.latitude, longitude: stop.longitude,
      feature_type: "user coordinate", provider: "user", temporary: false })));
    setMode(trip.mode); setRoutes([]); setRetrievedAt(null); setOptimizationNote(null); setMatrix(null);
    setNotice(`Opened “${trip.name}”. Calculate a fresh route if the provider is connected.`);
  };

  const investigateTrip = async (trip: MapTrip) => {
    setTripBusy(trip.id); setError(null);
    try {
      const run = await investigateMapTrip(trip.id);
      setNotice(`Trip investigation queued as Work Run ${run.id.slice(0, 8)}.`);
    } catch (cause) { setError(errorText(cause)); }
    finally { setTripBusy(null); }
  };

  const removeTrip = async (trip: MapTrip) => {
    setTripBusy(trip.id); setError(null);
    try { await deleteMapTrip(trip.id); setTrips(rows => rows.filter(row => row.id !== trip.id)); }
    catch (cause) { setError(errorText(cause)); }
    finally { setTripBusy(null); }
  };

  const checkTripSchedule = async (trip: MapTrip) => {
    const departure = tripDeparture ? new Date(tripDeparture) : null;
    if (!departure || !Number.isFinite(departure.getTime())) {
      setError("Choose a valid departure date and time before checking the schedule."); return;
    }
    setTripBusy(trip.id); setError(null); setTripSchedule(null); setOptimizedTripSchedule(null);
    try { setTripSchedule(await scheduleMapTrip(trip.id, departure.toISOString())); }
    catch (cause) { setError(errorText(cause)); }
    finally { setTripBusy(null); }
  };

  const optimizeTripSchedule = async (trip: MapTrip) => {
    const departure = tripDeparture ? new Date(tripDeparture) : null;
    if (!departure || !Number.isFinite(departure.getTime())) {
      setError("Choose a valid departure date and time before comparing stop orders."); return;
    }
    setTripBusy(trip.id); setError(null); setTripSchedule(null); setOptimizedTripSchedule(null);
    try { setOptimizedTripSchedule(await optimizeMapTripSchedule(trip.id, departure.toISOString())); }
    catch (cause) { setError(errorText(cause)); }
    finally { setTripBusy(null); }
  };

  const uploadLayer = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!projectId || !layerFile || layerName.trim().length < 2) return;
    if (layerFile.size > 300000) { setError("GeoJSON file must be 300 KB or smaller."); return; }
    setLayerBusy("upload"); setError(null);
    try {
      const geojson: unknown = JSON.parse(await layerFile.text());
      const saved = await createMapLayer({project_id: projectId, name: layerName.trim(), geojson});
      setLayers(rows => [saved, ...rows]); setSelectedLayer(await getMapLayer(saved.id)); setSpatialResult(null); setLayerName(""); setLayerFile(null);
      if (layerFileInput.current) layerFileInput.current.value = "";
      setNotice(`Layer “${saved.name}” saved with ${saved.feature_count} features.`);
    } catch (cause) { setError(errorText(cause)); }
    finally { setLayerBusy(null); }
  };

  const openLayer = async (layer: MapLayer) => {
    setLayerBusy(layer.id); setError(null);
    try { setSelectedLayer(await getMapLayer(layer.id)); setSpatialResult(null); }
    catch (cause) { setError(errorText(cause)); }
    finally { setLayerBusy(null); }
  };

  const removeLayer = async (layer: MapLayer) => {
    setLayerBusy(layer.id); setError(null);
    try {
      await deleteMapLayer(layer.id);
      setLayers(rows => rows.filter(row => row.id !== layer.id));
      setSelectedLayer(current => current?.id === layer.id ? null : current); setSpatialResult(null);
    } catch (cause) { setError(errorText(cause)); }
    finally { setLayerBusy(null); }
  };

  const investigateLayer = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedLayer || layerQuestion.trim().length < 10) return;
    setLayerBusy(selectedLayer.id); setError(null);
    try {
      const spatialContext = spatialResult?.layer_id === selectedLayer.id ? {
        longitude: spatialResult.query.longitude, latitude: spatialResult.query.latitude,
        radius_m: spatialResult.query.radius_m,
      } : {};
      const run = await investigateMapLayer(selectedLayer.id, {question: layerQuestion.trim(), ...spatialContext});
      setNotice(`Layer investigation queued as Work Run ${run.id.slice(0, 8)}. ${spatialResult ? "Falcon recomputed the full-layer spatial query and included bounded matches." : "The Run receives a bounded sample, not the full layer."}`);
    } catch (cause) { setError(errorText(cause)); }
    finally { setLayerBusy(null); }
  };

  const runSpatialQuery = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedLayer) return;
    const longitude = Number(spatialLongitude), latitude = Number(spatialLatitude), radius = Number(spatialRadius);
    if (!spatialLongitude.trim() || !spatialLatitude.trim() || !spatialRadius.trim() ||
        !Number.isFinite(longitude) || longitude < -180 || longitude > 180 ||
        !Number.isFinite(latitude) || latitude < -90 || latitude > 90 ||
        !Number.isFinite(radius) || radius < 0 || radius > 50000) {
      setError("Enter valid longitude, latitude, and a radius from 0 to 50,000 metres."); return;
    }
    setLayerBusy(selectedLayer.id); setError(null);
    try { setSpatialResult(await queryMapLayer(selectedLayer.id, longitude, latitude, radius)); }
    catch (cause) { setError(errorText(cause)); }
    finally { setLayerBusy(null); }
  };

  return <div className="maps-view maps-product" aria-label="Falcon Maps product">
    <header className="maps-header maps-product-topbar">
      <ProductSwitcher currentSurface="maps" onNavigate={onNavigate} variant="topbar" />
      <div><small>FALCON MAPS</small><h1>Search. Route. Arrive.</h1>
        <p>Provider places and travel estimates on a map-first stage. Geometry is real; an interactive basemap tile layer is not claimed.</p></div>
      <span>{configured === null ? "Checking provider…" : configured ? "Mapbox connected" : "Map provider disconnected"}</span>
    </header>
    {error && <div className="maps-message error" role="alert">{error}</div>}
    {notice && <div className="maps-message" role="status">{notice} {notice.includes("Work Run") && <button onClick={() => onNavigate("work")}>Open Work →</button>}</div>}
    {configured === false && <div className="maps-message"><h2>Maps needs a map-data provider</h2>
      <p>An operator must configure a Mapbox access token. Falcon will not invent places, routes, or travel times.</p></div>}
    {configured && <div className="maps-grid maps-stage">
      <section className="maps-search"><h2>Explore</h2>
        <form onSubmit={event => void search(event)}><input aria-label="Search places" placeholder="Search an address or place" value={query} onChange={event => setQuery(event.target.value)} maxLength={120} />
          <button disabled={busy !== null || query.trim().length < 2}>Search</button></form>
        {busy === "search" && <p role="status">Searching provider…</p>}
        {results.length === 0 && busy !== "search" && <p>Search for a place to add route stops.</p>}
        {results.map(place => <article key={place.id || `${place.longitude},${place.latitude}`}>
          <strong>{place.name}</strong><small>{place.address}</small><small>{place.feature_type} · Mapbox temporary result</small>
          <button disabled={busy !== null || stops.length >= 12 || stops.some(item => item.id === place.id)} onClick={() => addStop(place)}>Add stop</button>
        </article>)}
      </section>
      <section className="maps-canvas"><h2>Live route stage</h2>
        {routes.length ? <><RouteGeometry route={routes[routeIndex]} />
          <p>Provider route geometry. Interactive street tiles are not connected yet.</p></>
          : <div className="maps-canvas-empty">Choose at least two places to calculate a route.</div>}
      </section>
      <section className="maps-itinerary"><h2>Route plan</h2>
        <ol>{stops.map((place, index) => <li key={`${place.id}-${index}`}>
          <span>{place.name}</span><button disabled={busy !== null} onClick={() => removeStop(index)} aria-label={`Remove ${place.name}`}>Remove</button>
        </li>)}</ol>
        <label htmlFor="maps-mode">Travel mode</label>
        <select id="maps-mode" value={mode} onChange={event => { setMode(event.target.value as TravelMode); setRoutes([]); setOptimizationNote(null); setMatrix(null); }}>
          <option value="driving">Driving</option><option value="walking">Walking</option><option value="cycling">Cycling</option>
        </select>
        <button disabled={stops.length < 2 || busy !== null} onClick={() => void plan()}>{busy === "route" ? "Calculating…" : "Calculate routes"}</button>
        <button disabled={stops.length < 4 || busy !== null} onClick={() => void optimize()}>{busy === "optimize" ? "Optimizing…" : "Optimize middle stops"}</button>
        <button disabled={stops.length < 2 || stops.length > 6 || busy !== null} onClick={() => void calculateMatrix()}>{busy === "matrix" ? "Calculating matrix…" : "Compare all stop pairs"}</button>
        {stops.length > 6 && <p>The travel matrix is limited to six stops per request.</p>}
        {optimizationNote && <p role="status">{optimizationNote}</p>}
        {matrix && <div className="maps-matrix"><h3>Travel matrix</h3>
          <p>{matrix.note} Retrieved {new Date(matrix.retrieved_at).toLocaleString()}.</p>
          <div className="maps-matrix-scroll"><table><caption>Provider travel time and distance from each row to each column</caption>
            <thead><tr><th scope="col">From ↓ / To →</th>{matrixLabels.map((label, index) => <th scope="col" key={index}>{label}</th>)}</tr></thead>
            <tbody>{matrixLabels.map((label, row) => <tr key={row}><th scope="row">{label}</th>
              {matrix.durations_s[row].map((duration, column) => <td key={column}>{duration === null || matrix.distances_m[row][column] === null
                ? "No route" : <>{Math.round(duration / 60)} min<br />{(matrix.distances_m[row][column]! / 1000).toFixed(1)} km</>}</td>)}</tr>)}</tbody>
          </table></div>
        </div>}
        {routes.length > 0 && <div className="maps-route-results"><h3>Provider routes</h3>
          {routes.map((route, index) => <button key={index} className={routeIndex === index ? "active" : ""} onClick={() => setRouteIndex(index)}>
            Route {index + 1} · {(route.distance_m / 1000).toFixed(1)} km · {Math.round(route.duration_s / 60)} min
          </button>)}
          <small>Mapbox · Retrieved {retrievedAt ? new Date(retrievedAt).toLocaleString() : "unknown"}. Travel times can change.</small>
        </div>}
      </section>
    </div>}
    <section className="maps-trips"><h2>Saved Trips</h2>
      <p>Trips store only coordinates and labels you enter yourself. Temporary Mapbox search results and route geometry are not saved.</p>
      <div className="maps-trip-builder"><div>
        <label htmlFor="maps-trip-hub">Hub</label><select id="maps-trip-hub" value={projectId} onChange={event => setProjectId(event.target.value)}>
          {!projects.length && <option value="">No Hubs yet</option>}
          {projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}
        </select>
        {!projects.length && <button onClick={() => onNavigate("projects")}>Create a Hub →</button>}
        <label htmlFor="maps-trip-name">Trip name</label><input id="maps-trip-name" maxLength={160} value={tripName} onChange={event => setTripName(event.target.value)} placeholder="Site visits" />
        <p>Manually enter each stop's coordinates. Longitude is east/west; latitude is north/south.</p>
        <form onSubmit={addManualStop} className="maps-manual-stop">
          <input aria-label="Stop label" placeholder="Stop label" maxLength={160} value={stopLabel} onChange={event => setStopLabel(event.target.value)} />
          <input aria-label="Longitude" placeholder="Longitude" inputMode="decimal" value={stopLongitude} onChange={event => setStopLongitude(event.target.value)} />
          <input aria-label="Latitude" placeholder="Latitude" inputMode="decimal" value={stopLatitude} onChange={event => setStopLatitude(event.target.value)} />
          <label>Earliest arrival <input type="datetime-local" value={stopWindowStart} onChange={event => setStopWindowStart(event.target.value)} /></label>
          <label>Latest arrival <input type="datetime-local" value={stopWindowEnd} onChange={event => setStopWindowEnd(event.target.value)} /></label>
          <label>Dwell (minutes) <input type="number" min="0" max="1440" value={stopDwell} onChange={event => setStopDwell(event.target.value)} /></label>
          <button disabled={manualStops.length >= 12}>Add stop</button>
        </form>
        <p>Appointment windows are user-entered local times, saved with timezone offsets. They are not verified business opening hours.</p>
        <ol>{manualStops.map((stop, index) => <li key={index}>{stop.label} · {stop.latitude}, {stop.longitude}
          {stop.window_start && <> · earliest {new Date(stop.window_start).toLocaleString()}</>}
          {stop.window_end && <> · latest {new Date(stop.window_end).toLocaleString()}</>}
          {stop.dwell_minutes ? <> · {stop.dwell_minutes} min dwell</> : null}
          <button onClick={() => setManualStops(rows => rows.filter((_, current) => current !== index))}>Remove</button></li>)}</ol>
        <button disabled={!projectId || tripName.trim().length < 2 || manualStops.length < 2 || tripBusy !== null} onClick={() => void saveTrip()}>Save Trip</button>
      </div><div><h3>Your Trips</h3>
        <label htmlFor="maps-trip-departure">Departure for schedule check</label>
        <input id="maps-trip-departure" type="datetime-local" value={tripDeparture} onChange={event => { setTripDeparture(event.target.value); setTripSchedule(null); setOptimizedTripSchedule(null); }} />
        <small>Provider travel estimates are retrieved when you check. They are not a guarantee for your selected departure time.</small>
        {!trips.length && <p>No saved Trips yet.</p>}
        {trips.map(trip => <article key={trip.id}><strong>{trip.name}</strong><small>{trip.stops.length} manual stops · {trip.mode} · {new Date(trip.updated_at).toLocaleString()}</small>
          <div><button disabled={busy !== null} onClick={() => openTrip(trip)}>Open</button>
            <button disabled={tripBusy === trip.id} onClick={() => void investigateTrip(trip)}>Investigate in Work</button>
            <button disabled={configured !== true || tripBusy !== null || !tripDeparture} onClick={() => void checkTripSchedule(trip)}>Check schedule</button>
            <button disabled={configured !== true || tripBusy !== null || !tripDeparture || trip.stops.length > 6} onClick={() => void optimizeTripSchedule(trip)}>Compare window-aware orders</button>
            <button disabled={tripBusy === trip.id} onClick={() => void removeTrip(trip)}>Delete</button></div>
          {trip.stops.length > 6 && <small>Window-aware order comparison is limited to six stops.</small>}
        </article>)}
        {tripSchedule && <div className="maps-schedule" role="status"><h3>{tripSchedule.trip_name}: {tripSchedule.feasible_for_user_windows ? "windows met" : "window conflict"}</h3>
          <small>{tripSchedule.provider} estimates retrieved {new Date(tripSchedule.retrieved_at).toLocaleString()}. {tripSchedule.note}</small>
          <ol>{tripSchedule.stops.map(stop => <li key={stop.stop_index}><strong>{stop.label}</strong> · arrive {new Date(stop.arrival_at).toLocaleString()} · begin {new Date(stop.service_start_at).toLocaleString()} · leave {new Date(stop.departure_at).toLocaleString()}
            {stop.wait_s > 0 && <> · wait {Math.round(stop.wait_s / 60)} min</>}
            {!stop.window_met && <> · misses latest arrival</>}</li>)}</ol>
        </div>}
        {optimizedTripSchedule && <div className="maps-schedule" role="status"><h3>{optimizedTripSchedule.trip_name}: {optimizedTripSchedule.schedule.feasible_for_user_windows ? "feasible order found" : "no order meets every window"}</h3>
          <small>{optimizedTripSchedule.provider} matrix retrieved {new Date(optimizedTripSchedule.retrieved_at).toLocaleString()}. {optimizedTripSchedule.feasible_candidates} feasible of {optimizedTripSchedule.reachable_candidates} reachable orders. {optimizedTripSchedule.note}</small>
          <p>Suggested order: {optimizedTripSchedule.schedule.stops.map(stop => stop.label).join(" → ")}</p>
          <ol>{optimizedTripSchedule.schedule.stops.map(stop => <li key={stop.stop_index}><strong>{stop.label}</strong> · arrive {new Date(stop.arrival_at).toLocaleString()} · leave {new Date(stop.departure_at).toLocaleString()}
            {!stop.window_met && <> · misses latest arrival by {Math.ceil(stop.late_s / 60)} min</>}</li>)}</ol>
          <small>This comparison does not change the saved Trip.</small>
        </div>}
      </div></div>
    </section>
    <section className="maps-layers"><div><h2>GeoJSON layers</h2>
      <p>Upload your own WGS84 Point, LineString, or Polygon FeatureCollection to a Hub. This feature works without a map provider; previews do not include a basemap.</p>
      <form onSubmit={event => void uploadLayer(event)}>
        <label htmlFor="maps-layer-name">Layer name</label><input id="maps-layer-name" value={layerName} onChange={event => setLayerName(event.target.value)} maxLength={160} placeholder="Store locations" />
        <label htmlFor="maps-layer-file">GeoJSON file (300 KB max)</label><input ref={layerFileInput} id="maps-layer-file" type="file" accept=".geojson,.json,application/geo+json,application/json" onChange={event => setLayerFile(event.target.files?.[0] || null)} />
        <button disabled={!projectId || !layerFile || layerName.trim().length < 2 || layerBusy !== null}>{layerBusy === "upload" ? "Uploading…" : "Save layer to selected Hub"}</button>
      </form>
      {!projects.length && <p>Create a Hub above before uploading a layer.</p>}
    </div><div><h3>Your layers</h3>
      {!layers.length && <p>No layers uploaded yet.</p>}
      {layers.map(layer => <article key={layer.id}><strong>{layer.name}</strong><small>{layer.feature_count} features · {projects.find(project => project.id === layer.project_id)?.name || "Hub"} · {new Date(layer.created_at).toLocaleString()}</small>
        <button disabled={layerBusy !== null} onClick={() => void openLayer(layer)}>Preview</button>
        <button disabled={layerBusy !== null} onClick={() => void removeLayer(layer)}>Delete</button>
      </article>)}
      {selectedLayer && <div className="maps-layer-preview"><h3>{selectedLayer.name}</h3><LayerGeometry layer={selectedLayer} />
        <small>Geometry-only preview · bounds {selectedLayer.bbox.map(value => value.toFixed(3)).join(", ")} · no basemap</small>
        <form onSubmit={event => void runSpatialQuery(event)}><h3>Query the full layer</h3>
          <p>Find uploaded points near a coordinate and polygons containing it. Lines are not evaluated.</p>
          <label htmlFor="maps-query-longitude">Longitude</label><input id="maps-query-longitude" inputMode="decimal" value={spatialLongitude} onChange={event => { setSpatialLongitude(event.target.value); setSpatialResult(null); }} placeholder="73.05" />
          <label htmlFor="maps-query-latitude">Latitude</label><input id="maps-query-latitude" inputMode="decimal" value={spatialLatitude} onChange={event => { setSpatialLatitude(event.target.value); setSpatialResult(null); }} placeholder="33.69" />
          <label htmlFor="maps-query-radius">Point radius (metres)</label><input id="maps-query-radius" inputMode="decimal" value={spatialRadius} onChange={event => { setSpatialRadius(event.target.value); setSpatialResult(null); }} />
          <button disabled={layerBusy !== null}>Query layer</button>
        </form>
        {spatialResult && <div role="status"><h3>{spatialResult.matches.length} matches</h3>
          <small>Checked all {spatialResult.evaluated_features} user-uploaded features; {spatialResult.unsupported_line_features} lines not evaluated. Point distance is great-circle; polygon containment is planar.</small>
          {spatialResult.matches.map(match => <article key={match.feature_index}><strong>{String(match.properties.name || `Feature ${match.feature_index + 1}`)}</strong>
            <small>{match.match === "within_radius" ? `${match.distance_m?.toFixed(1)} m from query` : "Coordinate inside polygon"}</small></article>)}
        </div>}
        <form onSubmit={event => void investigateLayer(event)}><label htmlFor="maps-layer-question">Ask Falcon to investigate this layer in Work</label>
          <input id="maps-layer-question" value={layerQuestion} onChange={event => setLayerQuestion(event.target.value)} maxLength={1000} placeholder="Which locations warrant closer research?" />
          <button disabled={layerQuestion.trim().length < 10 || layerBusy !== null}>Start Work Run</button></form>
        <small>With a query result, Work recomputes the full-layer match and receives bounded match records; otherwise it receives up to 20 sample features. It must disclose limits and verify external claims.</small></div>}
    </div></section>
  </div>;
}
