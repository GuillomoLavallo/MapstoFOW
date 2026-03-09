# Google Maps → Fog of World (fusion project)

Contenido básico para procesar un JSON exportado por la app de Google Maps (Timeline/local)
y generar archivos importables a Fog of World (GPX) con limpieza, map-matching y herramientas de revisión.

## Archivos incluidos
- process_gmaps_json.py : script principal
- apply_flags_corrections.py : script para aplicar correcciones hechas en review.html
- requirements.txt : dependencias recomendadas
- docker-compose.yml : (opcional) para levantar OSRM local
- review.html : visor Leaflet para editar flags.geojson
- timeline-map.html : mapa Plotly (generado por el script)
- prompt.txt : prompt optimizado usado para la IA
- examples/sample_input.json : ejemplo pequeño para probar

## Uso rápido
1. Crear y activar entorno virtual (opcional):
   python -m venv venv
   source venv/bin/activate   # Linux/Mac
   venv\Scripts\activate    # Windows
2. Instalar dependencias:
   pip install -r requirements.txt
3. Ejecutar el script:
   python process_gmaps_json.py --input examples/sample_input.json --outdir out
4. Abrir out/review.html (mover flags.geojson al mismo directorio) para revisar.
