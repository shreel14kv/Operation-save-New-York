"""Domain constants for Operation: Save New York."""

from __future__ import annotations

NYC_BOROUGH_CENTERS = {
    "Manhattan": (40.7580, -73.9855),
    "Brooklyn": (40.6782, -73.9442),
    "Queens": (40.7282, -73.7949),
    "Bronx": (40.8448, -73.8648),
    "Staten Island": (40.5795, -74.1502),
}

NYC_LOCALITIES = [
    {"name": "Midtown Manhattan", "borough": "Manhattan", "lat": 40.7549, "lng": -73.9840},
    {"name": "Lower Manhattan", "borough": "Manhattan", "lat": 40.7075, "lng": -74.0113},
    {"name": "Upper East Side", "borough": "Manhattan", "lat": 40.7736, "lng": -73.9566},
    {"name": "Upper West Side", "borough": "Manhattan", "lat": 40.7870, "lng": -73.9754},
    {"name": "Harlem", "borough": "Manhattan", "lat": 40.8116, "lng": -73.9465},
    {"name": "Chelsea", "borough": "Manhattan", "lat": 40.7465, "lng": -74.0014},
    {"name": "SoHo", "borough": "Manhattan", "lat": 40.7233, "lng": -74.0030},
    {"name": "Downtown Brooklyn", "borough": "Brooklyn", "lat": 40.6960, "lng": -73.9845},
    {"name": "Williamsburg", "borough": "Brooklyn", "lat": 40.7081, "lng": -73.9571},
    {"name": "Brooklyn Heights", "borough": "Brooklyn", "lat": 40.6958, "lng": -73.9936},
    {"name": "Park Slope", "borough": "Brooklyn", "lat": 40.6710, "lng": -73.9814},
    {"name": "DUMBO", "borough": "Brooklyn", "lat": 40.7033, "lng": -73.9881},
    {"name": "Astoria", "borough": "Queens", "lat": 40.7644, "lng": -73.9235},
    {"name": "Long Island City", "borough": "Queens", "lat": 40.7447, "lng": -73.9485},
    {"name": "Flushing", "borough": "Queens", "lat": 40.7675, "lng": -73.8331},
    {"name": "Jamaica", "borough": "Queens", "lat": 40.7027, "lng": -73.7890},
    {"name": "South Bronx", "borough": "Bronx", "lat": 40.8164, "lng": -73.9175},
    {"name": "Fordham", "borough": "Bronx", "lat": 40.8615, "lng": -73.8985},
    {"name": "Riverdale", "borough": "Bronx", "lat": 40.8968, "lng": -73.9140},
    {"name": "St. George", "borough": "Staten Island", "lat": 40.6437, "lng": -74.0736},
    {"name": "New Dorp", "borough": "Staten Island", "lat": 40.5734, "lng": -74.1173},
    {"name": "Tottenville", "borough": "Staten Island", "lat": 40.5082, "lng": -74.2421},
]

LOCALITY_LOOKUP = {item["name"].lower(): item for item in NYC_LOCALITIES}

INCIDENT_TYPES = [
    "Fire",
    "Explosion",
    "Structural Collapse",
    "Gas Leak / Hazmat",
    "Flood / Power Outage",
    "Medical / Mass Casualty",
    "Traffic / Transit Disruption",
    "Earthquake / Severe Weather",
]

CATEGORY_MEDIA = {
    "Fire": {
        "image": "img/photos/categories/cat-fire.jpg",
        "fallback": "img/fallbacks/fallback-category.svg",
        "icon": "bi-fire",
        "alt": "Firefighters in protective gear responding along an urban New York City street",
        "caption": "Urban Fire & Smoke Response",
    },
    "Explosion": {
        "image": "img/photos/categories/cat-explosion.jpg",
        "fallback": "img/fallbacks/fallback-category.svg",
        "icon": "bi-exclamation-diamond-fill",
        "alt": "Emergency fire apparatus suppressing heavy smoke and flames at a building incident",
        "caption": "Blast & High-Intensity Hazard",
    },
    "Structural Collapse": {
        "image": "img/photos/categories/cat-collapse.jpg",
        "fallback": "img/fallbacks/fallback-category.svg",
        "icon": "bi-building-exclamation",
        "alt": "Urban search and rescue responders cutting concrete during structural collapse training",
        "caption": "Building & Infrastructure Rescue",
    },
    "Gas Leak / Hazmat": {
        "image": "img/photos/categories/cat-hazmat.jpg",
        "fallback": "img/fallbacks/fallback-category.svg",
        "icon": "bi-droplet-half",
        "alt": "Hazardous materials response personnel securing protective decontamination suits",
        "caption": "Hazmat & Utility Leak Containment",
    },
    "Flood / Power Outage": {
        "image": "img/photos/categories/cat-flood.jpg",
        "fallback": "img/fallbacks/fallback-category.svg",
        "icon": "bi-lightning-charge-fill",
        "alt": "Emergency responders navigating a flooded urban street in a rescue airboat",
        "caption": "Flooding & Power Disruption",
    },
    "Medical / Mass Casualty": {
        "image": "img/photos/categories/cat-medical.jpg",
        "fallback": "img/fallbacks/fallback-category.svg",
        "icon": "bi-heart-pulse-fill",
        "alt": "EMS paramedics and emergency crews assisting a patient beside an ambulance",
        "caption": "Emergency Medical & Triage",
    },
    "Traffic / Transit Disruption": {
        "image": "img/photos/categories/cat-traffic.jpg",
        "fallback": "img/fallbacks/fallback-category.svg",
        "icon": "bi-cone-striped",
        "alt": "Rescue responders extracting an occupant safely during a vehicle crash response",
        "caption": "Road Accident & Transit Safety",
    },
    "Earthquake / Severe Weather": {
        "image": "img/photos/categories/cat-earthquake.jpg",
        "fallback": "img/fallbacks/fallback-category.svg",
        "icon": "bi-tsunami",
        "alt": "Rescue crane and emergency crews stabilizing a tilted building after an earthquake",
        "caption": "Earthquake & Natural Disasters",
    },
}

