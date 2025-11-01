
# Sentinel Prospecting 🏔️⛏️

An intelligent gold prospecting platform that combines river flow analysis, LIDAR terrain processing, historic mine data, and legal claim verification to identify optimal prospecting targets.

**Powered by sentinelpeaksolutions.com**

## 🎯 Features

- **Sentinel Hotspot Index**: 0-100 scoring algorithm combining 7 key factors
- **Flow Window Detection**: Identifies optimal 2-8 week windows after high-flow events
- **LIDAR Analysis**: Processes LAZ/LAS files to find bars, bedrock features, and crevices
- **Legal Verification**: BLM MLRS claim overlay to avoid trespass
- **Historic Context**: USGS MRDS mine density analysis
- **Multi-Format Export**: GPX, KML, GeoJSON, and printable PDF field sheets
- **Real-Time Data**: Live USGS gauge flows and NOAA predictions

## 🚀 Quick Start

```bash
# Start the platform
make dev

# In another terminal, seed demo data
make demo

# Open your browser to
http://localhost:3000
```

### First Steps
1. Draw a bounding box on the map to generate targets
2. Click on hotspot pins to view detailed scoring
3. Export selected targets for field use
4. Upload your own LIDAR/claims data via the API

## 🏗️ Architecture

### Tech Stack
- **Frontend**: Next.js 14, TypeScript, MapLibre GL, Tailwind CSS
- **Backend**: FastAPI (Python 3.11)
- **Database**: PostGIS (PostgreSQL 16) + pgvector for semantic search
- **Processing**: Celery + Redis for async LIDAR/data tasks
- **Spatial**: PDAL, GDAL, Rasterio for geospatial processing

### Services
- `web`: Next.js frontend on port 3000
- `api`: FastAPI backend on port 8000
- `worker`: Celery workers for background processing
- `db`: PostGIS database
- `redis`: Task queue and caching

## 📊 Hotspot Index Algorithm

The Sentinel Hotspot Index (0-100) is calculated using:

```
H = 100 × [
  0.30 × FlowWindow +
  0.18 × ConfluenceBonus +
  0.16 × InsideBend +
  0.14 × LidarBareBar +
  0.12 × HistoricDensity -
  0.06 × AccessPenalty -
  0.04 × LegalRisk
]
```

### Component Scoring
- **FlowWindow**: Triangular function peaking 28 days post-flood
- **ConfluenceBonus**: Distance-weighted to tributary junctions
- **InsideBend**: River curvature analysis for deposition zones
- **LidarBareBar**: Slope, roughness, and curvature from DSM/DTM
- **HistoricDensity**: KDE of MRDS gold mine locations
- **AccessPenalty**: Distance to roads/trails
- **LegalRisk**: Active claim and private land intersections

## 📡 API Endpoints

### Gauges & Flows
- `GET /api/gauges` - List stream gauges
- `GET /api/flows/{gauge_id}` - Historical flow data
- `GET /api/gauges/{gauge_id}/windows` - Optimal prospecting windows

### Target Generation
- `POST /api/targets/generate` - Generate scored hotspots for bbox
- `GET /api/targets` - Retrieve targets with filtering
- `PATCH /api/targets/{id}` - Update visit logs

### Data Ingestion
- `POST /api/ingest/lidar` - Upload LAZ/LAS or GeoTIFF files
- `POST /api/ingest/mlrs` - Import BLM claims (GeoJSON)
- `POST /api/ingest/mrds` - Import historic mines

### Export
- `POST /api/export` - Export as GPX/KML/GeoJSON/PDF

## 🗺️ Data Sources

### Integrated APIs
- **USGS NWIS**: Real-time gauge data
- **BLM MLRS**: Mining claim polygons
- **USGS 3DEP**: LIDAR elevation tiles

### Supported Uploads
- **LIDAR**: LAZ/LAS point clouds, DSM/DTM GeoTIFFs
- **Claims**: MLRS GeoJSON exports
- **Mines**: MRDS CSV/GeoJSON
- **Waypoints**: GPX, KML, GeoJSON

## 🔧 Development

### Commands
```bash
make dev      # Start all services
make demo     # Seed demo data
make stop     # Stop services
make clean    # Remove volumes and data
make logs     # View logs
make shell    # API shell access
```

### Environment Variables
```bash
DATABASE_URL=postgresql://postgres:postgres@db:5432/sentinel_prospecting
REDIS_URL=redis://redis:6379/0
NEXT_PUBLIC_API_URL=http://localhost:8000
```

### Project Structure
```
├── services/
│   ├── api/           # FastAPI backend
│   │   ├── models/    # SQLAlchemy models
│   │   ├── routers/   # API endpoints
│   │   ├── services/  # Business logic
│   │   ├── workers/   # Celery tasks
│   │   └── external/  # API clients
│   └── web/           # Next.js frontend
│       ├── app/       # Pages and layouts
│       └── components/# React components
├── data/              # Upload/export storage
├── scripts/           # Utility scripts
└── docker-compose.yml
```

## ⚖️ Legal & Safety

**IMPORTANT DISCLAIMERS:**

1. **Respect Property Rights**: Always verify land ownership and claim status before prospecting
2. **Follow Regulations**: Use hand tools only where required by law
3. **California Specific**: No motorized suction dredging in California waters
4. **Claim Boundaries**: Never work another person's active mining claim
5. **Environmental**: Follow Leave No Trace principles

This tool provides information only. Users are responsible for:
- Verifying all legal requirements
- Obtaining necessary permits
- Respecting private property
- Following local regulations
- Practicing safe prospecting methods

## 🔮 Roadmap

### Near Term
- [ ] Mobile responsive design
- [ ] Offline mode with downloadable tiles
- [ ] Weather overlay integration
- [ ] Sample log tracking

### Future
- [ ] Machine learning for success prediction
- [ ] Drone imagery processing
- [ ] Community heat maps
- [ ] iOS/Android native apps

## 📝 License

Copyright © 2024 Sentinel Peak Solutions
All rights reserved.

## 🙏 Acknowledgments

Data provided by:
- USGS National Water Information System
- BLM Mining Land Report System
- USGS Mineral Resources Data System
- OpenStreetMap Contributors

---

**Powered by [sentinelpeaksolutions.com](https://sentinelpeaksolutions.com)**

*Happy prospecting! May your pans be heavy and your claims be rich!* 🏔️💎
