\
#!/usr/bin/env python3
"""
apply_flags_corrections.py
Toma flags_fixed.geojson (editada en review.html) y aplica correcciones basadas en proximidad
sobre metadata.csv generando metadata_corrected.csv y project_repaired.gpx
"""
import json, argparse, math
from pathlib import Path
import pandas as pd
from shapely.geometry import shape, Point, mapping, LineString
def haversine(a,b):
    import math
    R=6371000.0
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat=lat2-lat1; dlon=lon2-lon1
    sa = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return 2*R*math.asin(math.sqrt(sa))
def parse_args():
    p=argparse.ArgumentParser()
    p.add_argument('--metadata', default='out/metadata.csv')
    p.add_argument('--flags', default='flags_fixed.geojson')
    p.add_argument('--outdir', default='out')
    return p.parse_args()
def main():
    args=parse_args(); outdir=Path(args.outdir); outdir.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(args.metadata)
    try:
        gj = json.load(open(args.flags,'r',encoding='utf-8'))
    except Exception as e:
        print('Error reading flags file:', e); return
    # for each Point feature, find nearest metadata row and replace lat/lon
    for feat in gj.get('features',[]):
        geom = feat.get('geometry')
        props = feat.get('properties',{})
        if geom and geom.get('type')=='Point':
            lon, lat = geom.get('coordinates', [None,None])
            # find nearest in df
            dists = df.apply(lambda r: haversine((r['lat'],r['lon']),(lat,lon)), axis=1)
            idx = dists.idxmin()
            if dists.loc[idx] < 100: # threshold 100 m
                df.at[idx,'lat']=lat; df.at[idx,'lon']=lon
    df.to_csv(outdir/'metadata_corrected.csv', index=False)
    print('Wrote metadata_corrected.csv to', outdir)
if __name__=='__main__': main()