SEVERITIES = ["Critical", "High", "Medium", "Low"]

SEVERITY_META = {
    "Critical": {
        "color": "#dc2626",
        "bg": "danger",
        "badge_class": "badge-critical",
        "order": 1,
    },
    "High": {
        "color": "#ea580c",
        "bg": "warning",
        "badge_class": "badge-high",
        "order": 2,
    },
    "Medium": {
        "color": "#ca8a04",
        "bg": "info",
        "badge_class": "badge-medium",
        "order": 3,
    },
    "Low": {
        "color": "#0284c7",
        "bg": "primary",
        "badge_class": "badge-low",
        "order": 4,
    },
}

INCIDENT_STATUSES = ["Reported", "Dispatched", "In Progress", "Resolved"]

STATUS_META = {
    "Reported": {"badge_class": "status-reported", "step": 1},
    "Dispatched": {"badge_class": "status-dispatched", "step": 2},
    "In Progress": {"badge_class": "status-progress", "step": 3},
    "Resolved": {"badge_class": "status-resolved", "step": 4},
}

VERIFICATION_STATUSES = ["Pending", "Approved", "Rejected"]

ROLES = ["reporter", "coordinator", "responder"]

VOLUNTEER_STATUSES = [
    "Application Received",
    "Pending Verification",
    "Approved",
    "Assigned",
    "Completed",
    "Rejected",
]

VOLUNTEER_AVAILABILITY = [
    "Available Now",
    "Available Later Today",
    "On Standby",
    "Unavailable",
]

VOLUNTEER_SKILLS = [
    "First Aid / CPR",
    "Search & Rescue",
    "Evacuation & Crowd Support",
    "Medical / Nursing",
    "Supply & Shelter Logistics",
    "Multilingual Translation",
    "Communications & Tech",
    "Debris & Utility Support",
]

VOLUNTEER_ROLES = [
    "Field Relief Support",
    "Medical Triage Aide",
    "Supply & Shelter Coordinator",
    "Evacuation Guide",
    "Communications Liaison",
]

SAFETY_INSTRUCTIONS_BY_TYPE = {
    "Fire": [
        "Evacuate the immediate building using stairwells — never use elevators.",
        "Stay low beneath smoke layers and cover nose and mouth with a damp cloth.",
        "Keep clear of emergency vehicle lanes and assemble at least 300 feet upwind.",
    ],
    "Explosion": [
        "Move away from windows, glass storefronts, and unstable structures immediately.",
        "Avoid the blast perimeter to keep access open for Fantastic Four & emergency response units.",
        "Watch for secondary hazards, fallen power lines, and gas odors; report injuries via OSNY.",
    ],
    "Structural Collapse": [
        "Exit compromised buildings immediately if safe, or take cover under sturdy framing.",
        "Do not re-enter damaged structures or attempt heavy debris removal without rescue teams.",
        "Use whistles or phone flashlights to signal responders if trapped.",
    ],
    "Gas Leak / Hazmat": [
        "Do NOT ignite flames, operate light switches, or use sparks/vehicles near the odor zone.",
        "Move upwind immediately or shelter indoors with windows and HVAC vents sealed if advised.",
        "Follow NYC Emergency Management perimeter evacuations without delay.",
    ],
    "Flood / Power Outage": [
        "Avoid walking or driving through floodwaters or near downed electrical cables.",
        "Turn off main breakers if water approaches electrical panels and stay on higher floors.",
        "Conserve mobile battery for verified emergency updates.",
    ],
    "Medical / Mass Casualty": [
        "Keep roadways clear for NYC EMS and trauma response units.",
        "Only provide basic first aid if trained and the scene is confirmed safe.",
        "Follow responder staging instructions at the nearest triage perimeter.",
    ],
    "Traffic / Transit Disruption": [
        "Avoid the affected corridor and follow official traffic rerouting directives.",
        "Use alternate transit lines and allow emergency responders clear right-of-way.",
    ],
    "Earthquake / Severe Weather": [
        "During shaking: Drop, Cover under sturdy furniture, and Hold On away from glass and exterior walls.",
        "After shaking stops, evacuate damaged structures carefully and avoid downed utility lines.",
        "Monitor verified local emergency advisories before returning indoors.",
    ],
}


def resolve_locality_coords(locality: str | None, borough: str | None) -> tuple[float, float]:
    """Return representative coordinates for a locality or fallback borough."""
    if locality:
        match = LOCALITY_LOOKUP.get(locality.strip().lower())
        if match:
            return match["lat"], match["lng"]
    if borough and borough in NYC_BOROUGH_CENTERS:
        return NYC_BOROUGH_CENTERS[borough]
    return NYC_BOROUGH_CENTERS["Manhattan"]
