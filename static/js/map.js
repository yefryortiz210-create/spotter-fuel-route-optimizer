'use strict';

const form = document.querySelector('#route-form');
const button = document.querySelector('#submit');
const status = document.querySelector('#status');
const map = L.map('map').setView([39.5, -98.35], 4);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 19,
}).addTo(map);
const routeLayers = L.featureGroup().addTo(map);
const number = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 });
const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });

function text(id, value) {
    document.getElementById(id).textContent = value;
}

function marker(coordinates, color, label) {
    // GeoJSON is longitude-first; Leaflet markers are latitude-first.
    const [longitude, latitude] = coordinates;
    const popup = document.createElement('span');
    popup.textContent = label;
    L.circleMarker([latitude, longitude], {
        radius: 8, color: '#fff', weight: 2, fillColor: color, fillOpacity: 1,
    }).bindPopup(popup).addTo(routeLayers);
}

function renderStops(stops) {
    const list = document.querySelector('#stops');
    list.replaceChildren();
    text('stop-count', stops.length);
    if (!stops.length) {
        list.textContent = 'No refueling required for this trip.';
        return;
    }
    stops.forEach((stop, index) => {
        const card = document.createElement('article');
        card.className = 'stop-card';
        const heading = document.createElement('h3');
        heading.textContent = `${index + 1}. ${stop.name}`;
        card.append(heading);
        const details = [
            `${stop.city}, ${stop.state} · mile ${number.format(stop.distance_miles)}`,
            `${money.format(stop.price_per_gallon)}/gal · ${number.format(stop.gallons_purchased)} gal to buy`,
            `Arrival ${number.format(stop.arrival_fuel_gallons)} gal → departure ${number.format(stop.departure_fuel_gallons)} gal`,
        ];
        details.forEach(detail => {
            const p = document.createElement('p');
            p.textContent = detail;
            card.append(p);
        });
        const cost = document.createElement('b');
        cost.textContent = money.format(stop.cost);
        card.append(cost);
        list.append(card);
        marker(stop.coordinates, '#d58a25', `${stop.name} · ${money.format(stop.price_per_gallon)}/gal`);
    });
}

function renderRoute(result) {
    const plan = result.fuel_plan;
    routeLayers.clearLayers();
    L.geoJSON(result.route_geometry, { style: { color: '#166344', weight: 5, opacity: .9 } }).addTo(routeLayers);
    marker(result.start.coordinates, '#17845b', result.start.label);
    marker(result.finish.coordinates, '#243a50', result.finish.label);
    renderStops(plan.fuel_stops);
    map.fitBounds(routeLayers.getBounds(), { padding: [35, 35], maxZoom: 14 });
    text('route-title', `${result.start.label} → ${result.finish.label}`);
    text('distance', `${number.format(result.distance_miles)} mi`);
    text('duration', `${number.format(result.duration_hours)} hr`);
    text('consumed', `${number.format(plan.total_fuel_consumed_gallons)} gal`);
    text('cost', money.format(plan.total_fuel_cost));
    text('metadata', `${result.metadata.external_api_calls} external API calls · ${number.format(result.metadata.execution_time_ms)} ms`);
    text('assumption', result.optimization.includes_driving_detours ? 'Driving detours included.' : 'Station detours are not included in route estimates.');
}

form.addEventListener('submit', async event => {
    event.preventDefault();
    button.disabled = true;
    status.className = '';
    status.textContent = 'Calculating route and fuel stops…';
    try {
        const response = await fetch(form.dataset.url, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': form.elements.csrfmiddlewaretoken.value,
            },
            body: JSON.stringify({
                start: form.elements.start.value.trim(),
                finish: form.elements.finish.value.trim(),
                initial_fuel_gallons: Number(document.querySelector('#initial-fuel').value),
            }),
        });
        const result = await response.json().catch(() => null);
        if (!response.ok) {
            throw new Error(result?.error?.message || `Request failed (HTTP ${response.status}).`);
        }
        renderRoute(result);
        status.textContent = 'Route calculated successfully.';
    } catch (error) {
        status.className = 'error';
        status.textContent = `${error.message} Any displayed route is from the last successful request.`;
    } finally {
        button.disabled = false;
    }
});
